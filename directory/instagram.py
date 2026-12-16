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
import hmac
import json
import logging
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import close_old_connections, transaction
from django.urls import reverse
from django.utils import timezone

from . import historia_video
from .historia import dibujar
from .models import CredencialInstagram, HistoriaDiaria, HistoriaInstagram, Provider

logger = logging.getLogger(__name__)

API_INSTAGRAM = 'https://graph.instagram.com'
API_FACEBOOK = 'https://graph.facebook.com'
# El token largo dura 60 días: se renueva cuando tiene más de 20, con margen
# para que una racha sin publicar no lo deje vencer.
RENOVAR_CADA = timezone.timedelta(days=20)
# Segundos entre consultas del estado del contenedor. Una imagen suele quedar
# lista al tiro (10 s como mucho); un video tarda más (hasta ~90 s), por eso en
# producción se publica en segundo plano (publicar_en_segundo_plano).
ESPERAS = (0, 2, 3, 5)
ESPERAS_VIDEO = (5, 5, 5, 10, 10, 10, 15, 15, 15)
# 09-12-2026: con 10 s, media_publish se cortó en la historia de Salón Amanda y
# Instagram la publicó igual. Publicar puede tardar: se le dan 60 s, y si aun así
# se corta, se pregunta al contenedor (ESPERAS_CONFIRMAR) antes de darla por fallida.
ESPERA_PUBLICAR = 60
ESPERAS_CONFIRMAR = (0, 5, 10)
# Dónde queda la etiqueta (0 a 1): sobre el "@usuario" escrito al pie de la
# historia (historia.LINEA_PIE), así tocarlo abre su perfil.
MENCION_X, MENCION_Y = 0.5, 0.81


class ErrorInstagram(Exception):
    pass


class ErrorContenedor(ErrorInstagram):
    """Falló antes de publicar (al crear el contenedor o al procesarlo): todavía
    no hay nada publicado, así que se puede probar con la imagen."""


class ErrorDudoso(ErrorInstagram):
    """media_publish no respondió y tampoco se pudo preguntar al contenedor: la
    historia puede haber salido. Nada automático la reintenta (se duplicaría);
    solo el botón de comprobaciones, después de mirar @serviplace.cl."""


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


def _llamar(metodo, ruta, datos, versionada=True, timeout=10):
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
        with urlopen(peticion, timeout=timeout) as respuesta:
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


def _esperar_listo(contenedor, token, esperas=ESPERAS):
    for espera in esperas:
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


def _publicar_contenedor(datos, token, esperas, estado):
    """Crea el contenedor (con la mención si Instagram la acepta), espera a que
    quede listo y lo publica. Devuelve el media_id. `estado` lleva el usuario a
    mencionar y las notas; si la mención se rechaza, queda vacío para el resto."""
    try:
        if estado['usuario']:
            try:
                contenedor = _crear_contenedor({**datos, 'user_tags': json.dumps(
                    [{'username': estado['usuario'], 'x': MENCION_X, 'y': MENCION_Y}])})
            except ErrorInstagram as e:
                # Cuenta privada o usuario mal escrito: se publica igual, sin mención.
                # Si sin mención también falla, el problema no era la mención (era el
                # video, por ejemplo): la mención se conserva para el siguiente intento.
                contenedor = _crear_contenedor(datos)
                estado['notas'].append(f'Salió sin mención a @{estado["usuario"]}: {e}')
                estado['usuario'] = ''
        else:
            contenedor = _crear_contenedor(datos)
        _esperar_listo(contenedor, token, esperas)
    except ErrorInstagram as e:
        raise ErrorContenedor(str(e)) from None
    try:
        media_id = _llamar('POST', f'{settings.IG_USER_ID}/media_publish',
                           {'creation_id': contenedor, 'access_token': token}, timeout=ESPERA_PUBLICAR).get('id')
    except ErrorInstagram as e:
        # La respuesta no llegó, pero la historia puede haber salido igual.
        # Reintentar a ciegas la duplicaría: se le pregunta al contenedor.
        estado_final = _estado_tras_publicar(contenedor, token)
        if estado_final == 'PUBLISHED':
            estado['notas'].append(f'Instagram tardó en confirmar ({e}), pero la historia quedó publicada')
            return f'contenedor:{contenedor}'[:40]
        if estado_final in ('FINISHED', 'ERROR', 'EXPIRED'):
            raise
        raise ErrorDudoso(f'{e}. No se pudo saber si salió: revisa @serviplace.cl antes de reintentar') from None
    if not media_id:
        raise ErrorInstagram('Instagram no devolvió el id de la historia publicada')
    return str(media_id)


def _estado_tras_publicar(contenedor, token):
    """Estado del contenedor después de un media_publish sin respuesta:
    PUBLISHED si la historia salió; '' si tampoco se pudo preguntar."""
    estado_final = ''
    for espera in ESPERAS_CONFIRMAR:
        if espera:
            time.sleep(espera)
        try:
            estado_final = _llamar('GET', contenedor, {'fields': 'status_code', 'access_token': token}).get(
                'status_code') or ''
        except ErrorInstagram:
            estado_final = ''
            continue
        if estado_final == 'PUBLISHED':
            break
    return estado_final


def _video(provider, usuario, notas):
    """URL del MP4 con música, o '' si no se puede (entonces sale la imagen)."""
    if not historia_video.disponible():
        return ''
    try:
        return historia_video.subir(provider, dibujar(provider, mencion=usuario))
    except Exception as e:  # ffmpeg, R2 o el dibujo: nada de eso impide publicar la imagen
        logger.warning('Historia de %s sin video: %s', provider.pk, e)
        notas.append(f'Salió en imagen, sin música: {e}')
        return ''


def _publicar_ficha(provider, token, estado):
    """Publica la historia de la ficha: primero el video con música; si el
    video no se puede armar o Instagram lo rechaza antes de publicarlo, la
    imagen. Devuelve el media_id o lanza ErrorInstagram."""
    imagen = (f'{settings.SITE_URL}{reverse("directory:historia", args=[provider.slug])}'
              f'?v={provider.version_historia}' + ('&mencion=1' if estado['usuario'] else ''))
    media_id = ''
    video = _video(provider, estado['usuario'], estado['notas'])
    if video:
        try:
            media_id = _publicar_contenedor(
                {'video_url': video, 'media_type': 'STORIES', 'access_token': token},
                token, ESPERAS_VIDEO, estado)
        except ErrorContenedor as e:
            estado['notas'].append(f'Instagram no aceptó el video ({e}); salió la imagen, sin música')
    if not media_id:
        media_id = _publicar_contenedor(
            {'image_url': imagen, 'media_type': 'STORIES', 'access_token': token},
            token, ESPERAS, estado)
    return media_id


def publicar_historia(provider, forzar=False):
    """Publica la historia de la ficha si corresponde.

    Devuelve (historia, publicada_ahora); (None, False) si no corresponde.
    `forzar` es el botón de comprobaciones: reintenta aunque ya se hayan gastado
    los intentos automáticos. Nunca publica dos veces la misma ficha: la fila
    queda bloqueada mientras se publica, así dos clics seguidos no suben dos.
    Primero intenta el video con música; si el video no se puede armar o
    Instagram lo rechaza antes de publicarlo, sale la imagen.
    """
    if motivo_para_no_publicar(provider):
        return None, False
    with transaction.atomic():
        historia, _ = HistoriaInstagram.objects.select_for_update().get_or_create(provider=provider)
        if historia.publicada or (historia.intentos >= HistoriaInstagram.MAX_INTENTOS and not forzar):
            return historia, False
        historia.intentos += 1
        token = renovar_token_si_toca()
        estado = {'usuario': provider.usuario_instagram, 'notas': []}
        try:
            media_id = _publicar_ficha(provider, token, estado)
        except ErrorInstagram as e:
            historia.error = ' · '.join([*estado['notas'], str(e)])[:1000]
            historia.save(update_fields=['intentos', 'error'])
            return historia, False
        historia.media_id = media_id
        historia.con_mencion = estado['usuario']
        historia.error = ' · '.join(estado['notas'])[:1000]
        historia.publicada_en = timezone.now()
        historia.save(update_fields=['intentos', 'media_id', 'con_mencion', 'error', 'publicada_en'])
        return historia, True


def publicar_en_segundo_plano(provider_id, forzar=False):
    """Publica en un hilo aparte: con video, Instagram tarda más que los 30 s que
    gunicorn le da a una petición. El resultado queda en HistoriaInstagram y se
    ve en comprobaciones (publicada, o el error)."""
    def tarea():
        close_old_connections()
        try:
            publicar_historia(Provider.objects.get(pk=provider_id), forzar=forzar)
        except Exception:
            logger.exception('Falló la historia de Instagram de la ficha %s', provider_id)
        finally:
            close_old_connections()
    hilo = threading.Thread(target=tarea, name=f'historia-ig-{provider_id}', daemon=True)
    hilo.start()
    return hilo


# --- La historia del día (11-12-2026) -------------------------------------------
# Diego: "la idea es que todos los días". Una ficha por día, rotando entre las que
# marcaron la casilla. La que lleva más tiempo sin salir va primero, y ninguna se
# repite antes de DIAS_ENTRE_HISTORIAS: con pocas fichas, mejor un día sin
# historia que la misma ficha cada dos días. Se cuenta por FECHA, no por hora:
# una que salió el lunes a las 22:00 vuelve a poder salir el sábado al mediodía.
DIAS_ENTRE_HISTORIAS = 5
# Horas (de Chile) en que el reloj puede publicarla: nada de historias a las 4 AM.
HORARIO_DEL_DIA = (10, 21)
# Desde esta hora el sitio la publica solo, con la primera visita (15-12-2026).
HORA_DE_LA_HISTORIA = 12


def candidatas_del_dia(ahora=None):
    """Las fichas que pueden salir hoy, la que lleva más tiempo sin salir primero
    (contando la primera historia y las del día)."""
    ahora = ahora or timezone.now()
    fichas = list(Provider.objects.publicos().filter(
        historia_ig_autorizada=True, whatsapp_confirmado_en__isnull=False, owner__isnull=False))
    ultima = {}
    publicadas = [*HistoriaDiaria.objects.exclude(media_id='').values_list('provider_id', 'publicada_en'),
                  *HistoriaInstagram.objects.exclude(media_id='').values_list('provider_id', 'publicada_en')]
    for provider_id, cuando in publicadas:
        if provider_id and cuando and (provider_id not in ultima or cuando > ultima[provider_id]):
            ultima[provider_id] = cuando
    hoy = timezone.localdate(ahora)

    def muy_reciente(p):
        return p.pk in ultima and (hoy - timezone.localdate(ultima[p.pk])).days < DIAS_ENTRE_HISTORIAS
    fichas = [p for p in fichas if not motivo_para_no_publicar(p) and not muy_reciente(p)]
    # Las que nunca salieron primero; después, la que salió hace más tiempo.
    return sorted(fichas, key=lambda p: (p.pk in ultima, ultima.get(p.pk) or p.created_at, p.pk))


def dentro_del_horario(ahora=None):
    hora = timezone.localtime(ahora or timezone.now()).hour
    return HORARIO_DEL_DIA[0] <= hora < HORARIO_DEL_DIA[1]


def clave_del_reloj():
    """La clave de la URL que llama el reloj (cron-job.org). Sale de SECRET_KEY,
    así no hace falta otra variable en Render; solo el staff la ve, en
    /cuenta/comprobaciones/."""
    return hmac.new(settings.SECRET_KEY.encode(), b'historia-del-dia', hashlib.sha256).hexdigest()[:32]


def toca_publicar_sola(ahora=None):
    """Desde HORA_DE_LA_HISTORIA hasta el cierre del horario, el propio sitio
    lanza la historia del día con la primera visita (ver directory/middleware.py)."""
    hora = timezone.localtime(ahora or timezone.now()).hour
    return HORA_DE_LA_HISTORIA <= hora < HORARIO_DEL_DIA[1]


def publicar_historia_del_dia(hoy=None, forzar=False):
    """Publica la historia de hoy si todavía no salió. Devuelve (dia, publicada_ahora).

    Tres pasos. 1) Con la fila del día bloqueada (transacción corta) se elige la
    ficha, se cuenta el intento y se marca `publicando_desde`. 2) Se publica en
    Instagram sin bloquear nada (con video tarda ~90 s). 3) Se guarda el
    resultado. Si llegan dos llamados a la vez, el segundo ve la marca y no
    publica otra. Si el worker muere en el paso 2, el intento quedó contado y la
    marca vence a los PUBLICANDO_MAXIMO: el siguiente llamado reintenta la misma
    ficha, hasta MAX_INTENTOS en el día. `forzar` es el botón de comprobaciones:
    reintenta aunque se hayan gastado esos intentos, pero nunca encima de uno en curso.
    """
    if not configurado():
        return None, False
    hoy = hoy or timezone.localdate()
    with transaction.atomic():
        dia, _ = HistoriaDiaria.objects.select_for_update().get_or_create(fecha=hoy)
        if dia.publicada or dia.publicandose() or (dia.intentos >= HistoriaDiaria.MAX_INTENTOS and not forzar):
            return dia, False
        provider = dia.provider
        if provider is None or motivo_para_no_publicar(provider):
            candidatas = candidatas_del_dia()
            provider = candidatas[0] if candidatas else None
        if provider is None:
            dia.error = (f'Ninguna ficha con la casilla marcada lleva {DIAS_ENTRE_HISTORIAS} días '
                         f'o más sin salir en una historia')
            dia.save(update_fields=['error'])
            return dia, False
        dia.provider = provider
        dia.intentos += 1
        dia.publicando_desde = timezone.now()
        dia.save(update_fields=['provider', 'intentos', 'publicando_desde'])

    estado = {'usuario': provider.usuario_instagram, 'notas': []}
    try:
        token = renovar_token_si_toca()
        media_id = _publicar_ficha(provider, token, estado)
    except Exception as e:
        dia.error = ' · '.join([*estado['notas'], str(e) or type(e).__name__])[:1000]
        dia.publicando_desde = None
        if isinstance(e, ErrorDudoso):
            dia.intentos = max(dia.intentos, HistoriaDiaria.MAX_INTENTOS)
        dia.save(update_fields=['intentos', 'error', 'publicando_desde'])
        if isinstance(e, ErrorInstagram):
            return dia, False
        raise
    dia.media_id = media_id
    dia.con_mencion = estado['usuario']
    dia.error = ' · '.join(estado['notas'])[:1000]
    dia.publicada_en = timezone.now()
    dia.publicando_desde = None
    dia.save(update_fields=['media_id', 'con_mencion', 'error', 'publicada_en', 'publicando_desde'])
    return dia, True


def publicar_del_dia_en_segundo_plano(forzar=False):
    """Igual que publicar_en_segundo_plano, para la historia del día."""
    def tarea():
        close_old_connections()
        try:
            publicar_historia_del_dia(forzar=forzar)
        except Exception:
            logger.exception('Falló la historia del día')
        finally:
            close_old_connections()
    hilo = threading.Thread(target=tarea, name='historia-del-dia', daemon=True)
    hilo.start()
    return hilo
