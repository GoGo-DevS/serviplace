"""El sitio es su propio reloj para la historia del día (15-12-2026).

Diego: "quiero que diariamente se publiquen historias". La URL del reloj
necesita que alguien cree a mano el trabajo en cron-job.org; sin él no sale
ninguna. Ahora, desde HORA_DE_LA_HISTORIA, la primera
visita del día (de una persona o de un bot, da igual) lanza la publicación en
otro hilo. La URL del reloj sigue sirviendo de respaldo.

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
    from directory.models import HistoriaDiaria
    if not instagram.configurado() or not instagram.toca_publicar_sola():
        return None
    dia = HistoriaDiaria.objects.filter(fecha=timezone.localdate()).first()
    if dia and (dia.publicada or dia.publicandose() or dia.intentos >= HistoriaDiaria.MAX_INTENTOS):
        return None
    _hilo = instagram.publicar_del_dia_en_segundo_plano()
    return _hilo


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
