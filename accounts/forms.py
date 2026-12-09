import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify

from django.core.files.uploadedfile import UploadedFile

from accounts.cv import ACEPTA, CVIlegible, extraer_texto
from accounts.models import UserProfile
from core.antispam import AntispamFormMixin
from directory.imagenes import procesar_foto
from directory.models import Category, Commune, Provider, ProviderImage, Region

MAX_FOTOS = 8

# 15-11-2026 — Pedro: "hay gente que solo atiende en el sector poniente, sector
# oriente, Santiago centro". Son atajos del formulario que marcan esas comunas
# (lo que se guarda y se busca son las comunas). Slugs de seed_regiones_chile.
SECTORES_RM = {
    'Oriente': ['las-condes', 'vitacura', 'lo-barnechea', 'providencia', 'nunoa', 'la-reina', 'penalolen', 'macul'],
    'Centro': ['santiago', 'estacion-central', 'independencia', 'recoleta', 'san-miguel', 'san-joaquin'],
    'Poniente': ['maipu', 'pudahuel', 'cerrillos', 'lo-prado', 'cerro-navia', 'quinta-normal', 'padre-hurtado'],
    'Norte': ['quilicura', 'huechuraba', 'conchali', 'renca', 'colina', 'lampa'],
    'Sur': ['la-florida', 'puente-alto', 'la-pintana', 'san-bernardo', 'el-bosque', 'la-cisterna', 'lo-espejo',
            'pedro-aguirre-cerda', 'la-granja', 'san-ramon'],
}


class VariasFotosInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariasFotosField(forms.FileField):
    """Un <input type=file multiple>: devuelve una lista (patrón de la doc de Django)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', VariasFotosInput(attrs={'accept': 'image/jpeg,image/png,image/webp',
                                                            'multiple': True}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        uno = super().clean
        if isinstance(data, (list, tuple)):
            return [uno(d, initial) for d in data if d]
        return [uno(data, initial)] if data else []

User = get_user_model()

_CONTROL_CHARS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def limpiar_texto(valor, permitir_saltos=False):
    """Sin etiquetas HTML ni caracteres de control. El escape al mostrar lo hace Django."""
    if not valor:
        return valor
    valor = strip_tags(str(valor))
    valor = _CONTROL_CHARS.sub('', valor)
    if not permitir_saltos:
        valor = ' '.join(valor.split())
    return valor.strip()


# 27-11-2026: una ficha quedó con el nombre "Mi nombre es Damián soy personal
# trainer y ofrezco entrenamiento personalizado a domicilio o online". El nombre
# es el título de la página en Google, la URL (el slug no cambia después) y el
# encabezado de la tarjeta y de la historia de Instagram: ahí se ve cortado.
# Se frena solo lo que es claramente una presentación. Medido contra los 41
# nombres publicados ese día: solo cae ese. "Nombre | lo que hace (Comuna)"
# (82 caracteres, 11 palabras) sigue pasando, y "Soy ..." también, porque hay
# marcas que empiezan así.
NOMBRE_MAX_PALABRAS = 12
NOMBRE_MAX_LARGO = 90
_NOMBRE_PRESENTACION = re.compile(
    r'^\s*(hola\b|mi nombre es\b|me llamo\b)|\bofrezc|\bofrecemos\b', re.IGNORECASE)
NOMBRE_ERROR = ('Aquí va solo tu nombre o el de tu negocio, por ejemplo Camila Rojas Kinesiología. '
                'Lo que haces y cómo trabajas va más abajo, en la descripción.')


def nombre_parece_presentacion(nombre):
    """True si el texto es una presentación y no un nombre."""
    nombre = ' '.join((nombre or '').split())
    return bool(len(nombre) > NOMBRE_MAX_LARGO
                or len(nombre.split()) > NOMBRE_MAX_PALABRAS
                or _NOMBRE_PRESENTACION.search(nombre))


def normalizar_movil(valor):
    """Devuelve dígitos 569XXXXXXXX o '' si no es un móvil chileno."""
    digitos = ''.join(ch for ch in (valor or '') if ch.isdigit())
    if len(digitos) == 9 and digitos.startswith('9'):
        digitos = '56' + digitos
    if len(digitos) == 11 and digitos.startswith('569'):
        return digitos
    return ''


def formatear_telefono(valor):
    digitos = ''.join(ch for ch in (valor or '') if ch.isdigit())
    if len(digitos) == 9 and digitos[0] in '92':
        digitos = '56' + digitos
    if len(digitos) == 11 and digitos.startswith('56'):
        return f'+56 {digitos[2]} {digitos[3:7]} {digitos[7:]}'
    return limpiar_texto(valor)


class LoginForm(AuthenticationForm):
    """El formulario de Django tal cual no trae las clases del sitio: los campos
    salían con el estilo del navegador y la etiqueta pegada al lado."""

    # 11-11-2026: se entra con el usuario o con el correo (accounts/backends.py).
    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': 'El usuario o correo y la contraseña no coinciden. Puedes entrar con tu correo.',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Usuario o correo'
        self.fields['password'].label = 'Contraseña'
        self.fields['username'].widget.attrs.update({'class': 'form-control', 'autocomplete': 'username'})
        self.fields['password'].widget.attrs.update({'class': 'form-control', 'autocomplete': 'current-password'})


class RegisterForm(AntispamFormMixin, UserCreationForm):
    email = forms.EmailField(required=True, label='Correo electrónico')
    whatsapp = forms.CharField(
        max_length=30,
        required=False,
        label='WhatsApp (opcional)',
        help_text='Ej: +56 9 1234 5678',
    )
    cv = forms.FileField(
        required=False,
        label='Tu CV (opcional)',
        help_text='PDF o Word. Lo leemos para llenarte el perfil y no lo guardamos.',
        widget=forms.FileInput(attrs={'accept': ACEPTA}),
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 15-11-2026 — De 172 que abrían el registro, 26 creaban la cuenta (15 %).
        # El formulario pedía un nombre de usuario con reglas ("solo letras,
        # números y @/./+/-/_") y la contraseña dos veces. Ahora basta correo y
        # contraseña: el usuario sale del correo (se entra con el correo desde el
        # 11-11) y la contraseña se escribe una vez, con botón para verla. Los dos
        # campos siguen aceptándose si llegan (formularios viejos, pruebas).
        self.fields['username'].required = False
        self.fields['username'].label = 'Nombre de usuario'
        self.fields['username'].help_text = ''
        self.fields['password1'].label = 'Contraseña'
        self.fields['password1'].help_text = 'Mínimo 8 caracteres. No uses solo números.'
        self.fields['password2'].required = False
        self.fields['password2'].label = 'Confirmar contraseña'
        self.fields['password2'].help_text = ''
        self.fields['email'].widget.attrs.update({'autocomplete': 'email', 'inputmode': 'email', 'autofocus': True})
        self.fields['username'].widget.attrs.pop('autofocus', None)
        # Lo que se leyó del CV, o por qué no se pudo. Un CV ilegible NO
        # impide crear la cuenta: es opcional, y el navegador obligaría a
        # reescribir las contraseñas por un archivo que no hacía falta.
        self.cv_texto, self.cv_error = '', ''
        for name, field in self.fields.items():
            if name.startswith('sitio_web') or name.startswith('sello_'):
                continue
            field.widget.attrs['class'] = 'form-control'
            field.widget.attrs.setdefault('autocomplete', 'off' if 'password' in name else 'on')

    def clean_whatsapp(self):
        valor = self.cleaned_data.get('whatsapp', '')
        if valor and not normalizar_movil(valor):
            raise forms.ValidationError('Escribe un celular chileno: +56 9 XXXX XXXX.')
        return normalizar_movil(valor)

    def clean_cv(self):
        archivo = self.cleaned_data.get('cv')
        if archivo:
            try:
                self.cv_texto = extraer_texto(archivo)
            except CVIlegible as error:
                self.cv_error = str(error)
        return None  # el archivo no sigue viaje: ni al usuario ni a la sesión

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Ya existe una cuenta con este correo. ¿Quieres iniciar sesión?')
        return email

    def antispam_textos(self):
        return [self.data.get('username', ''), self.data.get('email', '')]

    @staticmethod
    def usuario_desde_correo(email):
        """'Tomás.Rojas+obra@gmail.com' -> 'tomas.rojas', único (tomas.rojas2, …).
        Solo lo que acepta el validador de Django: letras, números y @ . + - _."""
        base = slugify((email or '').split('@')[0].split('+')[0].replace('.', '-')).replace('-', '.')[:30] or 'usuario'
        candidato, n = base, 2
        while User.objects.filter(username__iexact=candidato).exists():
            candidato, n = f'{base}{n}', n + 1
        return candidato

    def clean(self):
        # Sin confirmación (el formulario nuevo no la pide): la misma contraseña.
        if not self.cleaned_data.get('password2') and self.cleaned_data.get('password1'):
            self.cleaned_data['password2'] = self.cleaned_data['password1']
        if not self.cleaned_data.get('username') and self.cleaned_data.get('email') and 'username' not in self.errors:
            self.cleaned_data['username'] = self.usuario_desde_correo(self.cleaned_data['email'])
        return super().clean()

    def validate_password_for_user(self, user, password_field_name='password1'):
        # El error de una contraseña débil va en el campo que la persona VE.
        return super().validate_password_for_user(user, password_field_name=password_field_name)


class ProviderForm(AntispamFormMixin, forms.ModelForm):
    # 18-10-2026: la ficha decía "Todavía no subes fotos. Agregar fotos →" y el
    # formulario solo tenía el logo: no había dónde subir los trabajos.
    fotos = VariasFotosField(
        required=False, label='Agregar fotos',
        help_text=f'Hasta {MAX_FOTOS}. JPG, PNG o WebP; las achicamos y les quitamos la ubicación del celular.',
    )

    class Meta:
        model = Provider
        fields = [
            'business_name',
            'contact_name',
            'category',
            'otras_categorias',
            'commune',
            # Después de 'commune': clean_comunas_atendidas necesita la base ya limpia.
            'atiende_toda_la_region',
            'comunas_atendidas',
            'sector',
            'foto',
            'short_description',
            'description',
            'contacto_por',
            'phone',
            'whatsapp_number',
            'email',
            'website',
            'instagram',
            'historia_ig_autorizada',
            'address',
            'service_area',
            'attends_home',
            'attends_office',
            'attends_online',
            'profession_title',
            'institution',
            'graduation_year',
            'otros_estudios',
            'health_registry',
            'licencia_sec',
        ]
        labels = {
            'business_name': 'Nombre con el que te presentas',
            'contact_name': 'Tu nombre',
            'category': 'Rubro',
            'otras_categorias': 'Otros rubros que también haces',
            'commune': 'Comuna base',
            'sector': 'Sector o barrio',
            'short_description': 'En una frase, qué haces',
            'description': 'Cuéntale al vecino qué haces y cómo trabajas',
            'contacto_por': 'Cómo quieres que te contacten',
            'phone': 'Teléfono',
            'whatsapp_number': 'WhatsApp',
            'email': 'Correo (opcional)',
            'website': 'Sitio web (opcional)',
            'instagram': 'Instagram (opcional)',
            'historia_ig_autorizada': 'Compartan mi ficha en las historias de Instagram de ServiPlace',
            'address': 'Dirección (opcional)',
            'service_area': 'Algo más sobre dónde atiendes (opcional)',
            'atiende_toda_la_region': 'Atiendo en toda la región de mi comuna',
            'comunas_atendidas': 'Otras comunas donde atiendes',
            'otros_estudios': 'Otros estudios o cursos',
            'foto': 'Tu logo o una foto tuya',
            'attends_home': 'A domicilio',
            'attends_office': 'En consulta o local',
            'attends_online': 'Online',
            'profession_title': 'Título o profesión',
            'institution': 'Dónde estudiaste',
            'graduation_year': 'Año de titulación',
            'health_registry': 'N° de registro en la Superintendencia de Salud',
            'licencia_sec': 'Licencia SEC (opcional)',
        }
        help_texts = {
            'short_description': 'Máximo 220 caracteres. Es lo que se ve en la tarjeta.',
            'contacto_por': 'Por WhatsApp te escriben directo y es lo que más usa la gente. '
                            'Si eliges correo, tu teléfono y tu WhatsApp no aparecen en tu ficha: '
                            'los pedimos igual para confirmar que eres tú.',
            'whatsapp_number': 'Celular chileno. Es el botón principal de tu perfil, salvo que elijas que te escriban por correo.',
            'email': 'Se muestra en tu ficha. Si eliges que te escriban por correo, es obligatorio.',
            'service_area': 'Ej: también hago envíos a todo Chile. Para aparecer en las búsquedas de otras comunas, márcalas arriba.',
            'otros_estudios': 'Uno por línea: título, institución y año. Ej: «Magíster en Educación, Universidad de Chile, 2023».',
            'instagram': 'Tu usuario, con o sin @. Sirve como portafolio.',
            'historia_ig_autorizada': 'Opcional. Si pusiste tu Instagram, te etiquetamos para que la compartas con tus seguidores. La historia dura 24 horas.',
            'foto': 'JPG, PNG o WebP. La achicamos y le quitamos los datos de ubicación del celular.',
            'profession_title': 'Tu título, oficio o certificación.',
            'business_name': 'Tu negocio o tu nombre profesional. Ej: Camila Rojas Kinesiología, Gasfitería Pérez.',
            'institution': 'Ej: Universidad de Concepción, INACAP, Duoc UC.',
            'graduation_year': 'Si todavía estudias, el año en que te titulas.',
            'health_registry': 'Solo si eres profesional de la salud. Tus pacientes pueden comprobarlo en el registro público.',
            'licencia_sec': 'Clase y tipo, ej: «Clase D eléctrica» o «Clase 3 gas». La comprobamos en el buscador público de la SEC y tu perfil muestra el sello.',
        }
        error_messages = {
            'foto': {'invalid_image': 'No pudimos leer ese archivo como imagen. Usa JPG, PNG o WebP.'},
        }
        widgets = {
            'short_description': forms.TextInput(attrs={'maxlength': 220, 'placeholder': 'Ej: Kinesióloga a domicilio, rehabilitación y adulto mayor'}),
            'description': forms.Textarea(attrs={'rows': 6, 'placeholder': 'Qué haces, cómo trabajas, horarios, valores de referencia, si entregas boleta…'}),
            'foto': forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'}),
            'profession_title': forms.TextInput(attrs={'placeholder': 'Ej: Kinesióloga'}),
            'institution': forms.TextInput(attrs={'placeholder': 'Ej: Universidad de Concepción'}),
            'graduation_year': forms.NumberInput(attrs={'placeholder': 'Ej: 2025', 'inputmode': 'numeric'}),
            'otros_estudios': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Diplomado en Kinesiología Deportiva, Universidad Mayor, 2024\nCurso de punción seca, 2025'}),
            'health_registry': forms.TextInput(attrs={'placeholder': 'Ej: 654321', 'inputmode': 'numeric'}),
            'licencia_sec': forms.TextInput(attrs={'placeholder': 'Ej: Clase D eléctrica'}),
            'sector': forms.TextInput(attrs={'placeholder': 'Ej: Ciudad Satélite'}),
            'phone': forms.TextInput(attrs={'placeholder': '+56 9 1234 5678', 'inputmode': 'tel'}),
            'website': forms.URLInput(attrs={'placeholder': 'https://tusitio.cl', 'inputmode': 'url'}),
            'instagram': forms.TextInput(attrs={'placeholder': 'tu.usuario', 'autocapitalize': 'none', 'spellcheck': 'false'}),
            'whatsapp_number': forms.TextInput(attrs={'placeholder': '+56 9 1234 5678', 'inputmode': 'tel'}),
            'contacto_por': forms.RadioSelect(attrs={'class': 'form-check-input'}),
        }

    # 25-11-2026: se guarda en UserProfile.como_supo (es de la cuenta, no de la
    # ficha) y solo se pregunta al publicar, no al editar. Va en el paso 2 y no
    # en el registro: el 15-11 el registro quedó en correo + contraseña porque
    # ahí se iba la gente (de 172 que lo abrieron en 30 días, 26 crearon cuenta).
    como_supo = forms.ChoiceField(
        required=False,
        choices=[('', 'Elige una opción')] + UserProfile.COMO_SUPO_CHOICES,
        label='¿Cómo supiste de ServiPlace? (opcional)',
        help_text='Nos ayuda a saber dónde invitar a más profesionales.',
    )

    def __init__(self, *args, preguntar_como_supo=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not preguntar_como_supo:
            del self.fields['como_supo']
        # Para borrar la foto anterior si la reemplaza o la quita.
        self._foto_anterior = self.instance.foto.name if self.instance.pk and self.instance.foto else ''
        # 09-12-2026: WhatsApp o correo. No es obligatorio en el POST: un envío
        # que no lo trae deja el valor que ya tenía la ficha (o WhatsApp si es nueva).
        contacto = self.fields['contacto_por']
        contacto.required = False
        contacto.choices = [(Provider.CONTACTO_WHATSAPP, 'Por WhatsApp'),
                            (Provider.CONTACTO_CORREO, 'Por correo, sin mostrar mi número')]
        self.fields['website'].assume_scheme = 'https'  # "tusitio.cl" -> https://, no http://
        # Se puede pegar el enlace completo de Instagram: el tope de 30 es del
        # usuario que se guarda (lo valida el modelo), no de lo que se escribe.
        instagram = self.fields['instagram']
        instagram.max_length, instagram.validators = 200, []
        instagram.widget.attrs['maxlength'] = 200
        self.fields['category'].queryset = Category.objects.filter(is_active=True)
        self.fields['commune'].queryset = Commune.objects.filter(is_active=True).select_related('region').order_by('name')
        self.fields['category'].empty_label = 'Elige un rubro'
        self.fields['commune'].empty_label = 'Elige tu comuna'
        # 27 rubros en una lista plana no se leen: se agrupan como en la
        # portada. La validación sigue siendo la del queryset (por pk).
        categorias = list(self.fields['category'].queryset)
        # Para que el formulario se adapte al rubro elegido (18-10-2026: a un
        # ingeniero en informática le pedía el registro de la Superintendencia
        # de Salud y le daba "Kinesióloga" de ejemplo).
        self.categorias_info = {str(c.pk): {'salud': c.pide_registro_salud, 'sec': c.pide_licencia_sec, 'grupo': c.group}
                                for c in categorias}
        nombres = dict(Category.GROUP_CHOICES)
        self.fields['category'].choices = [('', 'Elige un rubro')] + [
            (nombres[clave], [(c.pk, c.name) for c in categorias if c.group == clave])
            for clave, _, _ in Category.GRUPOS
            if any(c.group == clave for c in categorias)
        ]
        self.fields['category'].label = 'Rubro principal'
        # 18-10-2026: un maestro hace varias cosas. Se dibujan a mano en la
        # plantilla, agrupados como el principal (ver otras_agrupadas).
        self._categorias = categorias
        self.max_otros = Provider.MAX_OTROS_RUBROS
        otras = self.fields['otras_categorias']
        otras.queryset = Category.objects.filter(is_active=True)
        otras.required = False
        otras.widget = forms.CheckboxSelectMultiple()
        otras.help_text = f'Opcional, hasta {self.max_otros}. Apareces también en esos listados.'
        # 15-11-2026: cobertura. Las comunas se dibujan a mano, agrupadas por
        # región (ver comunas_por_region); la validación es la del queryset.
        cobertura = self.fields['comunas_atendidas']
        cobertura.queryset = Commune.objects.filter(is_active=True)
        cobertura.required = False
        cobertura.widget = forms.CheckboxSelectMultiple()
        self.max_comunas = Provider.MAX_COMUNAS_ATENDIDAS
        for name, field in self.fields.items():
            if name.startswith('sitio_web') or name.startswith('sello_') or name == 'contacto_por':
                continue
            css = field.widget.attrs.get('class', '')
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = f'{css} form-check-input'.strip()
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = f'{css} form-select'.strip()
            else:
                field.widget.attrs['class'] = f'{css} form-control'.strip()

    def otras_agrupadas(self):
        """[(grupo, [(pk, nombre, marcada)])] para dibujar los otros rubros por grupo."""
        valor = self['otras_categorias'].value() or []
        marcadas = {str(getattr(v, 'pk', v)) for v in valor}
        nombres = dict(Category.GROUP_CHOICES)
        return [
            (nombres[clave], [(c.pk, c.name, str(c.pk) in marcadas) for c in self._categorias if c.group == clave])
            for clave, _, _ in Category.GRUPOS
            if any(c.group == clave for c in self._categorias)
        ]

    def _base_actual(self):
        """La comuna base elegida (enviada o guardada), para abrir su región."""
        valor = self['commune'].value()
        try:
            return int(getattr(valor, 'pk', valor)) if valor else None
        except (TypeError, ValueError):
            return None

    def comunas_por_region(self):
        """[(región, [(pk, nombre, marcada)], abierta)] — la región de la comuna base va primero y abierta."""
        valor = self['comunas_atendidas'].value() or []
        marcadas = {str(getattr(v, 'pk', v)) for v in valor}
        base = self._base_actual()
        comunas = list(Commune.objects.filter(is_active=True).select_related('region').order_by('name'))
        region_base = next((c.region_id for c in comunas if c.pk == base), None)
        regiones = Region.objects.filter(is_active=True, communes__is_active=True).distinct().order_by('name')
        filas = [
            (r, [(c.pk, c.name, str(c.pk) in marcadas) for c in comunas if c.region_id == r.pk],
             r.pk == region_base or any(str(c.pk) in marcadas for c in comunas if c.region_id == r.pk))
            for r in regiones
        ]
        return sorted(filas, key=lambda f: (f[0].pk != region_base, f[0].name))

    def cobertura_info(self):
        """Para el JS: región de cada comuna y los atajos por sector de la RM."""
        comunas = Commune.objects.filter(is_active=True).values_list('pk', 'slug', 'region_id')
        por_slug = {slug: pk for pk, slug, _ in comunas}
        sectores = {nombre: [por_slug[s] for s in slugs if s in por_slug] for nombre, slugs in SECTORES_RM.items()}
        rm = next((region for pk, slug, region in comunas if slug == 'santiago'), None)
        return {'region_de': {str(pk): region for pk, _, region in comunas}, 'sectores': sectores, 'rm': rm}

    def clean_comunas_atendidas(self):
        base = self.cleaned_data.get('commune')
        comunas = [c for c in (self.cleaned_data.get('comunas_atendidas') or []) if c != base]
        if len(comunas) > self.max_comunas:
            raise forms.ValidationError(
                f'Marcaste {len(comunas)} comunas. Si atiendes en tantas, marca «toda la región» (hasta {self.max_comunas}).')
        return comunas

    def clean_otros_estudios(self):
        texto = limpiar_texto(self.cleaned_data.get('otros_estudios', ''), permitir_saltos=True)
        lineas = [l.strip(' -•·\t') for l in texto.splitlines()]
        lineas = [l for l in lineas if l]
        if len(lineas) > Provider.MAX_OTROS_ESTUDIOS:
            raise forms.ValidationError(f'Hasta {Provider.MAX_OTROS_ESTUDIOS} estudios, uno por línea.')
        largas = [l for l in lineas if len(l) > 160]
        if largas:
            raise forms.ValidationError('Cada línea puede tener hasta 160 caracteres: título, institución y año.')
        return '\n'.join(lineas)

    def clean_otras_categorias(self):
        principal = self.cleaned_data.get('category')
        otras = [c for c in (self.cleaned_data.get('otras_categorias') or []) if c != principal]
        if len(otras) > self.max_otros:
            raise forms.ValidationError(f'Elige hasta {self.max_otros} rubros además del principal.')
        return otras

    # Sanitización: se guarda texto plano. Django escapa al mostrar.
    def clean_business_name(self):
        nombre = limpiar_texto(self.cleaned_data['business_name'])
        if nombre_parece_presentacion(nombre):
            raise forms.ValidationError(NOMBRE_ERROR)
        return nombre

    def clean_contact_name(self):
        return limpiar_texto(self.cleaned_data['contact_name'])

    def clean_sector(self):
        return limpiar_texto(self.cleaned_data['sector'])

    def clean_short_description(self):
        return limpiar_texto(self.cleaned_data['short_description'])[:220]

    def clean_description(self):
        return limpiar_texto(self.cleaned_data['description'], permitir_saltos=True)

    def clean_licencia_sec(self):
        return limpiar_texto(self.cleaned_data.get('licencia_sec', ''))

    def clean_address(self):
        return limpiar_texto(self.cleaned_data.get('address', ''))

    def clean_service_area(self):
        return limpiar_texto(self.cleaned_data.get('service_area', ''))

    def clean_contacto_por(self):
        return self.cleaned_data.get('contacto_por') or self.instance.contacto_por or Provider.CONTACTO_WHATSAPP

    def clean_phone(self):
        valor = formatear_telefono(self.cleaned_data['phone'])
        if not re.fullmatch(r'\+56 [2-9] \d{4} \d{4}', valor):
            raise forms.ValidationError('Escribe un teléfono chileno: +56 9 1234 5678 o +56 2 2345 6789.')
        return valor

    def clean_whatsapp_number(self):
        digitos = normalizar_movil(self.cleaned_data['whatsapp_number'])
        if not digitos:
            raise forms.ValidationError('El WhatsApp debe ser un celular chileno: +56 9 XXXX XXXX.')
        return digitos

    def clean_foto(self):
        foto = self.cleaned_data.get('foto')
        # Solo se procesa lo recién subido. False = "quitar foto"; un archivo ya
        # guardado = no la cambió.
        if isinstance(foto, UploadedFile):
            return procesar_foto(foto)
        return foto

    def save(self, commit=True):
        provider = super().save(commit=commit)
        if commit and self._foto_anterior and self._foto_anterior != (provider.foto.name or ''):
            provider.foto.storage.delete(self._foto_anterior)
        return provider

    def clean_website(self):
        valor = (self.cleaned_data.get('website') or '').strip()
        if valor and not re.match(r'https?://', valor, re.I):
            raise forms.ValidationError('Escribe la dirección completa, con https://')
        return valor

    def clean_instagram(self):
        """Acepta @usuario, usuario o el enlace completo; guarda solo el usuario."""
        valor = (self.cleaned_data.get('instagram') or '').strip()
        enlace = re.match(r'(?:https?://)?(?:www\.)?instagram\.com/([^/?#]+)', valor, re.I)
        if enlace:
            valor = enlace.group(1)
        valor = valor.lstrip('@').strip('/')
        if valor and not re.fullmatch(r'[A-Za-z0-9._]{1,30}', valor):
            raise forms.ValidationError('Escribe solo tu usuario de Instagram, por ejemplo: camila.kine')
        return valor

    def clean_fotos(self):
        nuevas = self.cleaned_data.get('fotos') or []
        quitar = set(self.data.getlist('quitar_fotos')) if hasattr(self.data, 'getlist') else set()
        actuales = self.instance.images.exclude(pk__in=[q for q in quitar if q.isdigit()]).count() \
            if self.instance.pk else 0
        if actuales + len(nuevas) > MAX_FOTOS:
            raise forms.ValidationError(
                f'Puedes tener hasta {MAX_FOTOS} fotos. Ya tienes {actuales}: quita alguna o sube menos.')
        return [procesar_foto(f, lado_maximo=1024) for f in nuevas]

    def guardar_fotos(self, provider):
        """Quita las marcadas, agrega las nuevas y deja una portada. Se llama
        después de guardar el perfil (al crear, el perfil no existía antes)."""
        quitar = [q for q in self.data.getlist('quitar_fotos') if q.isdigit()] if hasattr(self.data, 'getlist') else []
        for imagen in provider.images.filter(pk__in=quitar):
            imagen.image.storage.delete(imagen.image.name)
            imagen.delete()
        orden = (provider.images.order_by('-display_order').values_list('display_order', flat=True).first() or 0) + 1
        for n, archivo in enumerate(self.cleaned_data.get('fotos') or []):
            imagen = ProviderImage(provider=provider, display_order=orden + n,
                                   alt_text=f'Trabajo de {provider.business_name}'[:160])
            imagen.image.save(archivo.name, archivo, save=False)
            imagen.save()
        portada = self.data.get('portada') if hasattr(self.data, 'get') else None
        imagenes = provider.images.all()
        if portada and portada.isdigit() and imagenes.filter(pk=portada).exists():
            imagenes.update(is_cover=False)
            imagenes.filter(pk=portada).update(is_cover=True)
        elif imagenes.exists() and not imagenes.filter(is_cover=True).exists():
            primera = imagenes.order_by('display_order', 'pk').first()
            imagenes.filter(pk=primera.pk).update(is_cover=True)

    def clean_profession_title(self):
        return limpiar_texto(self.cleaned_data.get('profession_title', ''))

    def clean_institution(self):
        return limpiar_texto(self.cleaned_data.get('institution', ''))

    def clean_graduation_year(self):
        anio = self.cleaned_data.get('graduation_year')
        if anio is None:
            return None
        hoy = timezone.localdate().year
        if not 1950 <= anio <= hoy + 7:
            raise forms.ValidationError(f'Escribe un año entre 1950 y {hoy + 7}.')
        return anio

    def clean_health_registry(self):
        valor = ''.join(ch for ch in (self.cleaned_data.get('health_registry') or '') if not ch.isspace())
        if valor and not re.fullmatch(r'\d{3,10}', valor):
            raise forms.ValidationError('El registro de la Superintendencia de Salud es solo números.')
        return valor

    def clean(self):
        datos = super().clean()
        categoria = datos.get('category')
        otras = list(datos.get('otras_categorias') or [])
        anio = datos.get('graduation_year')
        # Con varios rubros, basta con que UNO sea de salud.
        salud = [c for c in [categoria] + otras if c and c.pide_registro_salud]
        # El registro de la Superintendencia es solo de salud: en otro rubro no
        # se guarda (no tendría cómo comprobarse y confunde en la ficha).
        if categoria and not salud:
            datos['health_registry'] = ''
        # La licencia SEC solo tiene sentido en electricidad, gas y climatización.
        if categoria and not any(c and c.pide_licencia_sec for c in [categoria] + otras):
            datos['licencia_sec'] = ''
        # Ofrecer atención de salud sin título es ejercicio ilegal de la
        # profesión. Quien está en práctica puede publicar igual, pero en lo
        # que ya puede hacer (clases, apoyo), no como kinesiólogo. Vale también
        # para un rubro de salud marcado entre los otros.
        if salud and anio and anio > timezone.localdate().year:
            self.add_error(
                'category' if categoria in salud else 'otras_categorias',
                'La atención de salud solo puede ofrecerla quien ya está titulado/a. '
                'Mientras terminas, puedes publicar en otra categoría, como clases particulares.',
            )
        return datos

    def antispam_textos(self):
        return [self.data.get(k, '') for k in ('business_name', 'short_description', 'description', 'sector',
                                                 'service_area', 'profession_title', 'institution')]
