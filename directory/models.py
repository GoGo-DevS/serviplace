import hashlib
import re
import secrets
from datetime import timedelta
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Region(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'region'
        verbose_name_plural = 'regiones'

    def __str__(self):
        return self.name


class Commune(models.Model):
    region = models.ForeignKey(Region, on_delete=models.PROTECT, related_name='communes', null=True, blank=True)
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'comuna'
        verbose_name_plural = 'comunas'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('directory:listado_comuna', kwargs={'comuna': self.slug})


class Category(models.Model):
    # 17-10-2026 — ServiPlace deja de ser solo de oficios del hogar: también es
    # la vitrina de profesionales independientes (kinesiólogos, psicólogos,
    # profes particulares…), sobre todo de los recién titulados, que no
    # necesitan un empleador sino clientes. Los grupos ordenan el catálogo
    # para que las dos audiencias se encuentren sin mezclarse.
    HOGAR = 'hogar'
    SALUD = 'salud'
    EDUCACION = 'educacion'
    BELLEZA = 'belleza'
    PROFESIONAL = 'profesional'
    # 18-10-2026: para que entren los clientes de GoGoDevS que venden (repuestos,
    # uniformes, repostería, vehículos). No tienen página "para profesionales".
    TIENDAS = 'tiendas'
    TRANSPORTE = 'transporte'

    GRUPOS = [
        (HOGAR, 'Hogar y oficios', 'Maestros y técnicos para tu casa.'),
        (SALUD, 'Salud y bienestar', 'Kinesiólogos, psicólogos, nutricionistas y más.'),
        (EDUCACION, 'Clases y educación', 'Profes particulares, idiomas, música y apoyo escolar.'),
        (BELLEZA, 'Belleza y cuidado personal', 'Peluquería, manicure, maquillaje, masajes y estética, también a domicilio.'),
        (PROFESIONAL, 'Servicios profesionales', 'Contabilidad, diseño, fotografía, informática y desarrollo web.'),
        (TRANSPORTE, 'Transporte y traslados', 'Fletes, mudanzas, logística y traslado de pasajeros.'),
        (TIENDAS, 'Tiendas y emprendimientos', 'Emprendimientos y tiendas con local o despacho: repostería, repuestos, uniformes y más.'),
    ]
    GROUP_CHOICES = [(clave, nombre) for clave, nombre, _ in GRUPOS]
    # Slug público de cada grupo en la URL (/servicios/salud-y-bienestar/).
    # La clave interna (salud) es corta y no dice nada en una URL.
    GROUP_SLUGS = {
        HOGAR: 'hogar-y-oficios',
        SALUD: 'salud-y-bienestar',
        EDUCACION: 'clases-y-educacion',
        BELLEZA: 'belleza-y-cuidado-personal',
        PROFESIONAL: 'servicios-profesionales',
        TRANSPORTE: 'transporte-y-traslados',
        TIENDAS: 'tiendas-y-emprendimientos',
    }
    GROUP_POR_SLUG = {slug: clave for clave, slug in GROUP_SLUGS.items()}

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=40, blank=True, help_text='Nombre corto o emoji visible.')
    group = models.CharField('grupo', max_length=20, choices=GROUP_CHOICES, default=HOGAR)
    # Lo que la gente escribe en Google: "gásfiter en maipú", no "gasfitería
    # en maipú". Va en el <title> y el H1 de las páginas por comuna.
    seo_nombre = models.CharField(
        'nombre en búsquedas', max_length=60, blank=True,
        help_text='Cómo lo busca la gente, en singular. Ej: Gásfiter, Kinesiólogo, Profesor particular.',
    )
    pide_registro_salud = models.BooleanField(
        'es una profesión de salud',
        default=False,
        help_text='Muestra el campo de registro en la Superintendencia de Salud y exige estar titulado/a para publicar.',
    )
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'name']
        verbose_name = 'categoria'
        verbose_name_plural = 'categorias'

    def __str__(self):
        return self.name

    @property
    def nombre_busqueda(self):
        return self.seo_nombre or self.name

    @property
    def pide_licencia_sec(self):
        return self.slug in RUBROS_SEC

    @property
    def group_slug(self):
        return self.GROUP_SLUGS.get(self.group, '')

    def get_absolute_url(self):
        return reverse('directory:listado_rubro', kwargs={'rubro': self.slug})


# Rubros donde la SEC autoriza a quien trabaja (electricidad, gas). La licencia
# se comprueba a mano en el buscador público de la SEC (30-10-2026).
RUBROS_SEC = {'electricidad', 'gasfiteria', 'climatizacion'}


def _digitos(valor):
    return ''.join(c for c in (valor or '') if c.isdigit())


def nuevo_codigo():
    return f'SP-{secrets.randbelow(9000) + 1000}'


class ProviderQuerySet(models.QuerySet):
    def publicos(self):
        """Lo que puede ver el público: activo Y publicado o reclamado por su dueño.

        18-10-2026 — Decisión de Diego: los 361 perfiles importados de Google
        Maps dejan de mostrarse. Eran datos sin validar, sin logo y sin
        consentimiento (la Ley 21.719 rige desde el 01-12-2026). No se borran:
        quedan como lista para invitar a sus dueños, y el enlace de "Reclamar
        perfil" sigue funcionando; al aprobar el reclamo pasan a ser públicos.
        Toda vista, conteo o sitemap de cara al público parte de acá.
        """
        return self.filter(is_active=True, owner__isnull=False)

    def del_rubro(self, categoria):
        """Los que tienen ese rubro como principal O entre sus otros rubros.

        Subconsulta por id, no un join: con el join quien tiene dos rubros del
        mismo grupo sale dos veces y la paginación cuenta de más.
        """
        otros = Provider.otras_categorias.through.objects.filter(category=categoria).values('provider_id')
        return self.filter(models.Q(category=categoria) | models.Q(pk__in=otros))

    def por_confianza(self, comuna=None):
        """Destacados, verificados y con WhatsApp confirmado primero. Confirmar
        el WhatsApp sube en los listados: es el incentivo para hacerlo.

        Con comuna (15-11-2026): después de los destacados van los que tienen ahí
        su base, y luego los que solo la atienden (cobertura o toda la región).
        """
        qs = self.annotate(wa_confirmado=models.ExpressionWrapper(
            models.Q(whatsapp_confirmado_en__isnull=False), output_field=models.BooleanField(),
        ), destacado_ahora=models.ExpressionWrapper(
            # 21-12-2026: un destacado pagado deja de subir al vencer, sin esperar
            # a que una tarea lo apague. Sin fecha = cortesía puesta a mano.
            models.Q(is_featured=True) & (models.Q(destacado_hasta__isnull=True)
                                          | models.Q(destacado_hasta__gt=timezone.now())),
            output_field=models.BooleanField(),
        ))
        orden = ['-destacado_ahora', '-is_verified', '-wa_confirmado', 'business_name', 'pk']
        if comuna is not None:
            qs = qs.annotate(es_local=models.ExpressionWrapper(
                models.Q(commune=comuna), output_field=models.BooleanField()))
            orden.insert(1, '-es_local')
        return qs.order_by(*orden)

    def del_grupo(self, grupo):
        otros = Provider.otras_categorias.through.objects.filter(category__group=grupo).values('provider_id')
        return self.filter(models.Q(category__group=grupo) | models.Q(pk__in=otros))

    def que_atienden(self, comuna):
        """Los que tienen esa comuna como base, la marcaron entre las que atienden,
        o atienden toda la región de su comuna base.

        15-11-2026 — Pedro (con quien nació la idea de ServiPlace): "la página te
        pide una sola comuna, entonces cuando la gente busque por otras comunas
        no aparece tu servicio". Quien atiende toda la RM solo salía en su comuna.
        Subconsulta por id, como del_rubro: con el join saldría repetido.
        """
        cubre = Provider.comunas_atendidas.through.objects.filter(commune=comuna).values('provider_id')
        filtro = models.Q(commune=comuna) | models.Q(pk__in=cubre)
        if comuna.region_id:
            filtro |= models.Q(atiende_toda_la_region=True, commune__region_id=comuna.region_id)
        return self.filter(filtro)


class Provider(models.Model):
    MAX_OTROS_RUBROS = 5
    MAX_OTROS_ESTUDIOS = 6
    # Sobre esto conviene marcar "toda la región": 40 casillas son una lista, no una zona.
    MAX_COMUNAS_ATENDIDAS = 40
    PUBLIC_PROSPECT = 'prospecto_publico'
    CONTACTED = 'contactado'
    AUTHORIZED = 'autorizado'
    REJECTED = 'rechazado'

    DATA_STATUS_CHOICES = [
        (PUBLIC_PROSPECT, 'Prospecto publico'),
        (CONTACTED, 'Contactado'),
        (AUTHORIZED, 'Autorizado'),
        (REJECTED, 'Rechazado'),
    ]

    FREE = 'free'
    VERIFIED_PAID = 'verified_paid'
    FEATURED_PAID = 'featured_paid'

    SUBSCRIPTION_CHOICES = [
        (FREE, 'Gratuito'),
        (VERIFIED_PAID, 'Verificado (pagado)'),
        (FEATURED_PAID, 'Destacado (pagado)'),
    ]

    business_name = models.CharField(max_length=140)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    contact_name = models.CharField(max_length=120)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='providers',
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='providers')
    # 18-10-2026 — Un maestro hace varias cosas (el suegro de Diego: construcción,
    # gasfitería, electricidad y soldadura) y el formulario lo obligaba a elegir
    # una. `category` sigue siendo el rubro PRINCIPAL (etiqueta de la tarjeta,
    # URL, schema); estos son los demás, y el perfil aparece también en esos
    # listados. El tope lo pone el formulario: MAX_OTROS_RUBROS.
    otras_categorias = models.ManyToManyField(
        Category, blank=True, related_name='providers_secundarios', verbose_name='otros rubros')
    commune = models.ForeignKey(Commune, on_delete=models.PROTECT, related_name='providers')
    # 15-11-2026 — Cobertura (feedback de Pedro): la comuna base es UNA, pero se
    # atiende en varias. Las que marca aquí (o toda la región de su comuna base)
    # entran a la búsqueda; `service_area` queda como detalle en texto libre
    # ("envíos a todo Chile") y no se busca. Ver ProviderQuerySet.que_atienden.
    comunas_atendidas = models.ManyToManyField(
        Commune, blank=True, related_name='providers_cobertura', verbose_name='otras comunas que atiende')
    atiende_toda_la_region = models.BooleanField('atiende toda la región de su comuna', default=False)
    sector = models.CharField(max_length=120)
    description = models.TextField()
    short_description = models.CharField(max_length=220)
    phone = models.CharField(max_length=30)
    whatsapp_number = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    # 09-12-2026 — Antonio (grupo Networking TI Chile): "sería ideal tener el
    # número de WhatsApp en privado, que el único contacto sea por correo".
    # Diego: que cada uno elija. Con 'correo' el número no sale en ninguna
    # parte pública (ficha, tarjeta, JSON-LD ni la ruta /whatsapp/). Se sigue
    # pidiendo: con él se confirma que la ficha es de esa persona.
    CONTACTO_WHATSAPP = 'whatsapp'
    CONTACTO_CORREO = 'correo'
    CONTACTO_CHOICES = [(CONTACTO_WHATSAPP, 'WhatsApp'), (CONTACTO_CORREO, 'Correo')]
    contacto_por = models.CharField(
        'cómo quiere que lo contacten', max_length=10, choices=CONTACTO_CHOICES, default=CONTACTO_WHATSAPP)
    address = models.CharField(max_length=180, blank=True)
    service_area = models.CharField(max_length=180, blank=True)
    # Perfil profesional (17-10-2026). Todo opcional: un gásfiter no tiene
    # título universitario y no debe parecer incompleto por eso. A quien recién
    # se titula, en cambio, es lo único que puede mostrar mientras no tiene
    # reseñas, así que se ve arriba en su ficha.
    profession_title = models.CharField('título o profesión', max_length=120, blank=True)
    institution = models.CharField('institución', max_length=140, blank=True)
    graduation_year = models.PositiveSmallIntegerField('año de titulación', null=True, blank=True)
    # 15-11-2026 — Pedro: "hay gente que estudió en más de un lugar" y el campo
    # era una sola línea. Uno por línea (título, institución, año), hasta
    # MAX_OTROS_ESTUDIOS; el principal sigue en los tres campos de arriba.
    otros_estudios = models.TextField('otros estudios', blank=True)
    health_registry = models.CharField(
        'registro en la Superintendencia de Salud',
        max_length=12,
        blank=True,
        help_text='Número del Registro Nacional de Prestadores Individuales. Público y comprobable.',
    )
    # Logo o foto de perfil (18-10-2026). Se guarda ya procesada: WebP de
    # menos de 100 KB, sin EXIF (una foto de celular puede traer el GPS de la
    # casa). Ver directory/imagenes.py. En producción va a R2.
    foto = models.ImageField('logo o foto', upload_to='perfiles/%Y/%m/', blank=True)
    # Web e Instagram propios (18-10-2026): para muchos independientes son su
    # portafolio, y para Google la señal de que el perfil y la marca son la
    # misma entidad (van al schema como sameAs).
    website = models.URLField('sitio web', max_length=200, blank=True)
    instagram = models.CharField('Instagram', max_length=30, blank=True, help_text='Solo el usuario, sin @.')
    # 09-12-2026 — Diego: "automatizar subir y etiquetar a los prestadores que se
    # vayan registrando, por historias". Es un uso nuevo de sus datos (Ley
    # 21.719): solo con la casilla marcada. Ver directory/instagram.py.
    historia_ig_autorizada = models.BooleanField(
        'acepta que ServiPlace comparta su ficha en sus historias de Instagram', default=False)
    attends_home = models.BooleanField('atiende a domicilio', default=False)
    attends_office = models.BooleanField('atiende en consulta o local', default=False)
    attends_online = models.BooleanField('atiende online', default=False)
    # 30-10-2026 — Sellos que dicen QUÉ se comprobó, en vez de un "verificado"
    # genérico para todos (Diego: "que los que se inscriban ya vengan
    # verificados"; un sello que no comprueba nada sería una promesa falsa).
    # Cambiar el dato borra su sello: lo comprobado era el dato anterior.
    whatsapp_codigo = models.CharField(max_length=10, blank=True)
    whatsapp_confirmado_en = models.DateTimeField(null=True, blank=True)
    registro_salud_comprobado_en = models.DateTimeField(null=True, blank=True)
    licencia_sec = models.CharField('licencia SEC', max_length=60, blank=True)
    licencia_sec_comprobada_en = models.DateTimeField(null=True, blank=True)
    is_verified = models.BooleanField(default=False)
    is_featured = models.BooleanField(default=False)
    destacado_hasta = models.DateTimeField(
        null=True, blank=True, help_text='Hasta cuándo dura el destacado pagado. Vacío con "destacado" '
        'marcado: no vence (cortesía puesta a mano).')
    # Reseñas publicadas, guardadas en la ficha para que el listado no haga una
    # consulta por tarjeta. Las recalcula Resena al guardarse o borrarse.
    resenas_count = models.PositiveIntegerField('reseñas publicadas', default=0)
    resenas_promedio = models.DecimalField('promedio de estrellas', max_digits=3, decimal_places=2,
                                           null=True, blank=True)
    is_active = models.BooleanField(default=True)
    views_count = models.PositiveIntegerField(default=0)
    whatsapp_clicks_count = models.PositiveIntegerField(default=0)
    source_name = models.CharField(max_length=140, blank=True)
    source_url = models.URLField(blank=True)
    source_notes = models.TextField(blank=True)
    # 28-12-2026 — Invitar a reclamar (accounts/invitar.py): a los importados de
    # Google Maps se les escribe una sola vez, y a quien pidió que no le
    # escribamos más no se le vuelve a mostrar en la lista.
    invitado_a_reclamar_en = models.DateTimeField(null=True, blank=True)
    no_contactar = models.BooleanField(default=False, db_default=False)
    data_status = models.CharField(max_length=30, choices=DATA_STATUS_CHOICES, default=PUBLIC_PROSPECT)
    subscription_status = models.CharField(max_length=20, choices=SUBSCRIPTION_CHOICES, default=FREE)
    subscription_expires_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    # Moderación (modelo Yapo con freno de emergencia)
    spam_flag = models.BooleanField(
        default=False,
        help_text='Marcado por el filtro antispam al publicar. Se guarda igual; un moderador decide.',
    )
    spam_reasons = models.CharField(max_length=200, blank=True)
    moderation_note = models.TextField(blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)
    created_ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProviderQuerySet.as_manager()

    class Meta:
        ordering = ['-is_featured', '-is_verified', 'business_name']
        indexes = [
            models.Index(fields=['is_active', 'is_featured', 'is_verified']),
            models.Index(fields=['is_active', 'commune', 'category']),
            models.Index(fields=['is_active', 'data_status']),
            models.Index(fields=['business_name']),
            models.Index(fields=['slug']),
        ]
        verbose_name = 'prestador'
        verbose_name_plural = 'prestadores'

    def __str__(self):
        return self.business_name

    def save(self, *args, **kwargs):
        if self.pk and kwargs.get('update_fields') is None:
            antes = Provider.objects.filter(pk=self.pk).values(
                'whatsapp_number', 'health_registry', 'licencia_sec').first()
            if antes:
                if _digitos(antes['whatsapp_number']) != _digitos(self.whatsapp_number):
                    self.whatsapp_confirmado_en = None
                    self.whatsapp_codigo = ''
                if (antes['health_registry'] or '') != (self.health_registry or ''):
                    self.registro_salud_comprobado_en = None
                if (antes['licencia_sec'] or '') != (self.licencia_sec or ''):
                    self.licencia_sec_comprobada_en = None
        if not self.whatsapp_codigo:
            self.whatsapp_codigo = nuevo_codigo()
        if not self.slug:
            nombre = slugify(self.business_name)
            comuna = slugify(self.commune.name)
            # "Cerrajero Vega Maipú" en Maipú daba cerrajero-vega-maipu-maipu.
            base_slug = nombre if nombre.endswith(comuna) else f'{nombre}-{comuna}'
            slug = base_slug
            counter = 2
            while Provider.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base_slug}-{counter}'
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('directory:provider_detail', kwargs={'slug': self.slug})

    def clean(self):
        super().clean()
        if self.contacto_por == self.CONTACTO_CORREO and not self.email:
            raise ValidationError({'email': 'Para que te escriban por correo, escribe tu correo.'})

    @property
    def por_correo(self):
        """Eligió que le escriban por correo: su número no se muestra."""
        return self.contacto_por == self.CONTACTO_CORREO

    @property
    def mailto_url(self):
        asunto = 'Consulta desde ServiPlace'
        cuerpo = f'Hola, vi tu perfil "{self.business_name}" en ServiPlace y quiero hacerte una consulta.'
        return f'mailto:{self.email}?subject={quote(asunto)}&body={quote(cuerpo)}'

    @property
    def clean_whatsapp_number(self):
        return ''.join(character for character in self.whatsapp_number if character.isdigit())

    @property
    def has_whatsapp(self):
        """Solo un móvil chileno (569 + 8 dígitos) recibe WhatsApp. Un fijo no."""
        digits = self.clean_whatsapp_number
        return len(digits) == 11 and digits.startswith('569')

    @property
    def de_sitio_oficial(self):
        """Perfil cargado por GoGoDevS con los datos del sitio del cliente
        (directory/clientes_gogodevs.py): no lo publicó el dueño en persona, y
        la tarjeta no puede decir que sí."""
        return self.source_name == 'cliente-gogodevs'

    @property
    def instagram_url(self):
        return f'https://www.instagram.com/{self.instagram}/' if self.instagram else ''

    @property
    def usuario_instagram(self):
        """El usuario de Instagram sin @, o '' si lo guardado no es un usuario válido
        (el admin no pasa por clean_instagram). Lo usan las historias automáticas."""
        valor = (self.instagram or '').strip().lstrip('@').strip('/')
        return valor if re.fullmatch(r'[A-Za-z0-9._]{1,30}', valor) else ''

    @property
    def website_corto(self):
        """'https://www.medina4x4.cl/' -> 'medina4x4.cl', para mostrar."""
        corto = self.website.split('://', 1)[-1].rstrip('/')
        return corto[4:] if corto.startswith('www.') else corto

    @property
    def is_claimed(self):
        return self.owner_id is not None

    @property
    def is_synthetic(self):
        return self.source_name == 'seed_offline'

    @property
    def sector_limpio(self):
        """El sector para mostrar: sin la puntuación final que a veces trae
        ("Santiago." se leía "Santiago., Maipú") y vacío si solo repite la comuna."""
        sector = (self.sector or '').strip().rstrip('.,;:').strip()
        if sector.lower() == (self.commune.name if self.commune_id else '').strip().lower():
            return ''
        return sector

    @property
    def verificado_publico(self):
        """La insignia "Verificado" que ve el público.

        18-10-2026 — 12 perfiles importados de Maipú traían is_verified=True
        de un seed viejo y se mostraban como "Verificado / Datos revisados"
        sin que nadie validara sus datos en ServiPlace. Se verifica a una
        PERSONA que reclamó o publicó su perfil: sin dueño no hay a quién
        verificar, así que la insignia no se muestra aunque el campo diga True.
        """
        return self.is_verified and self.owner_id is not None

    @property
    def has_professional_info(self):
        return bool(self.profession_title or self.institution or self.graduation_year or self.health_registry
                    or self.otros_estudios.strip())

    @property
    def lista_otros_estudios(self):
        return [linea.strip() for linea in (self.otros_estudios or '').splitlines() if linea.strip()]

    @property
    def comunas_cobertura(self):
        """Las otras comunas que atiende, en orden alfabético y sin la base (usa el prefetch si lo hay)."""
        return sorted((c for c in self.comunas_atendidas.all() if c.pk != self.commune_id), key=lambda c: c.name)

    @property
    def cobertura_texto(self):
        """Dónde atiende, en una frase para la ficha. Lo que entra a la búsqueda."""
        if self.atiende_toda_la_region and self.commune_id and self.commune.region_id:
            return f'Toda la {self.commune.region.name}'
        otras = self.comunas_cobertura
        if otras:
            nombres = [self.commune.name] + [c.name for c in otras]
            return ', '.join(nombres[:-1]) + ' y ' + nombres[-1]
        return ''

    def atiende_en(self, comuna):
        """¿Aparece en el listado de esa comuna? (base, cobertura o toda la región)."""
        if not comuna:
            return True
        if comuna.pk == self.commune_id:
            return True
        if self.atiende_toda_la_region and comuna.region_id and comuna.region_id == self.commune.region_id:
            return True
        return any(c.pk == comuna.pk for c in self.comunas_atendidas.all())

    def completitud(self):
        """Qué tan completo está el perfil y qué le falta, para el panel del dueño.

        15-11-2026 — Pedro: "debería dar más énfasis cuando completan su perfil".
        Solo cuenta lo que ayuda a que le escriban; la formación no se le pide a
        una tienda (no tiene).
        """
        es_tienda = self.category.group == Category.TIENDAS if self.category_id else False
        tiene_fotos = self.images.exists() if self.pk else False
        # En orden de lo que más mueve: el panel muestra los tres primeros que falten.
        # Las comunas van primero porque deciden en qué búsquedas aparece.
        puntos = [
            (bool(self.atiende_toda_la_region or self.comunas_cobertura or self.service_area),
             'Marca en qué comunas atiendes', 'cobertura'),
            (tiene_fotos, 'Agrega fotos de tus trabajos', 'fotos'),
            (bool(self.foto), 'Sube tu logo o una foto tuya', 'foto'),
            (self.whatsapp_confirmado, 'Confirma tu WhatsApp (sube en los listados)', ''),
            (len((self.description or '').strip()) >= 150, 'Cuenta con más detalle qué haces y cómo trabajas', 'servicio'),
            (bool(self.attends_home or self.attends_office or self.attends_online), 'Cuenta cómo atiendes', 'modalidad'),
            (bool(self.website or self.instagram), 'Agrega tu Instagram o tu sitio web', 'contacto'),
        ]
        # Ni a una tienda ni a la ficha de una empresa cargada desde su sitio (Max
        # Services SpA, Salón Amanda): la formación es de las personas.
        if not es_tienda and not self.de_sitio_oficial:
            puntos.append((self.has_professional_info, 'Agrega tu formación o tus cursos', 'formacion'))
        hechos = sum(1 for ok, _, _ in puntos if ok)
        return {
            'porcentaje': round(100 * hechos / len(puntos)),
            'faltan': [{'texto': texto, 'ancla': ancla} for ok, texto, ancla in puntos if not ok],
        }

    @property
    def is_student(self):
        """Todavía no se titula: declaró un año de titulación futuro."""
        from django.utils import timezone
        return bool(self.graduation_year and self.graduation_year > timezone.localdate().year)

    @property
    def modalities(self):
        return [
            etiqueta for activa, etiqueta in (
                (self.attends_home, 'A domicilio'),
                (self.attends_office, 'En consulta o local'),
                (self.attends_online, 'Online'),
            ) if activa
        ]

    @property
    def rubros(self):
        """El principal primero y después los otros (usa el prefetch si lo hay)."""
        return [self.category] + [c for c in self.otras_categorias.all() if c.pk != self.category_id]

    @property
    def pide_registro_salud(self):
        return any(c.pide_registro_salud for c in self.rubros)

    @property
    def pide_licencia_sec(self):
        return any(c.pide_licencia_sec for c in self.rubros)

    @property
    def whatsapp_confirmado(self):
        return self.whatsapp_confirmado_en is not None

    @property
    def destacado_vigente(self):
        return self.is_featured and (self.destacado_hasta is None or self.destacado_hasta > timezone.now())

    @property
    def destacado_de_cortesia(self):
        """Destacado puesto a mano, sin fecha: no se le vende encima, porque
        pagar le pondría término a algo que hoy no lo tiene."""
        return self.is_featured and self.destacado_hasta is None

    def aplicar_destacado(self, dias, ahora=None):
        """Lo llaman un pago confirmado (CompraDestacado.confirmar_pago) y, desde
        el 28-12-2026, el premio de un referido (accounts/referidos.py). Si sigue
        destacado, los días se suman al final; si no, corren desde hoy."""
        ahora = ahora or timezone.now()
        sigue = self.is_featured and self.destacado_hasta and self.destacado_hasta > ahora
        desde = self.destacado_hasta if sigue else ahora
        self.destacado_hasta = desde + timedelta(days=dias)
        self.is_featured = True
        Provider.objects.filter(pk=self.pk).update(is_featured=True, destacado_hasta=self.destacado_hasta)

    def recalcular_resenas(self):
        datos = self.resenas.filter(estado=Resena.PUBLICADA).aggregate(n=models.Count('id'),
                                                                        prom=models.Avg('estrellas'))
        self.resenas_count = datos['n']
        self.resenas_promedio = round(datos['prom'], 2) if datos['prom'] is not None else None
        Provider.objects.filter(pk=self.pk).update(resenas_count=self.resenas_count,
                                                   resenas_promedio=self.resenas_promedio)

    @property
    def estrellas_texto(self):
        """4,8 (como se escribe en Chile)."""
        if self.resenas_promedio is None:
            return ''
        return f'{self.resenas_promedio:.1f}'.replace('.', ',')

    # 20-11-2026 (Diego): "un informático no puede tener una certificación SEC, lo
    # mismo con los de la salud". El formulario ya limpia esos campos si el rubro no
    # los pide (18-10), pero un perfil que cambió de rubro, o uno cargado antes,
    # puede traer el dato y la fecha. El sello se muestra solo si ALGUNO de sus
    # rubros lo pide. El rubro se mira al final: solo cuando hay fecha.
    @property
    def registro_salud_comprobado(self):
        return bool(self.registro_salud_comprobado_en and self.health_registry and self.pide_registro_salud)

    @property
    def licencia_sec_comprobada(self):
        return bool(self.licencia_sec_comprobada_en and self.licencia_sec and self.pide_licencia_sec)

    @property
    def tiene_sellos(self):
        return self.whatsapp_confirmado or self.registro_salud_comprobado or self.licencia_sec_comprobada

    @property
    def url_confirmar_whatsapp(self):
        """El mensaje que el dueño manda desde SU WhatsApp al de ServiPlace. Que
        llegue desde ese número, con ese código, es lo que se comprueba."""
        numero = settings.DEFAULT_CONTACT_WHATSAPP
        if not numero or not self.whatsapp_codigo:
            return ''
        texto = f'Hola, confirmo mi WhatsApp en ServiPlace. Código: {self.whatsapp_codigo} ({self.business_name})'
        return f'https://wa.me/{numero}?{urlencode({"text": texto})}'

    @property
    def version_historia(self):
        """Cambia cuando cambia algo de lo que dibuja la historia de Instagram
        (directory/historia.py). Los sellos se dan con .update(), que no toca
        updated_at: por eso entran uno por uno y no basta con la fecha."""
        from .historia import DISENO
        partes = (
            DISENO, self.business_name, self.category.name, self.commune.name, self.profession_title,
            self.sector, self.short_description, self.foto.name if self.foto else '', self.modalities,
            [c.name for c in self.rubros[1:]], self.verificado_publico, self.whatsapp_confirmado,
            self.registro_salud_comprobado, self.licencia_sec_comprobada,
            [i.image.name for i in list(self.images.all())[:3]],
        )
        return hashlib.sha1(repr(partes).encode()).hexdigest()[:10]

    @property
    def url_historia(self):
        return reverse('directory:historia', kwargs={'slug': self.slug}) + f'?v={self.version_historia}'

    @property
    def enlace_historia(self):
        """El que se pega en el sticker de enlace: marcado para que GA4 cuente
        cuántas visitas trae cada historia (fuente instagram, medio historia)."""
        return (f'{settings.SITE_URL}{self.get_absolute_url()}'
                '?utm_source=instagram&utm_medium=historia&utm_campaign=ficha')


class ProviderImage(models.Model):
    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='providers/')
    alt_text = models.CharField(max_length=160, blank=True)
    is_cover = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['display_order', '-is_cover', 'id']
        verbose_name = 'imagen de prestador'
        verbose_name_plural = 'imagenes de prestadores'

    def __str__(self):
        return self.alt_text or f'Imagen de {self.provider}'


class ProviderApplication(models.Model):
    PENDING = 'pendiente'
    CONTACTED = 'contactado'
    APPROVED = 'aprobado'
    REJECTED = 'rechazado'

    STATUS_CHOICES = [
        (PENDING, 'Pendiente'),
        (CONTACTED, 'Contactado'),
        (APPROVED, 'Aprobado'),
        (REJECTED, 'Rechazado'),
    ]

    nombre_negocio = models.CharField(max_length=140)
    nombre_contacto = models.CharField(max_length=120)
    categoria = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='applications')
    telefono = models.CharField(max_length=30)
    whatsapp = models.CharField(max_length=30)
    instagram = models.CharField(max_length=120, blank=True)
    website = models.URLField(blank=True)
    anos_experiencia = models.PositiveSmallIntegerField(null=True, blank=True)
    horario_atencion = models.CharField(max_length=160, blank=True)
    sector = models.CharField(max_length=120)
    descripcion_servicio = models.TextField()
    acepta_contacto = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'postulacion de prestador'
        verbose_name_plural = 'postulaciones de prestadores'

    def __str__(self):
        return f'{self.nombre_negocio} - {self.get_status_display()}'


class ProviderReport(models.Model):
    """Reporte, solicitud de baja o corrección sobre un perfil. Lo llena el público."""
    REPORT = 'reporte'
    REMOVAL = 'baja'
    CORRECTION = 'correccion'
    # 17-10-2026 — Las vistas de "Reclamar perfil" y el panel de cuenta ya
    # usaban CLAIM y `claimant` desde la sesión autónoma del 04-09, pero el
    # modelo nunca los tuvo: el panel daba 500 a todo usuario con sesión.
    CLAIM = 'reclamo'
    KIND_CHOICES = [
        (REPORT, 'Reportar perfil'),
        (REMOVAL, 'Solicitar baja (soy el titular)'),
        (CORRECTION, 'Corregir datos'),
        (CLAIM, 'Reclamar perfil (es mío)'),
    ]

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name='reports')
    claimant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='claims',
        help_text='Quién reclama el perfil. Al aprobar, pasa a ser su dueño.',
    )
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=REPORT)
    reporter_name = models.CharField(max_length=120, blank=True)
    reporter_contact = models.CharField(max_length=160, blank=True)
    message = models.TextField()
    created_ip = models.GenericIPAddressField(null=True, blank=True)
    spam_flag = models.BooleanField(default=False)
    spam_reasons = models.CharField(max_length=200, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'reporte de perfil'
        verbose_name_plural = 'reportes de perfiles'

    def __str__(self):
        return f'{self.get_kind_display()} · {self.provider}'

    @property
    def is_resolved(self):
        return self.resolved_at is not None


class HistoriaInstagram(models.Model):
    """La historia con la ficha en el Instagram de ServiPlace (09-12-2026).

    Una por ficha (OneToOne): una ficha nunca se publica dos veces, aunque se
    confirme el WhatsApp de nuevo o se aprete dos veces el botón. Se da por
    publicada SOLO con el id que devuelve Instagram al publicar (media_id): sin
    esa prueba, cuenta como intento fallido y queda el error.
    """
    MAX_INTENTOS = 3

    provider = models.OneToOneField(Provider, on_delete=models.CASCADE, related_name='historia_ig')
    intentos = models.PositiveSmallIntegerField(default=0)
    media_id = models.CharField(max_length=40, blank=True)
    con_mencion = models.CharField('usuario etiquetado', max_length=30, blank=True)
    error = models.TextField(blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    publicada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'historia de Instagram'
        verbose_name_plural = 'historias de Instagram'

    def __str__(self):
        return f'Historia de {self.provider}'

    @property
    def publicada(self):
        return bool(self.media_id)


class HistoriaDiaria(models.Model):
    """La historia del día (11-12-2026). Diego: "la idea es que todos los días".

    Cada día sale una ficha en las historias de @serviplace.cl, rotando entre
    las que marcaron la casilla: la que lleva más tiempo sin salir. Una fila
    por fecha (unique): aunque el reloj llame varias veces, sale una sola.
    Igual que HistoriaInstagram, cuenta como publicada solo con el media_id.

    `publicando_desde` (15-12-2026) marca un intento en curso. Se guarda ANTES
    de llamar a Instagram: si gunicorn recicla el worker a mitad de la
    publicación (cada ~500 visitas), el intento queda contado y nadie lanza
    otro mientras tanto. Pasado PUBLICANDO_MAXIMO se da por cortado.
    """
    MAX_INTENTOS = 3
    PUBLICANDO_MAXIMO = timedelta(minutes=10)

    # 27-12-2026: cinco por día (instagram.TURNOS). Una fila por fecha y turno; las
    # filas de antes quedaron como el turno 0. `tip` es la historia informativa
    # (directory/contenido.py) que sale cuando no hay una ficha que pueda salir.
    fecha = models.DateField(db_index=True)
    turno = models.PositiveSmallIntegerField(default=0, db_default=0)
    provider = models.ForeignKey(Provider, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='historias_diarias')
    tip = models.CharField(max_length=60, blank=True, default='', db_default='')
    intentos = models.PositiveSmallIntegerField(default=0)
    media_id = models.CharField(max_length=40, blank=True)
    con_mencion = models.CharField('usuario etiquetado', max_length=30, blank=True)
    error = models.TextField(blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    publicada_en = models.DateTimeField(null=True, blank=True)
    publicando_desde = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-fecha', '-turno')
        verbose_name = 'historia del día'
        verbose_name_plural = 'historias del día'
        constraints = [models.UniqueConstraint(fields=['fecha', 'turno'], name='una_historia_por_turno')]

    def __str__(self):
        return f'Historia del {self.fecha:%d-%m-%Y}, turno {self.turno + 1}'

    @property
    def publicada(self):
        return bool(self.media_id)

    def publicandose(self, ahora=None):
        """Hay un intento en curso que todavía no se da por cortado."""
        ahora = ahora or timezone.now()
        return (not self.publicada and self.publicando_desde is not None
                and ahora - self.publicando_desde < self.PUBLICANDO_MAXIMO)


class CarruselPublicado(models.Model):
    """Un carrusel informativo del feed de @serviplace.cl (27-12-2026).

    Los textos viven en directory/contenido.py (CARRUSELES); aquí queda solo si
    salió. Uno por carrusel (slug único): ninguno se publica dos veces. Igual
    que la historia del día, `publicando_desde` se guarda antes de llamar a
    Instagram y cuenta como publicado solo con el media_id.
    """
    MAX_INTENTOS = 3
    PUBLICANDO_MAXIMO = timedelta(minutes=10)

    slug = models.CharField(max_length=60, unique=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    media_id = models.CharField(max_length=40, blank=True)
    error = models.TextField(blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    publicada_en = models.DateTimeField(null=True, blank=True)
    publicando_desde = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-publicada_en', '-creada_en')
        verbose_name = 'carrusel publicado'
        verbose_name_plural = 'carruseles publicados'

    def __str__(self):
        return self.slug

    @property
    def publicada(self):
        return bool(self.media_id)

    def publicandose(self, ahora=None):
        ahora = ahora or timezone.now()
        return (not self.publicada and self.publicando_desde is not None
                and ahora - self.publicando_desde < self.PUBLICANDO_MAXIMO)


class CredencialInstagram(models.Model):
    """El token de Instagram ya renovado (09-12-2026). Uno solo.

    El token largo de Instagram dura 60 días y se renueva con una llamada; la
    variable de entorno no se puede reescribir desde la app, así que el token
    renovado se guarda aquí. Si Diego pega un token nuevo en IG_ACCESS_TOKEN,
    `huella_env` deja de calzar y se vuelve a partir del de la variable.
    No va al admin: es un secreto.
    """
    token = models.TextField()
    huella_env = models.CharField(max_length=64)
    renovado_en = models.DateTimeField()
    vence_en = models.DateTimeField(null=True, blank=True)


class PlanDestacado(models.Model):
    """Lo que cobra ServiPlace por destacar una ficha (21-12-2026). Nombre, días y
    precio los define Diego en el admin. Un plan sin precio no se puede activar."""
    nombre = models.CharField(max_length=40, help_text='Como lo ve el profesional, por ejemplo "Destacado 7 días".')
    dias = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(365)])
    precio = models.PositiveIntegerField('precio en pesos', null=True, blank=True,
                                         validators=[MinValueValidator(1)])
    activo = models.BooleanField(default=False, help_text='Solo los activos se ofrecen.')
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['orden', 'dias']
        verbose_name = 'plan de destacado'
        verbose_name_plural = 'planes de destacado'

    def __str__(self):
        return self.nombre

    def clean(self):
        if self.activo and not self.precio:
            raise ValidationError({'precio': 'Ponle precio antes de activarlo.'})


class CompraDestacado(models.Model):
    """Un profesional eligió un plan. La ficha se destaca SOLO al confirmar el
    pago: hoy lo confirma Diego en /cuenta/comprobaciones/ (transferencia); con
    Mercado Pago lo confirmará su aviso, llamando a la misma confirmar_pago.
    Nombre, días y monto quedan copiados: si después cambia el plan, lo cobrado
    no cambia. Mismo diseño que MIRALO (commit 7168fc6)."""
    PENDIENTE, PAGADA, CANCELADA = 'pendiente', 'pagada', 'cancelada'
    ESTADOS = [(PENDIENTE, 'Pendiente de pago'), (PAGADA, 'Pagada'), (CANCELADA, 'Cancelada')]
    MANUAL, MERCADO_PAGO = 'manual', 'mercado_pago'
    MEDIOS = [(MANUAL, 'Transferencia'), (MERCADO_PAGO, 'Mercado Pago')]

    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, related_name='compras_destacado')
    plan = models.ForeignKey(PlanDestacado, on_delete=models.PROTECT, related_name='compras')
    nombre_plan = models.CharField(max_length=40)
    dias = models.PositiveSmallIntegerField()
    monto = models.PositiveIntegerField()
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE, db_index=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    pagada_en = models.DateTimeField(null=True, blank=True)
    medio = models.CharField(max_length=15, choices=MEDIOS, blank=True)
    referencia = models.CharField(max_length=80, blank=True,
                                  help_text='El número de pago de Mercado Pago, o una nota del pago a mano.')
    confirmada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-creada_en']
        verbose_name = 'compra de destacado'
        verbose_name_plural = 'compras de destacado'
        constraints = [
            # Una sola compra pendiente por ficha: elegir otro plan cancela la anterior.
            models.UniqueConstraint(fields=['provider'], condition=models.Q(estado='pendiente'),
                                    name='una_compra_destacado_pendiente_por_ficha'),
            # Un mismo pago no puede destacar dos veces.
            models.UniqueConstraint(fields=['referencia'], condition=~models.Q(referencia=''),
                                    name='referencia_de_pago_destacado_unica'),
        ]

    def __str__(self):
        return f'{self.nombre_plan} · {self.provider}'

    @classmethod
    def elegir(cls, provider, plan):
        """Queda una compra pendiente (la anterior, si había, se cancela). No destaca nada."""
        if not plan.activo or not plan.precio:
            raise ValidationError('Ese plan ya no está disponible.')
        if provider.destacado_de_cortesia:
            raise ValidationError('Tu ficha ya está destacada sin fecha de término.')
        with transaction.atomic():
            cls.objects.filter(provider=provider, estado=cls.PENDIENTE).update(estado=cls.CANCELADA)
            return cls.objects.create(provider=provider, plan=plan, nombre_plan=plan.nombre,
                                      dias=plan.dias, monto=plan.precio)

    def confirmar_pago(self, medio, referencia='', usuario=None, ahora=None):
        """Marca la compra pagada y destaca la ficha. Si ya estaba pagada no hace
        nada y devuelve False: dos clics (o un aviso de pago repetido) no suman
        los días dos veces."""
        ahora = ahora or timezone.now()
        with transaction.atomic():
            compra = CompraDestacado.objects.select_for_update().get(pk=self.pk)
            if compra.estado == self.PAGADA:
                return False
            if compra.estado != self.PENDIENTE:
                raise ValidationError('La compra está cancelada: el profesional tiene que elegir el plan de nuevo.')
            compra.estado, compra.pagada_en, compra.medio = self.PAGADA, ahora, medio
            compra.referencia, compra.confirmada_por = referencia, usuario
            compra.save()
            Provider.objects.select_for_update().get(pk=compra.provider_id).aplicar_destacado(compra.dias, ahora)
        self.refresh_from_db()
        return True

    def cancelar(self):
        if self.estado != self.PENDIENTE:
            raise ValidationError('Solo se cancela una compra pendiente.')
        self.estado = self.CANCELADA
        self.save(update_fields=['estado'])


class Resena(models.Model):
    """Reseña de un cliente (21-12-2026). Solo se deja con el link personal que
    el profesional le manda a su cliente (directory/resenas.py): cada link sirve
    una vez (nonce único). Nada se publica sin que Diego la apruebe, y el
    profesional puede responder una vez (editable)."""
    PENDIENTE, PUBLICADA, RECHAZADA = 'pendiente', 'publicada', 'rechazada'
    ESTADOS = [(PENDIENTE, 'Por revisar'), (PUBLICADA, 'Publicada'), (RECHAZADA, 'Rechazada')]

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name='resenas')
    nonce = models.CharField(max_length=32, unique=True, editable=False)
    autor = models.CharField('nombre', max_length=60)
    estrellas = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    texto = models.TextField('comentario', max_length=1000)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE, db_index=True)
    respuesta = models.TextField('respuesta del profesional', max_length=600, blank=True)
    respondida_en = models.DateTimeField(null=True, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    publicada_en = models.DateTimeField(null=True, blank=True)
    created_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-creada_en']
        verbose_name = 'reseña'
        verbose_name_plural = 'reseñas'
        indexes = [models.Index(fields=['provider', 'estado'])]

    def __str__(self):
        return f'{self.estrellas}★ {self.autor} · {self.provider}'

    @property
    def autor_publico(self):
        """"Juan Pérez" sale como "Juan P.": basta para dar confianza y no expone el apellido."""
        partes = self.autor.split()
        if len(partes) < 2:
            return self.autor
        return f'{partes[0]} {partes[1][0].upper()}.'

    def save(self, *args, **kwargs):
        if self.estado == self.PUBLICADA and not self.publicada_en:
            self.publicada_en = timezone.now()
        super().save(*args, **kwargs)
        self.provider.recalcular_resenas()

    def delete(self, *args, **kwargs):
        provider = self.provider
        resultado = super().delete(*args, **kwargs)
        provider.recalcular_resenas()
        return resultado
