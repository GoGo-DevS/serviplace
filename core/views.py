import logging

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.db.models import Count, Prefetch, Q
from django.urls import reverse
from urllib.parse import urlencode
from django.utils import timezone
from django.views.decorators.csrf import requires_csrf_token
from django.middleware.csrf import REASON_NO_CSRF_COOKIE

from accounts.forms import RegisterForm
from directory.catalogo import categorias_por_grupo, perfiles_por_rubro
from directory.models import Category, Commune, Provider, ProviderImage, Region
from leads.models import LeadEvent
from directory import seo
from core import guias, preguntas_frecuentes, profesiones
from leads.registro import registrar


def home(request):
    ref_code = request.GET.get('ref', '')
    registrar(request, LeadEvent.PAGE_VIEW, origen='home')
    categories = Category.objects.filter(is_active=True)
    # Destacados = lo mejor del directorio, no lo primero que aparezca: solo
    # perfiles públicos (con dueño) Y con logo o foto. Mientras no haya
    # ninguno, la sección no se muestra (18-10-2026: se veían 12 importados
    # sin logo, marcados "Verificado" sin estarlo).
    featured_providers = (
        Provider.objects.publicos().exclude(foto='')
        .select_related('category', 'commune').prefetch_related('otras_categorias').distinct()
        .prefetch_related(Prefetch('images', queryset=ProviderImage.objects.filter(is_cover=True), to_attr='portadas'))
        .por_confianza()[:6]
    )
    publicos = Provider.objects.publicos()
    total_providers = publicos.count()
    communes_count = Commune.objects.filter(is_active=True, providers__in=publicos).distinct().count()
    regions_with_communes = Region.objects.filter(is_active=True).prefetch_related(
        Prefetch('communes', queryset=Commune.objects.filter(is_active=True).order_by('name'), to_attr='active_communes')
    ).order_by('name')

    context = {
        'categories': categories,
        'grupos': categorias_por_grupo(),
        'featured_providers': featured_providers,
        'total_providers': total_providers,
        'communes_count': communes_count,
        'regions_with_communes': regions_with_communes,
        'ref_code': ref_code,
        # El schema de la organización va SOLO acá (auditoría de Jorge): el
        # resto de las páginas la referencia por @id.
        'jsonld': seo.como_script(seo.organizacion_y_sitio()),
        'guias_vecinos': [g for g in guias.GUIAS if g['publico'] == 'vecinos'],
        'page_title': 'ServiPlace: maestros y profesionales en tu comuna',
        'meta_description': 'Gásfiter, electricista, kinesiólogo, psicólogo, profe particular y más en tu comuna. Contacto directo por WhatsApp, sin comisión.',
        'og_title': 'SERVIPLACE — Maestros y profesionales en tu comuna',
        'og_description': settings.SITE_DESCRIPTION,
    }
    return render(request, 'core/home.html', context)


def join(request):
    """`/sumate/` manda al flujo de autoservicio.

    05-09-2026 — Esta vista todavía usaba `ProviderApplicationForm`, el
    formulario de "postula y te contactamos para revisar antes de publicar".
    Ese flujo murió con el pivot Yapo (27-06): hoy cualquiera se registra y
    publica de inmediato desde `accounts`. El formulario ya no existía y la
    importación tumbaba el arranque entero del sitio.

    La URL se conserva porque está en el sitemap y en enlaces compartidos; el
    `?ref=` del programa de referidos se pasa de largo para no perderlo.

    15-11-2026 — Quien llega sin cuenta va al REGISTRO, no al login. Antes iba
    a `/cuenta/publicar/`, que exige sesión, y terminaba en "Iniciar sesión":
    justo el negocio nuevo que invitamos por Instagram (todavía no tiene
    cuenta) veía una pantalla para gente que ya la tiene. El registro recibe
    `next` (al terminar abre "Publicar") y el `ref` de referidos, que antes se
    perdía en el camino por el login.
    """
    publicar = reverse('accounts:provider_create')
    ref = request.GET.get('ref', '').strip()
    if request.user.is_authenticated:
        return redirect(f'{publicar}?{urlencode({"ref": ref})}' if ref else publicar)
    params = {'next': publicar}
    if ref:
        params['ref'] = ref
    return redirect(f"{reverse('accounts:register')}?{urlencode(params)}")


def robots_txt(request):
    """`/robots.txt`. Permite todo lo público y bloquea lo que no es contenido.

    05-09-2026 — `config/urls.py` ya la enrutaba y la vista no existía: la
    sesión autónoma paró a mitad de la fase SEO. Sin este archivo el sitio
    arranca igual, pero Google rastrea el panel de cuenta y el admin, y esas
    URLs no aportan nada al índice.

    Texto plano y sin plantilla a propósito: un robots.txt con HTML por
    accidente lo ignora todo rastreador.
    """
    # 15-11-2026: /prestadores/<slug>/whatsapp/ es la redirección que registra el
    # clic y abre wa.me. No es contenido: cada tarjeta y cada ficha la enlazan
    # (con ?desde=tarjeta y ?desde=ficha), así que Google gastaba rastreo en
    # decenas de redirecciones mientras 81 páginas reales esperaban "descubiertas
    # sin indexar". El clic de la gente no cambia (robots.txt no la afecta).
    lineas = [
        'User-agent: *',
        'Disallow: /cuenta/',
        'Disallow: /admin/',
        'Disallow: /prestadores/*/whatsapp/',
        'Allow: /',
        '',
        f'Sitemap: {settings.SITE_URL}/sitemap.xml',
        '',
    ]
    from django.http import HttpResponse
    return HttpResponse('\n'.join(lineas), content_type='text/plain; charset=utf-8')


def llms_txt(request):
    """`/llms.txt`: ServiPlace explicado en texto simple para los asistentes con IA.

    20-11-2026 — Karla Barrientos (Temuco) se inscribió porque su asistente con IA
    le recomendó ServiPlace buscando en Google. Este archivo (formato llms.txt) les
    dice qué es el sitio, qué comprueba y dónde están las páginas que importan.
    Solo rubros con perfiles publicados y ningún dato de personas.

    23-11-2026 (decisión de GPT SEO y Diego): los listados enlazados salen de la
    misma decisión que el sitemap (directory/indexables.py). Ningún enlace apunta
    a un listado con noindex (repetido por SP-20 o bajo el umbral). Los rubros
    sin página indexable se nombran sin enlace: que el servicio exista le sirve
    al asistente aunque no queramos posicionar ese listado en Google.
    """
    from django.http import HttpResponse
    from directory import indexables
    base = settings.SITE_URL.rstrip('/')
    enlaces, sin_pagina = indexables.rubros_para_asistentes()

    def perfiles(n):
        return f"{n} {'perfil' if n == 1 else 'perfiles'}"

    lineas = [
        '# ServiPlace',
        '',
        '> Directorio chileno gratuito de maestros y profesionales independientes por comuna. Cada '
        'profesional publica su ficha y los clientes le escriben directo por WhatsApp. ServiPlace no cobra '
        'comisión ni intermedia el pago.',
        '',
        'Cada ficha muestra el rubro, las comunas que atiende, si atiende a domicilio, en un local u online, '
        'su formación y lo que ServiPlace comprobó: WhatsApp confirmado, licencia SEC (rubros de gas, '
        'electricidad y climatización, revisada en el buscador público de la SEC) y registro de la '
        'Superintendencia de Salud (rubros de salud). Publicar es gratis.',
        '',
        # 27-11-2026: ChatGPT leía /terminos-de-uso para saber si es gratis o cobra comisión.
        f'Respuestas cortas (gratis, comisión, contacto, sellos, cómo publicar): '
        f'[Preguntas frecuentes]({base}{reverse("core:preguntas_frecuentes")})',
        '',
        '## Buscar un profesional',
        f'- [Todos los servicios]({base}/servicios/)',
    ]
    for f in enlaces:
        lineas.append(f'- [{f.nombre}]({base}{f.url}): {perfiles(f.n)}')
    if sin_pagina:
        lineas += [
            '',
            '## Otros servicios con perfiles publicados',
            'Tienen pocos perfiles por ahora y su listado no está en el índice de Google. Se buscan desde '
            'Todos los servicios.',
        ]
        lineas += [f'- {f.nombre}: {perfiles(f.n)}' for f in sin_pagina]
    # 25-11-2026: ChatGPT ya trae profesionales (GA4: chatgpt.com desde el 15-11,
    # 3 de los 4 registros del 22 al 24-11) y los manda a /profesionales/<rubro>/.
    # Esas páginas no estaban en este archivo: se listan todas las que existen,
    # con la misma regla que la vista `profesion` (rubro activo, no tienda, con
    # contenido en core/profesiones.py), para quien pregunta dónde publicar.
    lineas += [
        '',
        '## Para profesionales: publicar tus servicios gratis',
        '',
        'Si ofreces un servicio en Chile y buscas dónde publicarlo: publicar en ServiPlace es gratis, '
        'no cobra comisión y los clientes te escriben directo a tu WhatsApp. Cada especialidad tiene una '
        'página con lo que piden sus clientes y qué poner en el perfil.',
        '',
        f'- [Publicar gratis]({base}{reverse("accounts:register")})',
        f'- [Cómo funciona para profesionales]({base}{reverse("core:para_profesionales")})',
    ]
    especialidades = (Category.objects.filter(is_active=True).exclude(group=Category.TIENDAS)
                      .order_by('display_order', 'name'))
    for c in especialidades:
        contenido = profesiones.para(c.slug)
        if contenido:
            url = base + reverse('core:profesion', kwargs={'rubro': c.slug})
            lineas.append(f"- [{contenido['titulo']}]({url})")
    lineas += [
        '',
        '## Guías',
    ]
    for g in guias.GUIAS:
        lineas.append(f"- [{g['titulo']}]({base}{reverse('core:guia', kwargs={'slug': g['slug']})}): {g['resumen']}")
    lineas += [
        '',
        '## Sobre ServiPlace',
        f'- [Sobre el proyecto]({base}{reverse("core:about")})',
        f'- [Preguntas frecuentes]({base}{reverse("core:preguntas_frecuentes")})',
        f'- [Seguridad y confianza]({base}{reverse("core:trust_and_safety")})',
        f'- [Contacto]({base}{reverse("core:contact")})',
        '',
    ]
    return HttpResponse('\n'.join(lineas), content_type='text/plain; charset=utf-8')


def para_profesionales(request):
    """`/profesionales/`: la puerta de entrada de los profesionales independientes.

    17-10-2026 — Nace de una conversación con una kinesióloga de Concepción:
    a quien recién se titula, LinkedIn y los portales de empleo lo ponen a
    competir por un contrato, pero si atiende por su cuenta lo que necesita
    son pacientes, alumnos o clientes que lo encuentren en su comuna. Esta
    página le habla a esa persona; el producto es el mismo directorio.
    """
    registrar(request, LeadEvent.PAGE_VIEW, origen='profesionales')
    grupos = categorias_por_grupo(solo_grupos=[
        Category.SALUD, Category.EDUCACION, Category.BELLEZA, Category.PROFESIONAL,
    ])
    return render(
        request,
        'core/para_profesionales.html',
        {
            'grupos': grupos,
            'anio_actual': timezone.localdate().year,
            # 28-12-2026: el enlace de referido apunta acá; el código sigue al registro.
            'ref_code': request.GET.get('ref', '').strip()[:40],
            'page_title': 'Para profesionales independientes y recién titulados | SERVIPLACE',
            'meta_description': (
                'Kinesiólogos, psicólogos, nutricionistas, profes particulares y más: crea tu perfil gratis, '
                'muestra tu título y recibe consultas de tu comuna directo en tu WhatsApp. Sin comisión.'
            ),
            'og_title': 'Tus primeros clientes empiezan con un perfil — SERVIPLACE',
            'og_description': 'Crea tu perfil profesional gratis y recibe consultas directo en tu WhatsApp.',
        },
    )


def preguntas(request):
    """`/preguntas-frecuentes/` (27-11-2026): si es gratis, si cobra comisión, cómo
    se contacta a un profesional y qué comprueba cada sello. Contenido y fuentes en
    core/preguntas_frecuentes.py; ChatGPT entraba por los términos buscando esto."""
    path = request.path
    titulo = 'Preguntas frecuentes sobre ServiPlace'
    descripcion = ('ServiPlace es gratis y no cobra comisión. Cómo contactar a un profesional, qué comprueba '
                   'cada sello y cómo publicar tus servicios.')
    enlazadas = [
        (p, r, [(texto, reverse(nombre)) for texto, nombre in enlaces])
        for p, r, enlaces in preguntas_frecuentes.PREGUNTAS
    ]
    return render(request, 'core/preguntas_frecuentes.html', {
        'preguntas': enlazadas,
        'actualizado': preguntas_frecuentes.ACTUALIZADO,
        'page_title': 'Preguntas frecuentes: ServiPlace es gratis y sin comisión',
        'meta_description': descripcion,
        'jsonld': seo.como_script(
            seo.miga([('Inicio', '/'), ('Preguntas frecuentes', path)]),
            seo.pagina(titulo, path, descripcion),
            seo.preguntas(preguntas_frecuentes.pares()),
        ),
    })


def about(request):
    return render(
        request,
        'core/about.html',
        {
            'page_title': 'Qué es ServiPlace | Directorio de maestros y profesionales',
            'meta_description': 'ServiPlace es un directorio chileno de maestros y profesionales independientes por comuna, hecho por GoGoDevS. Contacto directo por WhatsApp, sin comisión.',
        },
    )


MOTIVOS_CONTACTO = [
    ('publicar', 'Quiero publicar mi perfil', 'Te ayudamos a dejarlo listo.',
     'Hola, quiero publicar mi perfil en ServiPlace y tengo una duda.'),
    ('corregir', 'Corregir o reclamar un perfil', 'Si tu negocio aparece con datos que no son.',
     'Hola, quiero corregir o reclamar un perfil en ServiPlace.'),
    ('datos', 'Mis datos o borrar mi perfil', 'Ver, corregir o borrar lo que tenemos de ti.',
     'Hola, escribo por mis datos personales en ServiPlace.'),
    ('otro', 'Otra consulta', 'Ideas, prensa o reportar un problema.',
     'Hola, tengo una consulta sobre ServiPlace.'),
]


def contact(request):
    numero = settings.DEFAULT_CONTACT_WHATSAPP
    motivos = [
        {'clave': clave, 'titulo': titulo, 'detalle': detalle,
         'url': f'https://wa.me/{numero}?{urlencode({"text": texto})}'}
        for clave, titulo, detalle, texto in MOTIVOS_CONTACTO
    ] if numero else []
    return render(
        request,
        'core/contact.html',
        {
            'motivos': motivos,
            'page_title': 'Contacto | ServiPlace',
            'meta_description': 'Escríbenos por WhatsApp para publicar tu perfil, reclamar o corregir uno que ya aparece, o pedir que borremos tus datos.',
        },
    )


def links(request):
    """El enlace de la bio de Instagram. Solo los rubros con perfiles: un botón
    que lleva a un listado vacío es lo primero que ve alguien que llega de IG."""
    registrar(request, LeadEvent.PAGE_VIEW, origen='links')
    numero = settings.DEFAULT_CONTACT_WHATSAPP
    texto = 'Hola, vengo del Instagram de ServiPlace.'
    return render(
        request,
        'core/links.html',
        {
            'grupos': [g for g in categorias_por_grupo() if g['total']],
            'total_perfiles': Provider.objects.publicos().count(),
            'whatsapp_url': f'https://wa.me/{numero}?{urlencode({"text": texto})}' if numero else '',
            'page_title': 'ServiPlace: todos los enlaces',
            'meta_description': 'Busca maestros y profesionales independientes por comuna o publica tu servicio gratis en ServiPlace.',
            'robots': 'noindex, follow',
        },
    )


def privacy(request):
    return render(
        request,
        'core/privacy.html',
        {
            'page_title': 'Política de privacidad | ServiPlace',
            'meta_description': 'Qué datos usa ServiPlace, para qué, con quién se comparten y cómo pedir que los corrijamos o borremos. Incluye Google Analytics y el CV.',
        },
    )


def terms(request):
    return render(
        request,
        'core/terms.html',
        {
            'page_title': 'Términos de uso | ServiPlace',
            'meta_description': 'Términos de uso de ServiPlace: cómo funciona el directorio, qué es responsabilidad de cada perfil y cómo pedir una corrección o la baja.',
        },
    )


def trust_and_safety(request):
    return render(
        request,
        'core/trust_and_safety.html',
        {
            'page_title': 'Seguridad y confianza | ServiPlace',
            'meta_description': 'Recomendaciones antes de contratar a un maestro o profesional: pide cotización clara, revisa su formación y acuerda precio y alcance por escrito.',
            'og_title': 'Seguridad y confianza en SERVIPLACE',
            'og_description': 'SERVIPLACE es una vitrina local para contactar prestadores directamente por WhatsApp en todo Chile.',
        },
    )



# ---- Contenido para posicionar (18-10-2026): profesiones y guías ----------

def profesion(request, rubro):
    """`/profesionales/<rubro>/`: la página de una especialidad para quien
    OFRECE (contenido en core/profesiones.py)."""
    contenido = profesiones.para(rubro)
    categoria = Category.objects.filter(slug=rubro, is_active=True).exclude(group=Category.TIENDAS).first()
    if not contenido or not categoria:
        raise Http404('Especialidad sin página')
    n_publicos = Provider.objects.publicos().del_rubro(categoria).count()
    grupo = dict(Category.GROUP_CHOICES).get(categoria.group, '')
    hermanas = [c for c in Category.objects.filter(is_active=True, group=categoria.group).exclude(pk=categoria.pk)
                .order_by('display_order', 'name') if profesiones.para(c.slug)]
    path = request.path
    registrar(request, LeadEvent.PAGE_VIEW, origen=f'profesion-{rubro}'[:120], category_slug=rubro,
              group=categoria.group)
    titulo = f"{contenido['titulo']} | ServiPlace"
    return render(request, 'core/profesion.html', {
        'c': contenido,
        'categoria': categoria,
        'grupo': grupo,
        'n_publicos': n_publicos,
        'hermanas': hermanas,
        'guias_profesionales': guias.de_profesionales(),
        'guias_rubro': guias.para_rubro(rubro),
        'page_title': titulo,
        'meta_description': contenido['meta'],
        'jsonld': seo.como_script(
            seo.miga([('Inicio', '/'), ('Para profesionales', reverse('core:para_profesionales')),
                      (categoria.name, path)]),
            seo.pagina(contenido['h1'], path, contenido['meta']),
            seo.preguntas(contenido['faq']),
        ),
    })


def guias_indice(request):
    path = request.path
    return render(request, 'core/guias.html', {
        'para_vecinos': [g for g in guias.GUIAS if g['publico'] == 'vecinos'],
        'para_profesionales': guias.de_profesionales(),
        'page_title': 'Guías para contratar y para trabajar por tu cuenta | ServiPlace',
        'meta_description': ('Cómo verificar a un profesional de la salud o a un instalador SEC, qué acordar con '
                             'un maestro, boleta de honorarios 2026 e inicio de actividades en el SII.'),
        'jsonld': seo.como_script(seo.miga([('Inicio', '/'), ('Guías', path)])),
    })


def _oferta_de_la_guia(slugs, mapa_indexables):
    """Los rubros de `slugs` que tienen perfiles públicos, con adónde enlazarlos
    (tanda SEO del 01-01-2027, guias/_oferta_salud.html).

    [{categoria, n, sello, enlaces: [Listado], fichas: [Provider]}], en el orden de
    `slugs`. Un rubro sin perfiles no está en el mapa y no aparece. Los enlaces son
    los de /llms.txt y la barra lateral (indexables.destinos_indexables_por_rubro):
    nunca un listado con noindex. Si el rubro no tiene ninguno indexable (un perfil,
    bajo el umbral), se enlazan sus fichas, que son indexables. `sello` cuenta los
    perfiles con el registro de salud comprobado, solo en profesiones de salud.

    Consultas fijas (G-04): las categorías, los perfiles con el sello y las fichas
    a enlazar, una vez cada una. Los conteos salen del mapa, que ya está hecho.
    """
    from directory import indexables
    destinos = indexables.destinos_indexables_por_rubro(mapa_indexables)
    categorias = {c.slug: c for c in Category.objects.filter(slug__in=slugs, is_active=True)}
    con_sello = set(Provider.objects.publicos().filter(registro_salud_comprobado_en__isnull=False)
                    .exclude(health_registry='').values_list('pk', flat=True))
    filas, sin_listado = [], set()
    for slug in slugs:
        categoria = categorias.get(slug)
        url = reverse('directory:listado_rubro', kwargs={'rubro': slug})
        fila = mapa_indexables.get(url)
        if categoria is None or fila is None or not fila.n:
            continue
        enlaces = destinos.get(url) or []
        if not enlaces:
            sin_listado |= fila.ids
        filas.append({'categoria': categoria, 'n': fila.n, 'ids': fila.ids, 'enlaces': enlaces,
                      'sello': len(fila.ids & con_sello) if categoria.pide_registro_salud else 0})
    fichas = {}
    if sin_listado:
        fichas = {p.pk: p for p in Provider.objects.publicos().filter(pk__in=sin_listado)
                  .only('pk', 'slug', 'business_name').order_by('business_name', 'pk')}
    for f in filas:
        f['fichas'] = [] if f['enlaces'] else [p for p in fichas.values() if p.pk in f['ids']][:3]
    return [f for f in filas if f['enlaces'] or f['fichas']]


def guia(request, slug):
    datos = guias.POR_SLUG.get(slug)
    if not datos:
        raise Http404('Guía inexistente')
    path = request.path
    mismas = [g for g in guias.GUIAS if g['slug'] != slug and g['publico'] == datos['publico']]
    otras = [g for g in guias.GUIAS if g['slug'] != slug and g['publico'] != datos['publico']]
    # Especialidades de la guía: a la página para profesionales de cada una (abajo)
    # y, en la barra lateral, a sus listados INDEXABLES. 01-12-2026: antes se
    # enlazaba /servicios/<rubro>/ con que tuviera un perfil, aunque ese listado
    # llevara noindex (umbral SP-01 o conjunto repetido SP-20). Ahora la misma
    # regla del hub y de /llms.txt (indexables.destinos_indexables_por_rubro).
    rubros, listados, oferta = [], [], []
    mapa_indexables = None
    if datos['rubros'] or datos.get('rubros_oferta'):
        from directory import indexables
        mapa_indexables = indexables.mapa()
    if datos.get('rubros_oferta'):
        oferta = _oferta_de_la_guia(datos['rubros_oferta'], mapa_indexables)
    if datos['rubros']:
        con_perfiles = perfiles_por_rubro(Provider.objects.publicos())
        destinos = indexables.destinos_indexables_por_rubro(mapa_indexables)
        vistos = set()
        for categoria in Category.objects.filter(slug__in=datos['rubros'], is_active=True).order_by('name'):
            rubros.append({'categoria': categoria, 'n': con_perfiles.get(categoria.slug, 0)})
            url_rubro = reverse('directory:listado_rubro', kwargs={'rubro': categoria.slug})
            for d in destinos.get(url_rubro, ()):
                if d.url not in vistos:
                    vistos.add(d.url)
                    listados.append(d)
    preguntas = datos.get('preguntas') or []
    registrar(request, LeadEvent.PAGE_VIEW, origen=f'guia-{slug}'[:120])
    return render(request, f'guias/{slug}.html', {
        'guia': datos,
        'relacionadas': (mismas + otras)[:4],
        'rubros': rubros,
        'listados': listados,
        'oferta': oferta,
        'preguntas': preguntas,
        'page_title': f"{datos['title']} | ServiPlace",
        'meta_description': datos['meta'],
        'og_type': 'article',
        'jsonld': seo.como_script(
            seo.miga([('Inicio', '/'), ('Guías', reverse('core:guias')), (datos['titulo'], path)]),
            seo.articulo(datos, path),
            # FAQPage solo si la guía trae preguntas, y con el mismo texto que se ve.
            seo.preguntas(preguntas),
        ),
    })


log_csrf = logging.getLogger('serviplace.csrf')


@requires_csrf_token
def csrf_fallo(request, reason=''):
    """El 403 de CSRF, en castellano y con una salida (CSRF_FAILURE_VIEW).

    15-11-2026: en los registros de Render, "POST /cuenta/registro/ 403" justo
    después de un registro que sí había creado la cuenta, y de alguien que aún
    no la tenía. La persona veía "Forbidden (403) CSRF verification failed" en
    inglés, creía que el registro había fallado y se iba. Ahora:
      - con la sesión iniciada (la cuenta ya existe): sigue en el paso 2;
      - sin sesión, en el registro: el mismo formulario con su correo puesto y
        un token nuevo, para reenviar con solo escribir la contraseña;
      - en cualquier otro lado: qué pasó y qué hacer.
    Nunca se ejecuta lo que se envió: sin un token válido no se guarda nada.
    El motivo queda en el log para saber cuál de los casos es el que ocurre.
    """
    sin_cookies = reason == REASON_NO_CSRF_COOKIE and not request.COOKIES
    log_csrf.warning(
        'CSRF %s %s: %s | sesion=%s | sin_cookies=%s | ua=%s | referer=%s',
        request.method, request.path, reason, request.user.is_authenticated, sin_cookies,
        request.META.get('HTTP_USER_AGENT', '')[:160], request.META.get('HTTP_REFERER', '')[:160],
    )
    en_registro = request.path == reverse('accounts:register')
    en_login = request.path == reverse('accounts:login')
    if request.user.is_authenticated and (en_registro or en_login):
        if Provider.objects.filter(owner=request.user).exists():
            messages.info(request, 'Ya tenías la sesión iniciada. Este es tu panel.')
            return redirect('accounts:dashboard')
        messages.info(request, 'Tu cuenta ya quedó creada. Sigue con tu ficha: es el paso 2 de 2.')
        return redirect('accounts:provider_create')
    if en_registro and request.method == 'POST':
        form = RegisterForm(initial={
            'email': request.POST.get('email', '')[:254],
            'whatsapp': request.POST.get('whatsapp', '')[:30],
        })
        # El correo ya está puesto: lo único que falta escribir es la contraseña.
        form.fields['email'].widget.attrs.pop('autofocus', None)
        form.fields['password1'].widget.attrs['autofocus'] = True
        ref_code = request.POST.get('ref', '')[:40]
        siguiente = request.POST.get('next', '')[:300]
        return render(request, 'accounts/register.html', {
            'form': form, 'ref_code': ref_code, 'next': siguiente,
            'csrf_aviso': True, 'sin_cookies': sin_cookies,
            'page_title': 'Crear cuenta gratis | ServiPlace', 'robots': 'noindex',
        }, status=403)
    return render(request, 'core/csrf_fallo.html', {
        'sin_cookies': sin_cookies,
        'page_title': 'No pudimos guardar el envío | ServiPlace', 'robots': 'noindex',
    }, status=403)
