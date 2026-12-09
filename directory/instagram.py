"""Historias automáticas en el Instagram de ServiPlace (09-12-2026).

Diego: "necesito automatizar el subir y etiquetar a los prestadores que se
vayan registrando, por historias". Con la API oficial de Instagram (Content
Publishing), comprobado en la documentación de Meta el 09-12-2026:

- se publica una historia de imagen y se MENCIONA al profesional (user_tags,
  disponible desde el 09-07-2025): le llega el aviso y la puede compartir;
- NO se puede poner el sticker de enlace: "Publishing stickers (i.e., link,
  poll, location) is not supported".

Cuándo: al confirmar Diego el WhatsApp en /cuenta/comprobaciones/ (ya miró la
ficha, así no sube spam a la cuenta de ServiPlace) y solo si el profesional
marcó la casilla (Provider.historia_ig_autorizada). Una ficha se publica una
sola vez (HistoriaInstagram es OneToOne) y se da por publicada solo con el id
que devuelve Instagram al publicar.

Sin IG_USER_ID / IG_ACCESS_TOKEN no hace nada. Las pruebas nunca llaman a
Instagram: reemplazan _llamar (o urlopen, las que miran a qué dirección va).

Dos clases de token (comprobado al conectar la cuenta el 09-12-2026): las apps
nuevas de Meta ya no ofrecen "Instagram Login" sino el "inicio de sesión
unificado", que entrega un token de usuario del sistema (empieza con EAA). Ese
va contra graph.facebook.com y no vence. Un token de Instagram Login (empieza
con IG) va contra graph.instagram.com y dura 60 días, por eso se renueva.
"""
import hashlib
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .models import CredencialInstagram, HistoriaInstagram

API_INSTAGRAM = 'https://graph.instagram.com'
API_FACEBOOK = 'https://graph.facebook.com'
# El token largo dura 60 días: se renueva cuando tiene más de 20, con margen
# para que una racha sin publicar no lo deje vencer.
RENOVAR_CADA = timezone.timedelta(days=20)
# Segundos entre consultas del estado del contenedor (una imagen suele quedar
# lista al tiro; en total se espera 10 s como mucho, dentro de la petición).
ESPERAS = (0, 2, 3, 5)
# Dónde queda la mención sobre la imagen (0 a 1): sobre la tarjeta con el nombre.
MENCION_X, MENCION_Y = 0.5, 0.45


class ErrorInstagram(Exception):
    pass


def configurado():
    return bool(settings.IG_USER_ID and settings.IG_ACCESS_TOKEN)


def _token_de_instagram():
    """True si el token de la variable es de Instagram Login (IGAA…); False si es de Facebook (EAA…)."""
    return settings.IG_ACCESS_TOKEN.startswith('IG')


def _api():
    return API_INSTAGRAM if _token_de_instagram() else API_FACEBOOK


def motivo_para_no_publicar(provider):
    """'' si corresponde publicar su historia; si no, el motivo (se muestra en comprobaciones)."""
    if not configurado():
        return 'Instagram no está conectado (faltan IG_USER_ID e IG_ACCESS_TOKEN)'
    if not provider.historia_ig_autorizada:
        return 'No marcó la casilla para compartir su ficha'
    if not provider.whatsapp_confirmado:
        return 'Falta confirmar su WhatsApp'
    if not (provider.is_active and provider.owner_id):
        return 'La ficha no es pública'
    return ''


def _llamar(metodo, ruta, datos, versionada=True):
    """Una llamada a la API de Instagram. Devuelve el JSON o lanza ErrorInstagram."""
    api = _api()
    base = f'{api}/{settings.IG_GRAPH_VERSION}' if versionada else api
    url = f'{base}/{ruta.lstrip("/")}'
    cuerpo = urlencode(datos)
    if metodo == 'GET':
        peticion = Request(f'{url}?{cuerpo}', method='GET')
    else:
        peticion = Request(url, data=cuerpo.encode(), method='POST')
    try:
        with urlopen(peticion, timeout=10) as respuesta:
            return json.loads(respuesta.read().decode() or '{}')
    except HTTPError as e:
        try:
            detalle = json.loads(e.read().decode()).get('error', {}).get('message', '')
        except ValueError:
            detalle = ''
        raise ErrorInstagram(f'HTTP {e.code}: {detalle or e.reason}') from None
    except (URLError, TimeoutError, OSError) as e:
        # Sin la URL: en un GET lleva el token.
        raise ErrorInstagram(f'Sin conexión con Instagram ({type(e).__name__})') from None


def _huella(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _token():
    """El token renovado si sigue siendo del mismo que está en la variable; si no, el de la variable."""
    credencial = CredencialInstagram.objects.filter(pk=1).first()
    if credencial and credencial.huella_env == _huella(settings.IG_ACCESS_TOKEN):
        return credencial.token, credencial
    return settings.IG_ACCESS_TOKEN, None


def renovar_token_si_toca():
    if not _token_de_instagram():
        # Token de usuario del sistema: no vence y no existe refresh_access_token para él.
        return settings.IG_ACCESS_TOKEN
    token, credencial = _token()
    if credencial and timezone.now() - credencial.renovado_en < RENOVAR_CADA:
        return token
    try:
        r = _llamar('GET', 'refresh_access_token',
                    {'grant_type': 'ig_refresh_token', 'access_token': token}, versionada=False)
    except ErrorInstagram:
        # Un token de menos de 24 horas todavía no se puede renovar; uno vencido
        # tampoco. Se sigue con el que hay y, si no sirve, falla la publicación
        # con el error de Instagram a la vista.
        return token
    nuevo = r.get('access_token')
    if not nuevo:
        return token
    segundos = int(r.get('expires_in') or 0)
    CredencialInstagram.objects.update_or_create(pk=1, defaults={
        'token': nuevo,
        'huella_env': _huella(settings.IG_ACCESS_TOKEN),
        'renovado_en': timezone.now(),
        'vence_en': timezone.now() + timezone.timedelta(seconds=segundos) if segundos else None,
    })
    return nuevo


def _esperar_listo(contenedor, token):
    for espera in ESPERAS:
        if espera:
            time.sleep(espera)
        estado = _llamar('GET', contenedor, {'fields': 'status_code', 'access_token': token}).get('status_code')
        if estado == 'FINISHED':
            return
        if estado in ('ERROR', 'EXPIRED'):
            raise ErrorInstagram(f'Instagram dejó la imagen en estado {estado}')
    raise ErrorInstagram('Instagram no terminó de procesar la imagen a tiempo')


def _crear_contenedor(datos):
    contenedor = _llamar('POST', f'{settings.IG_USER_ID}/media', datos).get('id')
    if not contenedor:
        raise ErrorInstagram('Instagram no devolvió el contenedor de la historia')
    return contenedor


def publicar_historia(provider, forzar=False):
    """Publica la historia de la ficha si corresponde.

    Devuelve (historia, publicada_ahora); (None, False) si no corresponde.
    `forzar` es el botón de comprobaciones: reintenta aunque ya se hayan gastado
    los intentos automáticos. Nunca publica dos veces la misma ficha: la fila
    queda bloqueada mientras se publica, así dos clics seguidos no suben dos.
    """
    if motivo_para_no_publicar(provider):
        return None, False
    with transaction.atomic():
        historia, _ = HistoriaInstagram.objects.select_for_update().get_or_create(provider=provider)
        if historia.publicada or (historia.intentos >= HistoriaInstagram.MAX_INTENTOS and not forzar):
            return historia, False
        historia.intentos += 1
        token = renovar_token_si_toca()
        imagen = (f'{settings.SITE_URL}{reverse("directory:historia", args=[provider.slug])}'
                  f'?v={provider.version_historia}')
        datos = {'image_url': imagen, 'media_type': 'STORIES', 'access_token': token}
        usuario = (provider.instagram or '').strip().lstrip('@')
        nota = ''
        try:
            if usuario:
                try:
                    contenedor = _crear_contenedor({**datos, 'user_tags': json.dumps(
                        [{'username': usuario, 'x': MENCION_X, 'y': MENCION_Y}])})
                except ErrorInstagram as e:
                    # Cuenta privada o usuario mal escrito: se publica igual, sin mención.
                    nota = f'Salió sin mención a @{usuario}: {e}'
                    usuario = ''
                    contenedor = _crear_contenedor(datos)
            else:
                contenedor = _crear_contenedor(datos)
            _esperar_listo(contenedor, token)
            media_id = _llamar('POST', f'{settings.IG_USER_ID}/media_publish',
                               {'creation_id': contenedor, 'access_token': token}).get('id')
            if not media_id:
                raise ErrorInstagram('Instagram no devolvió el id de la historia publicada')
        except ErrorInstagram as e:
            historia.error = str(e)[:1000]
            historia.save(update_fields=['intentos', 'error'])
            return historia, False
        historia.media_id = str(media_id)
        historia.con_mencion = usuario
        historia.error = nota
        historia.publicada_en = timezone.now()
        historia.save(update_fields=['intentos', 'media_id', 'con_mencion', 'error', 'publicada_en'])
        return historia, True
