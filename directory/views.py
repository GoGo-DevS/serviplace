import hmac
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db.models import Count, F, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from leads.models import LeadEvent
from leads.registro import es_bot, es_de_la_casa, registrar, sanear_busqueda

from core import guias

from . import cercanas, contenido, indexables, instagram, seo
from .busqueda import rubros_de_la_busqueda, rubros_relacionados
from .catalogo import categorias_por_grupo, grupos_de, perfiles_por_rubro
from .historia import dibujar as dibujar_historia
from .models import Category, Commune, HistoriaDiaria, Provider, ProviderImage, Region, Resena

# Cuántos prestadores por página. 24 entra en 3 columnas en escritorio y en 2
# en tablet sin dejar una fila coja, y en el teléfono son ~6 pantallas de
# scroll en vez de 190.
PROVEEDORES_POR_PAGINA = 24


# Filtro "cómo atiende" (27-12-2026): ?modalidad= se puede repetir; sale quien
# atiende de CUALQUIERA de las formas marcadas (una ficha puede tener las tres).
# Es un filtro, no una página: el listado filtrado queda fuera del índice y su
# canonical es la URL limpia, así no compite con "Gásfiter en Maipú".
MODALIDADES = {'domicilio': ('attends_home', 'A domicilio'),
               'local': ('attends_office', 'En consulta o local'),
               'online': ('attends_online', 'Online')}


def modalidades_pedidas(request):
    pedidas = request.GET.getlist('modalidad')
    return [m for m in MODALIDADES if m in pedidas]


def url_listado(categoria=None, grupo=None, comuna=None):
    """La URL limpia de un listado. Nada indexable vive detrás de ?parametro
    (auditoría de Jorge: cada combinación paramétrica es una URL distinta para
    Google y dispersa la autoridad en vez de concentrarla)."""
    rubro = categoria.slug if categoria else (Category.GROUP_SLUGS.get(grupo) if grupo else None)
    if rubro and comuna:
        return reverse('directory:listado_rubro_comuna', kwargs={'rubro': rubro, 'comuna': comuna.slug})
    if rubro:
        return reverse('directory:listado_rubro', kwargs={'rubro': rubro})
    if comuna:
        return reverse('directory:listado_comuna', kwargs={'comuna': comuna.slug})
    return reverse('directory:provider_list')


def _resolver_rubro(rubro):
    """(categoría, grupo) a partir del primer tramo de la URL, o 404."""
    categoria = Category.objects.filter(slug=rubro, is_active=True).first()
    if categoria:
        return categoria, None
    grupo = Category.GROUP_POR_SLUG.get(rubro)
    if grupo:
        return None, grupo
    raise Http404


def _termino_ga4(query, categoria, rubros):
    """El término de búsqueda que va a GA4 (SP-12, 15-11-2026).

    Antes iba el texto libre tal cual (hasta 80 caracteres): si alguien buscaba
    un nombre o un teléfono, ese dato personal llegaba a Google. Ahora va solo
    el nombre del rubro (de la página o el que nombra la búsqueda) o
    'sin rubro'. El texto completo, saneado, queda en LeadEvent (base propia).
    """
    if categoria:
        return categoria.nombre_busqueda
    if not query:
        return ''
    rubro = Category.objects.filter(pk__in=rubros).order_by('display_order', 'name').first() if rubros else None
    return rubro.nombre_busqueda if rubro else 'sin rubro'


def provider_list(request):
    """`/servicios/`: el directorio completo y la búsqueda por texto.

    Los filtros por parámetro (?categoria=, ?comuna=, ?grupo=) ya no se sirven
    acá: redirigen con 301 a su URL limpia. Así siguen funcionando los enlaces
    viejos y el formulario de filtros, sin que Google vea dos URLs por página.
    """
    query = request.GET.get('q', '').strip()
    cat_slug = request.GET.get('categoria', '').strip()
    com_slug = request.GET.get('comuna', '').strip()
    grupo = request.GET.get('grupo', '').strip()
    grupo = Category.GROUP_POR_SLUG.get(grupo, grupo if grupo in dict(Category.GROUP_CHOICES) else '')
    categoria = Category.objects.filter(slug=cat_slug, is_active=True).first() if cat_slug else None
    comuna = Commune.objects.filter(slug=com_slug, is_active=True).first() if com_slug else None

    if not query and (categoria or comuna or grupo):
        destino = url_listado(categoria, None if categoria else grupo, comuna)
        resto = [('modalidad', m) for m in modalidades_pedidas(request)]
        if request.GET.get('page'):
            resto.append(('page', request.GET['page']))
        if resto:
            destino += f'?{urlencode(resto)}'
        return redirect(destino, permanent=True)

    return _listado(request, categoria=categoria, grupo=None if categoria else grupo, comuna=comuna, query=query)


def listado_rubro(request, rubro):
    categoria, grupo = _resolver_rubro(rubro)
    return _listado(request, categoria=categoria, grupo=grupo)


def listado_rubro_comuna(request, rubro, comuna):
    categoria, grupo = _resolver_rubro(rubro)
    comuna_obj = get_object_or_404(Commune, slug=comuna, is_active=True)
    return _listado(request, categoria=categoria, grupo=grupo, comuna=comuna_obj)


def listado_comuna(request, comuna):
    return _listado(request, comuna=get_object_or_404(Commune, slug=comuna, is_active=True))


def _textos(categoria, grupo, comuna, query, total):
    """h1, <title>, description e introducción. Una intención por página."""
    nombre_grupo = dict(Category.GROUP_CHOICES).get(grupo, '')
    plural = 'perfil' if total == 1 else 'perfiles'
    if query:
        h1 = f'Resultados para «{query}»'
        return h1, f'{h1} | ServiPlace', f'Perfiles de ServiPlace que coinciden con «{query}».', ''
    if categoria and comuna:
        h1 = f'{categoria.nombre_busqueda} en {comuna.name}'
        verbo = 'atiende' if total == 1 else 'atienden'
        if categoria.group == Category.TIENDAS:  # una tienda no tiene "formación"
            intro = (f'{total} {plural} de {categoria.name.lower()} en {comuna.name}. '
                     f'Revisa qué ofrece cada una, si despacha o tiene local, y escríbele directo por WhatsApp.')
            meta = (f'{total} {plural} de {categoria.nombre_busqueda.lower()} en {comuna.name}. '
                    f'Mira qué ofrece cada una y escríbeles directo por WhatsApp, sin comisión.')
        else:
            intro = (f'{total} {plural} de {categoria.name.lower()} que {verbo} en {comuna.name}. '
                     f'Revisa qué hace cada uno, cómo atiende y su formación, y escríbele directo por WhatsApp.')
            meta = (f'{total} {plural} de {categoria.nombre_busqueda.lower()} en {comuna.name}. '
                    f'Mira su formación y zona de atención y escríbeles directo por WhatsApp, sin comisión.')
        return h1, f'{h1} | ServiPlace', meta[:158], intro
    if categoria:
        h1 = f'{categoria.nombre_busqueda}: perfiles por comuna'
        meta = (f'Encuentra {categoria.nombre_busqueda.lower()} en tu comuna. {categoria.description} '
                f'Contacto directo por WhatsApp, sin comisión.')
        intro = f'{categoria.description} Elige tu comuna para ver quién atiende cerca de ti.'
        return h1, f'{categoria.nombre_busqueda} por comuna | ServiPlace', meta[:158], intro
    if grupo and comuna:
        h1 = f'{nombre_grupo} en {comuna.name}'
        meta = f'{nombre_grupo} en {comuna.name}: {total} {plural} con contacto directo por WhatsApp, sin comisión.'
        return h1, f'{h1} | ServiPlace', meta[:158], ''
    if grupo:
        h1 = nombre_grupo
        descripcion = next((d for clave, _, d in Category.GRUPOS if clave == grupo), '')
        meta = f'{nombre_grupo} en tu comuna. {descripcion} Contacto directo por WhatsApp, sin comisión.'
        return h1, f'{nombre_grupo} en tu comuna | ServiPlace', meta[:158], descripcion
    if comuna:
        h1 = f'Maestros y profesionales en {comuna.name}'
        meta = (f'{total} {plural} en {comuna.name}: gásfiter, electricista, kinesiólogo, profe particular y más. '
                f'Contacto directo por WhatsApp.')
        return h1, f'{h1} | ServiPlace', meta[:158], ''
    h1 = 'Maestros y profesionales en Chile'
    meta = ('Directorio de maestros y profesionales independientes por comuna: gásfiter, electricista, '
            'kinesiólogo, psicólogo y más. Contacto directo por WhatsApp.')
    return h1, 'Directorio de maestros y profesionales | ServiPlace', meta[:158], ''


def _resumen_local(filtrados, comuna):
    """Cuántos de un listado por comuna tienen ahí su base, cómo atienden y qué
    sellos tienen. Una sola consulta, sin importar cuántos perfiles haya (G-04).
    Los sellos cuentan como Provider.registro_salud_comprobado y
    licencia_sec_comprobada: fecha Y número; el rubro lo mira _intro_local."""
    return filtrados.aggregate(
        base=Count('pk', filter=Q(commune=comuna)),
        domicilio=Count('pk', filter=Q(attends_home=True)),
        local=Count('pk', filter=Q(attends_office=True)),
        online=Count('pk', filter=Q(attends_online=True)),
        whatsapp=Count('pk', filter=Q(whatsapp_confirmado_en__isnull=False)),
        salud=Count('pk', filter=Q(registro_salud_comprobado_en__isnull=False) & ~Q(health_registry='')),
        sec=Count('pk', filter=Q(licencia_sec_comprobada_en__isnull=False) & ~Q(licencia_sec='')),
    )


def _juntar(partes):
    """['a', 'b', 'c'] -> 'a, b y c'."""
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


def _cuantos(n, total, singular, plural):
    """'2 van a domicilio', 'todos van a domicilio' o, con un solo perfil, 'va a domicilio'."""
    if total == 1:
        return singular
    if n == total:
        return f'todos {plural}'
    return f'{n} {singular if n == 1 else plural}'


def _base(base, total):
    if total == 1:
        return 'tiene ahí su base' if base else 'llega desde otra comuna'
    if base == total:
        return 'todos tienen ahí su base'
    if base == 0:
        return 'todos llegan desde otras comunas'
    resto = total - base
    return (f'{base} {"tiene" if base == 1 else "tienen"} ahí su base y '
            f'{resto} {"llega desde otra comuna" if resto == 1 else "llegan desde otras comunas"}')


def _intro_local(categoria, grupo, comuna, total, resumen, servicios):
    """El texto de arriba de un listado por comuna, con lo que hay EN ESA PÁGINA
    (tanda SEO del 01-01-2027). Antes todos los "<servicio> en <comuna>" decían
    la misma frase con otro nombre: para Google, páginas casi iguales. Ahora cada
    uno cuenta su oferta real y ningún número está escrito a mano. '' = se queda
    el texto de _textos (tiendas y grupos)."""
    if categoria and categoria.group != Category.TIENDAS:
        hechos = [_cuantos(resumen[clave], total, singular, plural) for clave, singular, plural in (
            ('domicilio', 'va a domicilio', 'van a domicilio'),
            ('local', 'atiende en consulta o local', 'atienden en consulta o local'),
            ('online', 'atiende online', 'atienden online'),
            ('whatsapp', 'tiene el WhatsApp confirmado', 'tienen el WhatsApp confirmado'),
        ) if resumen[clave]]
        # El sello se muestra solo si el rubro lo pide (Provider.registro_salud_comprobado).
        if categoria.pide_registro_salud and resumen['salud']:
            hechos.append(_cuantos(resumen['salud'], total, 'tiene el registro de salud comprobado',
                                   'tienen el registro de salud comprobado'))
        if categoria.pide_licencia_sec and resumen['sec']:
            hechos.append(_cuantos(resumen['sec'], total, 'tiene la licencia SEC comprobada',
                                   'tienen la licencia SEC comprobada'))
        plural = 'perfil' if total == 1 else 'perfiles'
        verbo = 'atiende' if total == 1 else 'atienden'
        partes = [f'{total} {plural} de {categoria.name.lower()} que {verbo} en {comuna.name}: {_base(resumen["base"], total)}.']
        if hechos:
            frase = _juntar(hechos)
            partes.append(f'{frase[0].upper()}{frase[1:]}.')
        partes.append('Revisa qué hace y su formación, y escríbele directo por WhatsApp.' if total == 1 else
                      'Revisa qué hace cada uno y su formación, y escríbele directo por WhatsApp.')
        return ' '.join(partes)
    if not categoria and not grupo:
        k = len(servicios)
        partes = [f'{total} {"perfil atiende" if total == 1 else "perfiles atienden"} en {comuna.name}, '
                  f'en {k} servicio{"" if k == 1 else "s"}: {_base(resumen["base"], total)}.']
        if k >= 2:
            # Con pocos servicios no hay "los que más tienen": se nombran todos.
            partes.append(('Por servicio: ' if k <= 3 else 'Los que más tienen: ') + _juntar(
                [f'{f["category__seo_nombre"] or f["category__name"]} ({f["n"]})' for f in servicios[:3]]) + '.')
        if resumen['whatsapp']:
            frase = _cuantos(resumen['whatsapp'], total, 'tiene el WhatsApp confirmado', 'tienen el WhatsApp confirmado')
            partes.append(f'{frase[0].upper()}{frase[1:]}.')
        partes.append('Elige un servicio para ver quién atiende cerca de ti.')
        return ' '.join(partes)
    return ''


def _enlaces_cercanas(categoria, grupo, comuna, datos):
    """El mismo listado en las comunas cercanas (directory/cercanas.py), solo los
    indexables: es la regla de todo enlace nuevo desde el 01-12-2026 (hub, guías,
    /llms.txt). El texto del enlace es la búsqueda exacta: "Gásfiter en Maipú"."""
    tramo = categoria.slug if categoria else (Category.GROUP_SLUGS.get(grupo) if grupo else None)
    enlaces = []
    for slug in cercanas.de(comuna.slug):
        url = (reverse('directory:listado_rubro_comuna', kwargs={'rubro': tramo, 'comuna': slug}) if tramo
               else reverse('directory:listado_comuna', kwargs={'comuna': slug}))
        fila = datos.get(url)
        if fila is not None and fila.indexable:
            enlaces.append({'url': url, 'n': fila.n,
                            'nombre': fila.nombre if tramo else f'Maestros y profesionales en {fila.nombre}'})
    return enlaces


def _titulo_cercanas(categoria, grupo, comuna):
    if categoria:
        return f'{categoria.nombre_busqueda} en comunas cercanas'
    if grupo:
        return f'{dict(Category.GROUP_CHOICES).get(grupo, "")} en comunas cercanas'
    return f'Comunas cercanas a {comuna.name}'


def _listado(request, *, categoria=None, grupo=None, comuna=None, query=''):
    providers = Provider.objects.publicos().select_related('category', 'commune').prefetch_related(
        # La foto de portada de cada tarjeta, en una sola consulta (G-04)
        Prefetch('images', queryset=ProviderImage.objects.filter(is_cover=True), to_attr='portadas'),
        'otras_categorias', 'comunas_atendidas')
    rubros = []
    if query:
        filtro = (
            Q(business_name__icontains=query)
            | Q(contact_name__icontains=query)
            | Q(short_description__icontains=query)
            | Q(description__icontains=query)
            | Q(sector__icontains=query)
            | Q(category__name__icontains=query)
            | Q(pk__in=Provider.otras_categorias.through.objects
                .filter(category__name__icontains=query).values('provider_id'))
            | Q(profession_title__icontains=query)
            | Q(institution__icontains=query)
            | Q(otros_estudios__icontains=query)
        )
        # "fotógrafo" encuentra Fotografía y video: rubro principal u otro rubro.
        rubros = rubros_de_la_busqueda(query)
        if rubros:
            filtro |= Q(category__in=rubros) | Q(
                pk__in=Provider.otras_categorias.through.objects.filter(category__in=rubros).values('provider_id'))
        providers = providers.filter(filtro)
    # Principal u otro rubro: el maestro que también es gásfiter sale en Gasfitería.
    if categoria:
        providers = providers.del_rubro(categoria)
    elif grupo:
        providers = providers.del_grupo(grupo)
    if comuna:
        # Base, cobertura o toda la región (feedback de Pedro, 15-11-2026).
        providers = providers.que_atienden(comuna)
    modalidades = modalidades_pedidas(request)
    if modalidades:
        cualquiera = Q()
        for m in modalidades:
            cualquiera |= Q(**{MODALIDADES[m][0]: True})
        providers = providers.filter(cualquiera)

    filtrados = providers
    # `pk` al final: sin un desempate único, al paginar uno se repite en la
    # página 2 y otro no aparece nunca (orden no determinista en Postgres).
    providers = providers.por_confianza(comuna)

    # D1 — El listado se pagina (361 en una página eran 162.604 px en un teléfono).
    paginador = Paginator(providers, PROVEEDORES_POR_PAGINA)
    try:
        pagina = paginador.page(request.GET.get('page'))
    except PageNotAnInteger:
        pagina = paginador.page(1)
    except EmptyPage:
        # La página 999 devuelve la última, no un 404: puede venir de un enlace viejo.
        pagina = paginador.page(paginador.num_pages)

    # Embudo: buscar = filtro aplicado en la primera página. Se registra aunque
    # no haya resultados: esas búsquedas son la lista de captación.
    if (query or categoria or comuna or grupo or modalidades) and not request.GET.get('page'):
        registrar(
            # La modalidad va en el origen: LeadEvent no tiene campo para ella y no
            # vale una migración (27-12-2026).
            request, LeadEvent.SEARCH, origen='provider_list' + (f':{",".join(modalidades)}' if modalidades else ''),
            category_slug=categoria.slug if categoria else '', commune_slug=comuna.slug if comuna else '',
            group=grupo or (categoria.group if categoria else ''), query=sanear_busqueda(query),
            results_count=paginador.count,
        )

    total = paginador.count
    ga4_busqueda = None
    if (query or categoria or comuna or grupo) and not request.GET.get('page'):
        ga4_busqueda = {
            'search_term': _termino_ga4(query, categoria, rubros),
            'categoria': categoria.slug if categoria else (grupo or ''),
            'comuna': comuna.slug if comuna else '',
            'resultados': total,
        }
    h1, titulo, meta, intro = _textos(categoria, grupo, comuna, query, total)
    path = url_listado(categoria, grupo, comuna)
    es_pagina_limpia = bool(categoria or grupo or comuna) and not query and not modalidades
    # Una categoría vacía es 404, no 200 (auditoría de Jorge): si responde 200,
    # Google la indexa y compite contra las que sí tienen perfiles.
    vacia = es_pagina_limpia and total == 0
    # Lo que hay de verdad en un listado por comuna, en UNA consulta (G-04): el
    # texto de arriba (_intro_local) y el criterio de solo cobertura salen de acá.
    resumen = (_resumen_local(filtrados, comuna)
               if es_pagina_limpia and comuna is not None and total > 0 else None)
    # Si en la comuna solo hay perfiles que la atienden desde otra (cobertura o
    # toda la región), la página existe para quien busca, pero fuera del índice:
    # serían decenas de páginas casi iguales con los mismos perfiles.
    solo_cobertura = resumen is not None and resumen['base'] == 0
    # 15-11-2026: con menos de MIN_PERFILES_INDEXAR perfiles el listado sigue
    # abierto (200) pero fuera del índice: con un solo perfil es la misma ficha
    # bajo otro título. El sitemap aplica el mismo umbral (core/sitemaps.py).
    poco_contenido = (es_pagina_limpia and 0 < total < settings.MIN_PERFILES_INDEXAR
                      and not indexables.es_excepcion(path))
    # SP-20 (16-11-2026): si muestra exactamente los mismos perfiles que un
    # listado emparentado más específico (o que el elegido en
    # LISTADOS_INDEXAR_SIEMPRE), sigue abierto pero fuera del índice. La decisión
    # vive en directory/indexables.py, la misma que arma el sitemap y el hub.
    datos_indexables = indexables.mapa() if es_pagina_limpia or not (query or categoria or comuna) else None
    fila = datos_indexables.get(path) if (datos_indexables is not None and es_pagina_limpia) else None
    repetido = fila is not None and fila.motivo == indexables.CONJUNTO_REPETIDO
    fuera_del_indice = bool(query or modalidades) or vacia or solo_cobertura or poco_contenido or repetido

    numero = pagina.number
    canonical = path + (f'?page={numero}' if numero > 1 else '')
    if numero > 1:
        titulo = titulo.replace(' | ServiPlace', f', página {numero} | ServiPlace')

    pasos = [('Inicio', '/'), ('Servicios', reverse('directory:provider_list'))]
    if categoria:
        pasos.append((categoria.nombre_busqueda, url_listado(categoria)))
    elif grupo:
        pasos.append((dict(Category.GROUP_CHOICES)[grupo], url_listado(grupo=grupo)))
    if comuna:
        pasos.append((comuna.name, path))

    publicos = Provider.objects.publicos()
    relacionados_comunas, relacionados_categorias = [], []
    # Tanda SEO del 01-01-2027: el mismo servicio en las comunas cercanas, solo
    # listados indexables (directory/cercanas.py). Sale del mapa ya calculado: sin
    # consultas nuevas.
    cercanas_enlaces = (_enlaces_cercanas(categoria, grupo, comuna, datos_indexables)
                        if comuna is not None and es_pagina_limpia and datos_indexables is not None else [])
    urls_cercanas = {e['url'] for e in cercanas_enlaces}
    if categoria:
        filas = publicos.del_rubro(categoria).exclude(commune=comuna).values(
            'commune__slug', 'commune__name').annotate(n=Count('id')).order_by('-n', 'commune__name')
        for fila in filas:
            fila['url'] = reverse('directory:listado_rubro_comuna',
                                  kwargs={'rubro': categoria.slug, 'comuna': fila['commune__slug']})
            # Lo que ya está en "comunas cercanas" no se repite en "otras comunas".
            if fila['url'] not in urls_cercanas:
                relacionados_comunas.append(fila)
        relacionados_comunas = relacionados_comunas[:12]
    servicios_de_la_comuna = []
    if comuna:
        conteo = perfiles_por_rubro(publicos.que_atienden(comuna))
        # Solo rubros activos: el listado de un rubro apagado es 404.
        servicios_de_la_comuna = sorted(
            ({'category__slug': c.slug, 'category__name': c.name, 'category__seo_nombre': c.seo_nombre,
              'n': conteo[c.slug]} for c in Category.objects.filter(slug__in=conteo, is_active=True)),
            key=lambda f: (-f['n'], f['category__name']),
        )
        # 01-01-2027: todos los servicios con oferta en la comuna, no los 12 primeros
        # (Pudahuel y Maipú ya pasaban de 12). El tope es solo una baranda.
        relacionados_categorias = [f for f in servicios_de_la_comuna
                                   if not categoria or f['category__slug'] != categoria.slug][:40]
        for fila in relacionados_categorias:
            fila['url'] = reverse('directory:listado_rubro_comuna',
                                  kwargs={'rubro': fila['category__slug'], 'comuna': comuna.slug})
    if resumen is not None and not modalidades:
        intro = _intro_local(categoria, grupo, comuna, total, resumen, servicios_de_la_comuna) or intro
    if comuna is not None and es_pagina_limpia and not (categoria or grupo) and servicios_de_la_comuna:
        # La description de la comuna nombraba siempre "gásfiter, electricista,
        # kinesiólogo, profe particular", hubiera o no. Ahora, sus servicios reales.
        nombres = [(f['category__seo_nombre'] or f['category__name']).lower() for f in servicios_de_la_comuna[:3]]
        lista = f'{", ".join(nombres)} y más' if len(servicios_de_la_comuna) > 3 else _juntar(nombres)
        meta = (f'{total} {"perfil" if total == 1 else "perfiles"} en {comuna.name}: {lista}. '
                f'Contacto directo por WhatsApp, sin comisión.')[:158]

    active_communes_qs = Commune.objects.filter(is_active=True).order_by('name')
    context = {
        # `providers` es la PÁGINA, no el queryset entero (si no, la paginación
        # sería decorativa). `pagina` va aparte para los controles.
        'providers': pagina.object_list,
        'pagina': pagina,
        'total_resultados': total,
        'grupos': categorias_por_grupo(),
        # Grupos con perfiles en ESTA comuna (o en todo el país): el chip de un
        # grupo vacío enlazaba a un listado que responde 404 a propósito, y
        # eso eran enlaces internos rotos en cada listado (rastreo 18-10-2026).
        'grupos_con_perfiles': grupos_de(
            Provider.objects.publicos().que_atienden(comuna) if comuna else Provider.objects.publicos()
        ),
        'selected_group': grupo or '',
        'selected_category': categoria,
        'selected_commune': comuna,
        'query': query,
        'modalidades': [(clave, nombre, clave in modalidades) for clave, (_, nombre) in MODALIDADES.items()],
        'hay_modalidad': bool(modalidades),
        'rubros_relacionados': rubros_relacionados(query, rubros) if rubros else [],
        'regions_with_communes': Region.objects.filter(is_active=True).prefetch_related(
            Prefetch('communes', queryset=active_communes_qs, to_attr='active_communes')
        ).order_by('name'),
        'h1': h1,
        'intro': intro,
        'pasos': pasos,
        'url_comuna_todo': url_listado(comuna=comuna) if comuna else reverse('directory:provider_list'),
        'relacionados_comunas': relacionados_comunas,
        'relacionados_categorias': relacionados_categorias,
        'cercanas_enlaces': cercanas_enlaces,
        'titulo_cercanas': _titulo_cercanas(categoria, grupo, comuna) if cercanas_enlaces else '',
        # SP-09 (15-11-2026): /servicios/ y los grupos enlazaban solo a otros
        # grupos; a los rubros y comunas se llegaba por el filtro (formulario),
        # que Google no envía. Solo se enlaza lo indexable (lo mismo que el sitemap).
        'enlaces_hub': (indexables.enlaces_del_hub(grupo if grupo else None, datos=datos_indexables)
                        if not (query or categoria or comuna) else None),
        # Guías de confianza del rubro (verificar registro de salud, licencia SEC)
        'guias_rubro': guias.para_rubro(categoria.slug) if categoria else [],
        'page_title': titulo,
        'meta_description': meta,
        'ga4_busqueda': ga4_busqueda,
        'canonical': settings.SITE_URL + (reverse('directory:provider_list') if query else canonical),
        # Búsqueda libre, páginas vacías, comunas con solo perfiles de cobertura y
        # listados con muy pocos perfiles: fuera del índice, pero se siguen sus
        # enlaces (llegan a las fichas).
        'robots': 'noindex, follow' if fuera_del_indice else '',
        'jsonld': seo.como_script(
            seo.miga(pasos),
            None if fuera_del_indice else seo.listado(h1, path, pagina.object_list, total),
        ),
    }
    return render(request, 'directory/provider_list.html', context, status=404 if vacia else 200)


def provider_detail(request, slug):
    provider = get_object_or_404(
        Provider.objects.publicos().select_related('category', 'commune__region').prefetch_related(
            'images', 'otras_categorias', 'comunas_atendidas'),
        slug=slug,
    )
    # Un bot (Google, la vista previa de WhatsApp) no es una visita: no suma
    # al contador que ve el profesional en su panel ni al embudo. El equipo y
    # el dueño revisando su ficha tampoco (16-12-2026).
    if not es_bot(request) and not es_de_la_casa(request, provider):
        Provider.objects.filter(pk=provider.pk).update(views_count=F('views_count') + 1)
        registrar(request, LeadEvent.DETAIL_VIEW, origen='provider_detail', provider=provider,
                  category_slug=provider.category.slug, commune_slug=provider.commune.slug,
                  group=provider.category.group)
        provider.views_count += 1

    # Al compartir la ficha por WhatsApp, la vista previa muestra su logo o
    # foto. En R2 la URL ya es absoluta; en disco local hay que completarla.
    og_image = provider.foto.url if provider.foto else ''
    if og_image.startswith('/'):
        og_image = request.build_absolute_uri(og_image)

    pasos = [
        ('Inicio', '/'),
        ('Servicios', reverse('directory:provider_list')),
        (provider.category.nombre_busqueda, url_listado(provider.category)),
        (provider.commune.name, url_listado(provider.category, comuna=provider.commune)),
        (provider.business_name, provider.get_absolute_url()),
    ]
    titulo = f'{provider.business_name}: {provider.category.nombre_busqueda} en {provider.commune.name}'
    # Sin reseñas publicadas (el contador vive en la ficha) no se consulta nada.
    resenas = list(provider.resenas.filter(estado=Resena.PUBLICADA)[:20]) if provider.resenas_count else []
    context = {
        'provider': provider,
        'resenas': resenas,
        'pasos': pasos,
        'jsonld': seo.como_script(seo.miga(pasos), seo.perfil(provider, request, resenas)),
        'cover_image': provider.images.filter(is_cover=True).first(),
        'guias_rubro': guias.para_rubro(provider.category.slug),
        # Los otros rubros enlazan a su listado en la comuna: él está ahí, así
        # que nunca es un listado vacío (404).
        'otros_rubros': [
            {'categoria': c, 'url': reverse('directory:listado_rubro_comuna',
                                            kwargs={'rubro': c.slug, 'comuna': provider.commune.slug})}
            for c in provider.rubros[1:]
        ],
        'page_title': f'{titulo} | ServiPlace',
        'meta_description': (provider.short_description + f' Atiende en {provider.commune.name}. Contacto directo por WhatsApp.')[:158],
        'og_title': f'{provider.business_name} en SERVIPLACE',
        'og_image': og_image,
        'og_description': provider.short_description,
        # Llegó tocando el enlace de una historia de Instagram (02-11-2026):
        # entre los seguidores de un independiente hay otros independientes, y
        # a ellos se les invita a publicar. Así la historia trae oferta, no solo visitas.
        'desde_historia': request.GET.get('utm_medium') == 'historia',
    }
    # 09-12-2026: recién publicada, la ficha le abre al dueño el cuadro de la
    # historia de Instagram. Una sola vez: si vuelve, ve el botón y nada más.
    es_duenio = request.user.is_authenticated and provider.owner_id == request.user.id
    context['es_duenio'] = es_duenio
    context['recien_publicada'] = es_duenio and request.session.get('recien_publicada') == provider.slug
    if context['recien_publicada']:
        del request.session['recien_publicada']
    return render(request, 'directory/provider_detail.html', context)


def historia(request, slug):
    """La historia de Instagram de la ficha (directory/historia.py), en JPEG.
    Se guarda en la caché por versión: la piden el cuadro de compartir y la
    vista previa, y dibujarla con fotos de R2 no es gratis en el plan free."""
    provider = get_object_or_404(
        Provider.objects.publicos().select_related('category', 'commune').prefetch_related(
            'images', 'otras_categorias'),
        slug=slug,
    )
    version = provider.version_historia
    # ?mencion=1: la versión que publica la API, con el @ del profesional escrito
    # abajo. Nunca se dibuja un texto que venga en la URL: solo el de la ficha.
    mencion = provider.usuario_instagram if request.GET.get('mencion') == '1' else ''
    clave = f'historia:{provider.pk}:{version}:{mencion}'
    imagen = cache.get(clave)
    if imagen is None:
        imagen = dibujar_historia(provider, mencion=mencion)
        cache.set(clave, imagen, 60 * 60 * 24)
    respuesta = HttpResponse(imagen, content_type='image/jpeg')
    # Con la ?v= de la versión actual la imagen no cambia: el navegador la guarda un día.
    respuesta['Cache-Control'] = f'public, max-age={86400 if request.GET.get("v") == version else 300}'
    respuesta['Content-Disposition'] = f'inline; filename="serviplace-{provider.slug}.jpg"'
    respuesta['X-Robots-Tag'] = 'noindex'
    return respuesta


def _imagen_de_contenido(jpeg, nombre, version):
    respuesta = HttpResponse(jpeg, content_type='image/jpeg')
    respuesta['Cache-Control'] = f'public, max-age={86400 if version == str(contenido.DISENO) else 300}'
    respuesta['Content-Disposition'] = f'inline; filename="serviplace-{nombre}.jpg"'
    respuesta['X-Robots-Tag'] = 'noindex'
    return respuesta


def historia_tip(request, slug):
    """Una historia informativa (directory/contenido.py), en JPEG. Instagram la
    baja de aquí al publicarla."""
    tip = contenido.tip(slug)
    if tip is None:
        raise Http404
    clave = f'tip:{slug}:{contenido.DISENO}'
    imagen = cache.get(clave)
    if imagen is None:
        imagen = contenido.dibujar_tip(tip)
        cache.set(clave, imagen, 60 * 60 * 24)
    return _imagen_de_contenido(imagen, f'tip-{slug}', request.GET.get('v'))


def carrusel_lamina(request, slug, n):
    """La lámina n (desde 1) de un carrusel del feed, en JPEG 1080x1350."""
    c = contenido.carrusel(slug)
    if c is None or not 1 <= n <= contenido.total_laminas(c):
        raise Http404
    clave = f'carrusel:{slug}:{n}:{contenido.DISENO}'
    imagen = cache.get(clave)
    if imagen is None:
        imagen = contenido.dibujar_lamina(c, n)
        cache.set(clave, imagen, 60 * 60 * 24)
    return _imagen_de_contenido(imagen, f'{slug}-{n}', request.GET.get('v'))


@csrf_exempt
def historia_del_dia_reloj(request, clave):
    """La llama cron-job.org (11-12-2026): publica en un hilo aparte la historia
    del turno que toca (instagram.TURNOS), si hay uno. Llamarla de nuevo no
    publica otra: cada turno sale una vez, así el reloj puede reintentar sin miedo."""
    if not hmac.compare_digest(clave, instagram.clave_del_reloj()):
        raise Http404
    if not instagram.configurado():
        estado, codigo = 'Instagram no está conectado', 200
    elif not instagram.dentro_del_horario():
        estado, codigo = 'fuera de horario', 200
    elif instagram.turno_pendiente() is None:
        hoy = HistoriaDiaria.objects.filter(fecha=timezone.localdate())
        if any(d.publicandose() for d in hoy):
            estado = 'publicándose'
        else:
            estado = f'nada pendiente ({sum(d.publicada for d in hoy)} de {len(instagram.TURNOS)} salieron hoy)'
        codigo = 200
    elif settings.IG_PUBLICAR_EN_HILO:
        instagram.publicar_del_dia_en_segundo_plano()
        estado, codigo = 'publicando', 202
    else:
        dia, ahora = instagram.publicar_historia_del_dia()
        estado, codigo = ('publicada' if ahora else (dia.error if dia else 'nada')), 200
    respuesta = JsonResponse({'estado': estado}, status=codigo)
    respuesta['X-Robots-Tag'] = 'noindex'
    return respuesta


def whatsapp_redirect(request, slug):
    provider = get_object_or_404(Provider.objects.publicos().select_related('commune', 'category'), slug=slug)
    if provider.por_correo:
        # Eligió que le escriban por correo: su número no se entrega ni por esta ruta.
        return redirect(provider.get_absolute_url())
    # El dueño probando su propio botón no es un cliente (16-12-2026).
    if not es_bot(request) and not es_de_la_casa(request, provider):
        Provider.objects.filter(pk=provider.pk).update(whatsapp_clicks_count=F('whatsapp_clicks_count') + 1)
        registrar(request, LeadEvent.WHATSAPP_CLICK, origen=request.GET.get('desde', 'provider_detail')[:40],
                  provider=provider, category_slug=provider.category.slug,
                  commune_slug=provider.commune.slug, group=provider.category.group)

    message = 'Hola, vi tu perfil en SERVIPLACE y quiero hacerte una consulta.'
    return redirect(f'https://wa.me/{provider.clean_whatsapp_number}?text={quote(message)}')

