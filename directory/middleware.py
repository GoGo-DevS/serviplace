"""El sitio es su propio reloj para la historia del día (15-12-2026).

Diego: "quiero que diariamente se publiquen historias". La URL del reloj
necesita que alguien cree a mano el trabajo en cron-job.org; sin él no sale
ninguna. Ahora, cuando llega la hora de un turno (instagram.TURNOS), la
primera visita (de una persona o de un bot, da igual) lanza la publicación en
otro hilo. La URL del reloj sigue sirviendo de respaldo. Desde el 27-12-2026
lanza también el carrusel del feed los días que toca (instagram.DIAS_CARRUSEL).

Barato: cada proceso mira la base como mucho una vez cada REVISAR_CADA
segundos; el resto de las visitas no hace nada. Nunca rompe una visita: si
algo falla, queda en el log y la respuesta sale igual.
"""
import logging
import threading
import time

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

REVISAR_CADA = 10 * 60

_candado = threading.Lock()
_proxima_revision = 0.0
_hilo = None
_hilo_carrusel = None


def revisar_historia_del_dia():
    """Lanza la historia del día en otro hilo si toca. Devuelve el hilo, o None."""
    global _proxima_revision, _hilo
    ahora = time.monotonic()
    if ahora < _proxima_revision:
        return None
    with _candado:
        if ahora < _proxima_revision:
            return None
        _proxima_revision = ahora + REVISAR_CADA
        if _hilo is not None and _hilo.is_alive():
            return None
    from directory import instagram
    if not instagram.configurado():
        return None
    _revisar_carrusel(instagram)
    if instagram.turno_pendiente() is None:
        return None
    _hilo = instagram.publicar_del_dia_en_segundo_plano()
    return _hilo


def _revisar_carrusel(instagram):
    global _hilo_carrusel
    if _hilo_carrusel is not None and _hilo_carrusel.is_alive():
        return
    try:
        if instagram.carrusel_pendiente() is not None:
            _hilo_carrusel = instagram.publicar_carrusel_en_segundo_plano()
    except Exception:
        logger.exception('No se pudo revisar el carrusel del día')


class HistoriaDelDiaMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if settings.IG_HISTORIA_DEL_DIA_SOLA:
            try:
                revisar_historia_del_dia()
            except Exception:
                logger.exception('No se pudo revisar la historia del día')
        return response
