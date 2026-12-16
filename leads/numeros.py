"""Cómo se cuentan las visitas y los clics (16-12-2026).

Una sola definición para el panel de métricas del equipo, el cuadro "Tu
semana" del panel del profesional y el correo semanal: los tres tienen que
dar el mismo número (criterio C4 de docs/tareas/correo-semanal.md).

`LeadEvent` guarda cada evento, recargas incluidas. Contar filas inflaba:
cinco recargas de la misma ficha eran cinco visitas. Aquí se cuentan
PERSONAS POR DÍA. El hash `visitor` cambia a medianoche (leads/registro.py),
así que hashes distintos = personas distintas de cada día, sumadas: quien
vuelve otro día cuenta otra vez; quien recarga, no. Las filas sin hash
(anteriores al 18-10-2026 o creadas a mano) cuentan una cada una.

Los clics de WhatsApp EN SERIE no cuentan en ninguno de los tres: quien toca
WhatsApp en SERIE_MINIMO fichas distintas el mismo día no es un cliente, es
un robot que recorre el listado (en vivo, 16-12-2026: 179 de los 372 clics del
mes venían de 14 de esos). Sus visitas sí cuentan.

Todo con consultas agregadas (G-04): una consulta, haya 1 ficha o 500.
"""
from datetime import timedelta

from django.db.models import CharField, Count, Q, Value
from django.db.models.functions import Concat

from .models import LeadEvent

VISITA = LeadEvent.DETAIL_VIEW
CLIC = LeadEvent.WHATSAPP_CLICK
# `desde` del botón de WhatsApp (directory/views.py, whatsapp_redirect).
DESDE_FICHA = 'ficha'
DESDE_TARJETA = 'tarjeta'
# Fichas distintas con WhatsApp el mismo día desde las que ya es un robot.
SERIE_MINIMO = 6
_UN_DIA = timedelta(days=1)


def personas(filtro=None, *, por_ficha=False):
    """Expresión de agregado: personas distintas por día que cumplen `filtro`.

    `por_ficha=True` cuenta cada (persona, ficha): quien abre tres fichas el
    mismo día suma tres fichas abiertas, no una.
    """
    filtro = filtro if filtro is not None else Q()
    clave = (Concat('visitor', Value('|'), 'provider_id', output_field=CharField())
             if por_ficha else 'visitor')
    return (Count(clave, distinct=True, filter=filtro & ~Q(visitor=''))
            + Count('id', filter=filtro & Q(visitor='')))


def en_serie(desde, hasta):
    """Visitantes (persona-día) que tocaron WhatsApp en SERIE_MINIMO fichas o más.

    Mira desde un día antes y hasta un día después: el hash cambia a
    medianoche, así que el día que cruza el borde del período se mira entero.
    Siempre sobre TODAS las fichas, aunque el que pregunta sea una sola: un
    robot que tocó 10 fichas tampoco cuenta en la única que es de esta persona.
    Devuelve un queryset `visitor` + `fichas`, para usar como subconsulta.
    """
    return (LeadEvent.objects
            .filter(event_type=CLIC, created_at__gte=desde - _UN_DIA, created_at__lt=hasta + _UN_DIA)
            .exclude(visitor='').values('visitor')
            .annotate(fichas=Count('provider', distinct=True)).filter(fichas__gte=SERIE_MINIMO))


def sin_serie(eventos, desde, hasta):
    """`eventos` sin los clics de quien estuvo en serie (las visitas quedan)."""
    return eventos.exclude(event_type=CLIC, visitor__in=en_serie(desde, hasta).values('visitor'))


def por_ficha(desde, hasta, *, antes_desde=None, providers=None, campos=()):
    """Visitas y clics de cada ficha en [desde, hasta), en UNA consulta.

    Con `antes_desde`, también el período anterior [antes_desde, desde) en la
    misma consulta (`visitas_antes`, `clics_antes`), para comparar.
    `providers` limita a esas fichas (G-02: el correo de uno nunca suma las de
    otro). Devuelve {provider_id: fila}; solo trae fichas con algún evento.
    Sin los clics en serie (`en_serie`).
    """
    eventos = sin_serie(LeadEvent.objects.filter(
        provider__isnull=False, event_type__in=(VISITA, CLIC),
        created_at__gte=antes_desde or desde, created_at__lt=hasta,
    ), antes_desde or desde, hasta)
    if providers is not None:
        eventos = eventos.filter(provider__in=providers)
    ahora = Q(created_at__gte=desde)
    cuentas = {
        'visitas': personas(ahora & Q(event_type=VISITA)),
        'clics': personas(ahora & Q(event_type=CLIC)),
        'clics_ficha': personas(ahora & Q(event_type=CLIC, source_page=DESDE_FICHA)),
        'clics_tarjeta': personas(ahora & Q(event_type=CLIC, source_page=DESDE_TARJETA)),
        # Por su cuenta y no por resta: quien toca en la ficha y en la tarjeta
        # cuenta en las dos, y la resta daba negativo (-29 en vivo, 16-12-2026).
        'clics_otros': personas(ahora & Q(event_type=CLIC)
                                & ~Q(source_page__in=(DESDE_FICHA, DESDE_TARJETA))),
    }
    if antes_desde is not None:
        antes = Q(created_at__lt=desde)
        cuentas['visitas_antes'] = personas(antes & Q(event_type=VISITA))
        cuentas['clics_antes'] = personas(antes & Q(event_type=CLIC))
    filas = eventos.values('provider', *campos).annotate(**cuentas).order_by()
    return {fila['provider']: fila for fila in filas}


def sumar(filas, *claves):
    """Suma `claves` sobre las filas de `por_ficha`."""
    return {clave: sum(fila.get(clave, 0) for fila in filas) for clave in claves}
