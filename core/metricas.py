"""Panel interno de métricas del embudo (`/cuenta/metricas/`, solo staff).

Responde una sola pregunta, cada semana: ¿en qué parte del directorio se
pierde la oportunidad? Faltan perfiles (búsquedas sin resultados), las fichas
no convencen (vistas sin clic), o el profesional se cae antes de publicar.

Todo con consultas agregadas (G-04): el panel no puede hacer una consulta por
comuna ni por día.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from accounts.models import TrabajoReportado, UserProfile
from directory.models import Category, Commune, Provider
from leads.models import LeadEvent
from leads.numeros import SERIE_MINIMO, en_serie as visitantes_en_serie, personas, por_ficha, sumar

PERIODOS = (7, 30, 90)


def _tasa(parte, total):
    return round(100 * parte / total, 1) if total else None


def diagnostico(visitantes, busquedas, sin_resultados, vistas, clics, registros_iniciados, cuentas,
                buscaron=None):
    """La lectura del embudo en una frase, con las reglas del plan de 21 días.

    Es orientativa: con poco tráfico ninguna tasa significa nada, y eso es lo
    primero que dice.
    """
    if visitantes < 30:
        return ('E', 'Muy poco tráfico para sacar conclusiones (menos de 30 visitantes en el período). '
                     'Prioridad: difusión directa y captación manual de perfiles, no cambios de diseño.')
    if busquedas >= 10 and sin_resultados / busquedas >= 0.3:
        return ('A', 'Muchas búsquedas terminan sin resultados. Prioridad: captar perfiles en las '
                     'especialidades y comunas de la tabla "Búsquedas sin resultados".')
    # Fichas abiertas va en personas: se compara con PERSONAS que buscaron, no
    # con veces (quien afina la búsqueda tres veces no son tres personas).
    if busquedas >= 10 and vistas / (buscaron or busquedas) < 0.3:
        return ('B', 'Hay resultados, pero pocos abren una ficha. Revisar las tarjetas del listado y el orden.')
    if vistas >= 20 and clics / vistas < 0.05:  # clics desde la ficha: los de la tarjeta no la abren
        return ('C', 'Abren fichas, pero casi nadie escribe por WhatsApp. Revisar la información de las fichas y la confianza.')
    if registros_iniciados >= 10 and cuentas / registros_iniciados < 0.3:
        return ('D', 'Muchos abren el registro y pocos crean la cuenta. Revisar el formulario y la explicación de beneficios.')
    return ('—', 'Sin una alerta clara en este período. Seguir midiendo y comparar con el período anterior.')


def _fila(nombre, valor, que, *, antes=None, base=None, extra=''):
    """Un número del panel con su explicación (M3) y, si hay, el del período anterior.

    `base` es el número que se compara cuando `valor` se muestra como texto
    (por ejemplo "40 (10%)").
    """
    fila = {'nombre': nombre, 'valor': valor, 'que': que, 'extra': extra}
    if antes is not None:
        fila['antes'] = antes
        fila['cambio'] = (valor if base is None else base) - antes
    return fila


def _con_tasa(valor, tasa):
    return f'{valor} ({tasa}%)' if tasa is not None else valor


@login_required
def metricas(request):
    if not request.user.is_staff:
        raise Http404  # no se anuncia que existe
    try:
        dias = int(request.GET.get('dias', 30))
    except ValueError:
        dias = 30
    if dias not in PERIODOS:
        dias = 30
    ahora = timezone.now()
    desde = ahora - timedelta(days=dias)
    antes_desde = desde - timedelta(days=dias)
    eventos = LeadEvent.objects.filter(created_at__gte=desde)
    # 16-12-2026 — `{consulta}` no es una persona: es el molde del buscador que
    # declaramos a Google y algún rastreador lo pide tal cual. Las filas viejas
    # se descartan aquí; las nuevas ya no se guardan (leads/registro.py).
    busqueda = Q(event_type=LeadEvent.SEARCH) & ~Q(query__contains='{') & ~Q(query__contains='}')

    # El período y el anterior en UNA consulta: los mismos cálculos para los dos.
    def _totales(periodo, sufijo):
        return {
            f'visitantes{sufijo}': Count('visitor', distinct=True, filter=periodo & ~Q(visitor='')),
            f'visitas_portada{sufijo}': personas(periodo & Q(event_type=LeadEvent.PAGE_VIEW, source_page='home')),
            f'visitas_landing{sufijo}': personas(
                periodo & Q(event_type=LeadEvent.PAGE_VIEW, source_page='profesionales')),
            f'busquedas{sufijo}': Count('id', filter=periodo & busqueda),
            f'buscaron{sufijo}': personas(periodo & busqueda),
            f'sin_resultados{sufijo}': Count('id', filter=periodo & busqueda & Q(results_count=0)),
            f'registros_iniciados{sufijo}': personas(periodo & Q(event_type=LeadEvent.SIGNUP_STARTED)),
            f'cuentas{sufijo}': Count('id', filter=periodo & Q(event_type=LeadEvent.SIGNUP_DONE)),
            f'publicados{sufijo}': Count('id', filter=periodo & Q(event_type=LeadEvent.PROFILE_PUBLISHED)),
        }
    t = LeadEvent.objects.filter(created_at__gte=antes_desde).aggregate(
        **_totales(Q(created_at__gte=desde), ''), **_totales(Q(created_at__lt=desde), '_antes'))

    # Fichas y WhatsApp: personas por día de CADA ficha, con la misma función
    # que el panel del profesional y el correo semanal (leads/numeros.py).
    fichas = list(por_ficha(desde, ahora, antes_desde=antes_desde,
                            campos=('provider__business_name', 'provider__slug',
                                    'provider__commune__name')).values())
    f = sumar(fichas, 'visitas', 'clics', 'clics_ficha', 'clics_tarjeta', 'visitas_antes', 'clics_antes')
    vistas, clics = f['visitas'], f['clics']
    f.update(sumar(fichas, 'clics_otros'))
    clics_otros = f['clics_otros']
    perfiles_top = sorted((x for x in fichas if x['visitas'] or x['clics']),
                          key=lambda x: (x['clics'], x['visitas']), reverse=True)[:10]

    # 16-12-2026 — Una persona no le escribe a 6 fichas distintas el mismo día;
    # un robot que recorre todos los botones del listado, sí. Sus clics ya
    # salieron de los números de arriba (leads/numeros.py); aquí se dice
    # cuántos fueron, contados igual que los clics: persona por ficha, dentro
    # del período. Una consulta.
    serie = visitantes_en_serie(desde, ahora).values('visitor')
    clic_serie = Q(event_type=LeadEvent.WHATSAPP_CLICK, visitor__in=serie)
    en_serie = eventos.aggregate(personas=Count('visitor', distinct=True, filter=clic_serie),
                                 clics=personas(clic_serie, por_ficha=True))

    busquedas, sin_resultados = t['busquedas'], t['sin_resultados']
    registros_iniciados, cuentas, publicados = t['registros_iniciados'], t['cuentas'], t['publicados']
    visitantes = t['visitantes']
    tasa_clic = _tasa(f['clics_ficha'], vistas)
    tasa_registro = _tasa(cuentas, registros_iniciados)
    tasa_publicacion = _tasa(publicados, cuentas)

    nombres_cat = dict(Category.objects.values_list('slug', 'name'))
    nombres_com = dict(Commune.objects.values_list('slug', 'name'))

    def _etiquetar(filas):
        for fila in filas:
            fila['categoria'] = nombres_cat.get(fila.get('category_slug'), '') or ''
            fila['comuna'] = nombres_com.get(fila.get('commune_slug'), '') or ''
        return filas

    sin_resultado_top = _etiquetar(list(
        eventos.filter(busqueda, results_count=0)
        .values('category_slug', 'commune_slug', 'query').annotate(n=Count('id')).order_by('-n')[:12]
    ))
    buscado_top = _etiquetar(list(
        eventos.filter(busqueda).exclude(category_slug='')
        .values('category_slug').annotate(n=Count('id')).order_by('-n')[:8]
    ))

    serie_dias = list(
        eventos.annotate(dia=TruncDate('created_at')).values('dia').annotate(
            visitantes=Count('visitor', distinct=True, filter=~Q(visitor='')),
            busquedas=Count('id', filter=busqueda),
            fichas=personas(Q(event_type=LeadEvent.DETAIL_VIEW), por_ficha=True),
            whatsapp=personas(Q(event_type=LeadEvent.WHATSAPP_CLICK) & ~Q(visitor__in=serie), por_ficha=True),
            cuentas=Count('id', filter=Q(event_type=LeadEvent.SIGNUP_DONE)),
            publicados=Count('id', filter=Q(event_type=LeadEvent.PROFILE_PUBLISHED)),
        ).order_by('-dia')[:31]
    )

    activos = Provider.objects.filter(is_active=True)
    oferta = activos.aggregate(
        total=Count('id'),
        autoservicio=Count('id', filter=Q(owner__isnull=False)),
        importados=Count('id', filter=Q(owner__isnull=True)),
    )
    por_grupo = dict(activos.values_list('category__group').annotate(n=Count('id')))
    grupos = [{'nombre': nombre, 'n': por_grupo.get(clave, 0)} for clave, nombre, _ in Category.GRUPOS]
    # Incompleto = lo publicó su dueño pero le falta lo que más convence:
    # cómo atiende, una descripción que diga algo, o su formación si no es oficio.
    incompletos = activos.filter(owner__isnull=False).filter(
        Q(attends_home=False, attends_office=False, attends_online=False)
        | Q(description__regex=r'^.{0,59}$')
        | (~Q(category__group=Category.HOGAR) & Q(profession_title=''))
    ).count()
    mercado = list(
        activos.values('commune__name', 'category__name').annotate(n=Count('id')).order_by('-n')[:12]
    )
    usuarios_nuevos = get_user_model().objects.filter(date_joined__gte=desde).count()
    # 25-11-2026: de dónde dicen venir las cuentas nuevas (una sola consulta agregada).
    etiquetas = dict(UserProfile.COMO_SUPO_CHOICES)
    como_supo = [
        {'etiqueta': etiquetas.get(f['como_supo'], 'Sin respuesta'), 'n': f['n']}
        for f in (UserProfile.objects.filter(user__date_joined__gte=desde)
                  .values('como_supo').annotate(n=Count('id')).order_by('-n'))
    ]

    demanda = [
        _fila('Visitantes', visitantes, antes=t['visitantes_antes'],
              que='Personas distintas de cada día, sumadas. Quien vuelve otro día cuenta otra vez; '
                  'quien recarga, no. Sin bots ni el equipo.'),
        _fila('Visitas a la portada', t['visitas_portada'], antes=t['visitas_portada_antes'],
              que='Personas por día que abrieron la página de inicio.'),
        _fila('Búsquedas', busquedas, antes=t['busquedas_antes'],
              que='Veces que alguien filtró por rubro, comuna o texto. Si la misma persona busca dos veces, son dos.'),
        _fila('Sin resultados', _con_tasa(sin_resultados, _tasa(sin_resultados, busquedas)),
              que='Búsquedas que no mostraron ningún perfil: gente que buscó algo que no tenemos.'),
    ]
    conexion = [
        _fila('Fichas abiertas', vistas, antes=f['visitas_antes'],
              que='Personas por día que abrieron cada ficha. Cinco recargas de la misma persona cuentan una.'),
        _fila('Clics en WhatsApp', clics, antes=f['clics_antes'],
              que='Personas por día que tocaron el botón de WhatsApp de una ficha. Es intención de contacto, '
                  'no una conversación ni un trabajo hecho. Quien toca en dos lugares cuenta en los dos, '
                  'así que el desglose puede sumar más que el total. No incluye los de "WhatsApp en serie".',
              extra=f"{f['clics_ficha']} desde la ficha · {f['clics_tarjeta']} desde la tarjeta del listado"
                    + (f' · {clics_otros} con el link directo' if clics_otros else '')),
        _fila('WhatsApp en serie', en_serie['personas'],
              que=f'Personas que tocaron WhatsApp en {SERIE_MINIMO} fichas o más el mismo día '
                  f"({en_serie['clics']} clics). Un cliente no le escribe a tantos; un robot que recorre el "
                  'listado, sí. Esos clics NO se cuentan: ni arriba, ni en "Tu semana" del profesional, '
                  'ni en su correo.'),
        _fila('Escriben desde la ficha', f'{tasa_clic}%' if tasa_clic is not None else '—',
              que='De cada 100 personas que abren una ficha, cuántas tocan WhatsApp ahí mismo. '
                  'Los clics desde la tarjeta del listado no pasan por la ficha y no entran aquí.'),
    ]
    captacion = [
        _fila('Visitas a /profesionales/', t['visitas_landing'], antes=t['visitas_landing_antes'],
              que='Personas por día en la página que invita a publicar gratis.'),
        _fila('Abrieron el registro', registros_iniciados, antes=t['registros_iniciados_antes'],
              que='Personas por día que abrieron /cuenta/registro/. Abrirlo no es empezar a llenarlo.'),
        _fila('Cuentas creadas', _con_tasa(cuentas, tasa_registro), base=cuentas, antes=t['cuentas_antes'],
              que='Cuentas nuevas. El % es sobre las personas que abrieron el registro.'),
        _fila('Perfiles publicados', _con_tasa(publicados, tasa_publicacion), base=publicados,
              antes=t['publicados_antes'],
              que='Fichas publicadas, por cuentas nuevas o antiguas. El % es sobre las cuentas creadas.'),
    ]
    oferta_filas = [
        _fila('Perfiles activos', oferta['total'],
              que='Fichas activas en la base, se vean o no en el sitio.'),
        _fila('Con dueño', oferta['autoservicio'],
              que='Las creó o las reclamó el propio profesional. Son las que se ven en el sitio.'),
        _fila('Importados de fuentes públicas', oferta['importados'],
              que='Cargados de Google Maps antes del 18-10. No se muestran: esperan que su dueño los reclame.'),
        _fila('Con dueño e incompletos', incompletos,
              que='Les falta cómo atienden, una descripción de más de 60 letras o su título (si no es un oficio).'),
    ]

    # 19-12-2026 — Lo que de verdad importa: lo que responde el profesional a
    # "Te salió algún trabajo por ServiPlace?" (correo del lunes y su panel).
    respuestas = dict(TrabajoReportado.objects.filter(semana__gte=timezone.localdate(desde))
                      .order_by().values_list('respuesta').annotate(n=Count('id')))
    trabajos = sum(n * TrabajoReportado.TRABAJOS.get(r, 0) for r, n in respuestas.items())
    trabajos_filas = [
        _fila('Trabajos confirmados', trabajos,
              que='Lo que dicen los profesionales: "Sí, 1" suma uno y "Sí, 2 o más" suma dos (el piso). '
                  'Es la métrica que importa: un clic no es una pega.'),
        _fila('Respondieron', sum(respuestas.values()),
              que='Profesionales que tocaron una respuesta, una por semana.',
              extra=' · '.join(f'{texto}: {respuestas.get(clave, 0)}'
                               for clave, texto in TrabajoReportado.RESPUESTAS)),
    ]

    contexto = {
        'dias': dias, 'periodos': PERIODOS,
        'bloques': [
            {'titulo': 'Trabajos', 'cuando': f'{dias} días', 'filas': trabajos_filas},
            {'titulo': 'Oferta', 'cuando': 'hoy', 'filas': oferta_filas,
             'nota': ' · '.join(f"{g['nombre']}: {g['n']}" for g in grupos)},
            {'titulo': 'Demanda', 'cuando': f'{dias} días', 'filas': demanda},
            {'titulo': 'Conexión', 'cuando': f'{dias} días', 'filas': conexion},
            {'titulo': 'Captación', 'cuando': f'{dias} días', 'filas': captacion},
        ],
        'busquedas': busquedas, 'sin_resultados': sin_resultados,
        'tasa_sin_resultados': _tasa(sin_resultados, busquedas),
        'vistas': vistas, 'clics': clics, 'tasa_clic': tasa_clic,
        'clics_ficha': f['clics_ficha'], 'clics_tarjeta': f['clics_tarjeta'], 'clics_otros': clics_otros,
        'en_serie': en_serie,
        'visitas_portada': t['visitas_portada'], 'visitas_landing': t['visitas_landing'],
        'visitantes': visitantes,
        'registros_iniciados': registros_iniciados, 'cuentas': cuentas, 'publicados': publicados,
        'tasa_registro': tasa_registro, 'tasa_publicacion': tasa_publicacion,
        'usuarios_nuevos': usuarios_nuevos, 'como_supo': como_supo,
        'sin_resultado_top': sin_resultado_top, 'buscado_top': buscado_top, 'perfiles_top': perfiles_top,
        'serie_dias': serie_dias, 'oferta': oferta, 'grupos': grupos, 'incompletos': incompletos,
        'mercado': mercado,
        'diagnostico': diagnostico(visitantes, busquedas, sin_resultados, vistas, f['clics_ficha'],
                                   registros_iniciados, cuentas, buscaron=t['buscaron']),
        'page_title': 'Métricas | ServiPlace', 'robots': 'noindex',
    }
    return render(request, 'core/metricas.html', contexto)
