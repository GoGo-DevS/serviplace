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

from . import contenido, historia_video
from .historia import dibujar
from .models import CarruselPublicado, CredencialInstagram, HistoriaDiaria, HistoriaInstagram, Provider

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


def _publicar_imagen(imagen, video, token, estado):
    """Publica una historia: primero el video con música; si no hay video o
    Instagram lo rechaza antes de publicarlo, la imagen. Devuelve el media_id
    o lanza ErrorInstagram."""
    media_id = ''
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


def _publicar_ficha(provider, token, estado):
    """La historia de la ficha, con la mención si tiene Instagram."""
    imagen = (f'{settings.SITE_URL}{reverse("directory:historia", args=[provider.slug])}'
              f'?v={provider.version_historia}' + ('&mencion=1' if estado['usuario'] else ''))
    return _publicar_imagen(imagen, _video(provider, estado['usuario'], estado['notas']), token, estado)


def _publicar_tip(tip, token, estado):
    """Una historia informativa de directory/contenido.py, con música si se puede."""
    imagen = f'{settings.SITE_URL}{reverse("directory:historia_tip", args=[tip["slug"]])}?v={contenido.DISENO}'
    video = ''
    if historia_video.disponible():
        try:
            video = historia_video.subir_imagen(f'tip-{tip["slug"]}-{contenido.DISENO}',
                                                contenido.dibujar_tip(tip), tip['slug'])
        except Exception as e:
            logger.warning('Tip %s sin video: %s', tip['slug'], e)
            estado['notas'].append(f'Salió en imagen, sin música: {e}')
    return _publicar_imagen(imagen, video, token, estado)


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


# --- La historia del día (11-12-2026; cinco por día desde el 27-12-2026) ----------
# Diego: "la idea es que todos los días" y después "unas cinco al día". Cada
# turno saca una ficha con la casilla marcada, la que lleva más tiempo sin
# salir; ninguna se repite antes de DIAS_ENTRE_HISTORIAS ni dos veces el mismo
# día. Si no queda ninguna, el turno saca una historia informativa
# (contenido.TIPS): así salen las cinco aunque haya pocas fichas. A los que no
# marcaron la casilla nunca se les publica: /privacidad/ se lo promete.
# Los días se cuentan por FECHA, no por hora.
DIAS_ENTRE_HISTORIAS = 3
# Horas (de Chile) de cada turno. Nada de historias a las 4 AM.
TURNOS = (10, 12, 14, 17, 20)
HORARIO_DEL_DIA = (10, 21)
# Si el sitio pasó dormido (plan free) y despierta con turnos atrasados, salen
# de a uno con este espacio, no todos juntos.
ESPACIO_ENTRE_HISTORIAS = timezone.timedelta(minutes=40)
# Los tips no se repiten antes de esto (si quedan otros sin usar).
DIAS_ENTRE_TIPS = 10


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
    # Las que ya tienen un turno hoy (aunque no haya salido) quedan para mañana.
    de_hoy = set(HistoriaDiaria.objects.filter(fecha=hoy, provider__isnull=False).values_list('provider_id', flat=True))

    def muy_reciente(p):
        return p.pk in ultima and (hoy - timezone.localdate(ultima[p.pk])).days < DIAS_ENTRE_HISTORIAS
    fichas = [p for p in fichas if not motivo_para_no_publicar(p) and not muy_reciente(p) and p.pk not in de_hoy]
    # Las que nunca salieron primero; después, la que salió hace más tiempo.
    return sorted(fichas, key=lambda p: (p.pk in ultima, ultima.get(p.pk) or p.created_at, p.pk))


def siguiente_tip(ahora=None):
    """El tip que lleva más tiempo sin salir (los que nunca salieron primero, en
    el orden del banco). Ninguno antes de DIAS_ENTRE_TIPS si hay otro; si todos
    salieron hace poco, igual el más antiguo: mejor un tip repetido que un turno vacío."""
    if not contenido.TIPS:
        return None
    hoy = timezone.localdate(ahora or timezone.now())
    ultimo = {}
    for slug, cuando in HistoriaDiaria.objects.exclude(tip='').values_list('tip', 'fecha'):
        if slug not in ultimo or cuando > ultimo[slug]:
            ultimo[slug] = cuando
    de_hoy = set(HistoriaDiaria.objects.filter(fecha=hoy).exclude(tip='').values_list('tip', flat=True))
    orden = sorted(range(len(contenido.TIPS)), key=lambda i: (
        contenido.TIPS[i]['slug'] in de_hoy,
        contenido.TIPS[i]['slug'] in ultimo and (hoy - ultimo[contenido.TIPS[i]['slug']]).days < DIAS_ENTRE_TIPS,
        ultimo.get(contenido.TIPS[i]['slug']) or timezone.datetime.min.date(), i))
    return contenido.TIPS[orden[0]]


def dentro_del_horario(ahora=None):
    hora = timezone.localtime(ahora or timezone.now()).hour
    return HORARIO_DEL_DIA[0] <= hora < HORARIO_DEL_DIA[1]


def turnos_vencidos(ahora=None):
    """Los turnos de hoy cuya hora ya llegó (vacío fuera del horario)."""
    hora = timezone.localtime(ahora or timezone.now()).hour
    if not HORARIO_DEL_DIA[0] <= hora < HORARIO_DEL_DIA[1]:
        return []
    return [i for i, h in enumerate(TURNOS) if h <= hora]


def turno_pendiente(hoy=None, ahora=None, forzar=False):
    """El turno que toca publicar ahora, o None.

    Sin `forzar`: el primer turno vencido que no salió ni gastó sus intentos,
    siempre que no haya otro publicándose y la última historia de hoy haya
    salido hace al menos ESPACIO_ENTRE_HISTORIAS. Con `forzar` (el botón de
    comprobaciones): el primer turno del día que no salió, aunque no sea su
    hora o ya gastó sus intentos; nunca encima de uno en curso."""
    ahora = ahora or timezone.now()
    hoy = hoy or timezone.localdate(ahora)
    filas = {d.turno: d for d in HistoriaDiaria.objects.filter(fecha=hoy)}
    if any(d.publicandose(ahora) for d in filas.values()):
        return None
    if not forzar:
        ultima = max((d.publicada_en for d in filas.values() if d.publicada and d.publicada_en), default=None)
        if ultima and ahora - ultima < ESPACIO_ENTRE_HISTORIAS:
            return None
    for i in (range(len(TURNOS)) if forzar else turnos_vencidos(ahora)):
        d = filas.get(i)
        if d is None or (not d.publicada and (forzar or d.intentos < HistoriaDiaria.MAX_INTENTOS)):
            return i
    return None


def clave_del_reloj():
    """La clave de la URL que llama el reloj (cron-job.org). Sale de SECRET_KEY,
    así no hace falta otra variable en Render; solo el staff la ve, en
    /cuenta/comprobaciones/."""
    return hmac.new(settings.SECRET_KEY.encode(), b'historia-del-dia', hashlib.sha256).hexdigest()[:32]


def publicar_historia_del_dia(hoy=None, forzar=False):
    """Publica la historia del turno que toca, si hay uno. Devuelve (dia, publicada_ahora).

    Tres pasos. 1) Con la fila del turno bloqueada (transacción corta) se elige
    la ficha o el tip, se cuenta el intento y se marca `publicando_desde`.
    2) Se publica en Instagram sin bloquear nada (con video tarda ~90 s).
    3) Se guarda el resultado. Si llegan dos llamados a la vez, el segundo ve la
    marca y no publica otra. Si el worker muere en el paso 2, el intento quedó
    contado y la marca vence a los PUBLICANDO_MAXIMO: el siguiente llamado
    reintenta lo mismo, hasta MAX_INTENTOS. `forzar` es el botón de
    comprobaciones: publica el siguiente turno del día aunque no sea su hora.
    """
    if not configurado():
        return None, False
    ahora = timezone.now()
    hoy = hoy or timezone.localdate(ahora)
    turno = turno_pendiente(hoy, ahora, forzar=forzar)
    if turno is None:
        return HistoriaDiaria.objects.filter(fecha=hoy).order_by('-turno').first(), False
    with transaction.atomic():
        dia, _ = HistoriaDiaria.objects.select_for_update().get_or_create(fecha=hoy, turno=turno)
        if dia.publicada or dia.publicandose() or (dia.intentos >= HistoriaDiaria.MAX_INTENTOS and not forzar):
            return dia, False
        provider, tip = dia.provider, contenido.tip(dia.tip) if dia.tip else None
        if tip is None and (provider is None or motivo_para_no_publicar(provider)):
            candidatas = [p for p in candidatas_del_dia(ahora) if p.pk != dia.provider_id]
            provider = candidatas[0] if candidatas else None
            tip = None if provider else siguiente_tip(ahora)
        if provider is None and tip is None:
            dia.error = 'No hay fichas que puedan salir ni tips en el banco'
            dia.save(update_fields=['error'])
            return dia, False
        dia.provider = None if tip else provider
        dia.tip = tip['slug'] if tip else ''
        dia.intentos += 1
        dia.publicando_desde = timezone.now()
        dia.save(update_fields=['provider', 'tip', 'intentos', 'publicando_desde'])

    estado = {'usuario': '' if tip else provider.usuario_instagram, 'notas': []}
    try:
        token = renovar_token_si_toca()
        media_id = _publicar_tip(tip, token, estado) if tip else _publicar_ficha(provider, token, estado)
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


def _en_otro_hilo(nombre, funcion, **kw):
    def tarea():
        close_old_connections()
        try:
            funcion(**kw)
        except Exception:
            logger.exception('Falló %s', nombre)
        finally:
            close_old_connections()
    hilo = threading.Thread(target=tarea, name=nombre, daemon=True)
    hilo.start()
    return hilo


def publicar_del_dia_en_segundo_plano(forzar=False):
    """Igual que publicar_en_segundo_plano, para la historia del día."""
    return _en_otro_hilo('historia-del-dia', publicar_historia_del_dia, forzar=forzar)


# --- Carruseles del feed (27-12-2026) ----------------------------------------------
# Diego: "hacer contenido, carruseles o stories informativas". Los textos están
# en contenido.CARRUSELES y Diego los aprobó antes de salir. Salen solos los
# DIAS_CARRUSEL desde HORA_CARRUSEL, uno por día, en el orden del banco, y ninguno
# se repite (el feed queda para siempre). Si uno gasta sus intentos, el
# siguiente toma su lugar y ese queda para el botón de comprobaciones.
DIAS_CARRUSEL = (0, 2, 4)  # lunes, miércoles y viernes
HORA_CARRUSEL = 13


def carrusel_pendiente(ahora=None, forzar=False):
    """El carrusel que toca publicar ahora, o None. Con `forzar` (el botón),
    el siguiente que no salió, sea el día que sea, aunque haya gastado sus intentos."""
    if not (configurado() and settings.IG_CARRUSELES):
        return None
    ahora = ahora or timezone.now()
    local = timezone.localtime(ahora)
    filas = {c.slug: c for c in CarruselPublicado.objects.all()}
    if any(c.publicandose(ahora) for c in filas.values()):
        return None
    if not forzar:
        if local.weekday() not in DIAS_CARRUSEL or not HORA_CARRUSEL <= local.hour < HORARIO_DEL_DIA[1]:
            return None
        if any(c.publicada_en and timezone.localdate(c.publicada_en) == local.date() for c in filas.values()):
            return None
    for c in contenido.CARRUSELES:
        fila = filas.get(c['slug'])
        if fila is None or (not fila.publicada and (forzar or fila.intentos < CarruselPublicado.MAX_INTENTOS)):
            return c
    return None


def publicar_carrusel(forzar=False):
    """Publica el carrusel que toca. Devuelve (fila, publicado_ahora). Mismos
    tres pasos y mismas marcas que la historia del día."""
    c = carrusel_pendiente(forzar=forzar)
    if c is None:
        return None, False
    with transaction.atomic():
        fila, _ = CarruselPublicado.objects.select_for_update().get_or_create(slug=c['slug'])
        if fila.publicada or fila.publicandose() or (fila.intentos >= CarruselPublicado.MAX_INTENTOS and not forzar):
            return fila, False
        fila.intentos += 1
        fila.publicando_desde = timezone.now()
        fila.save(update_fields=['intentos', 'publicando_desde'])
    estado = {'usuario': '', 'notas': []}
    try:
        token = renovar_token_si_toca()
        hijos = []
        for n in range(1, contenido.total_laminas(c) + 1):
            url = (f'{settings.SITE_URL}{reverse("directory:carrusel_lamina", args=[c["slug"], n])}'
                   f'?v={contenido.DISENO}')
            try:
                hijos.append(_crear_contenedor({'image_url': url, 'is_carousel_item': 'true', 'access_token': token}))
            except ErrorInstagram as e:
                raise ErrorContenedor(f'lámina {n}: {e}') from None
        for hijo in hijos:
            _esperar_listo(hijo, token)
        media_id = _publicar_contenedor({'media_type': 'CAROUSEL', 'children': ','.join(hijos),
                                         'caption': c['texto'], 'access_token': token}, token, ESPERAS, estado)
    except Exception as e:
        fila.error = ' · '.join([*estado['notas'], str(e) or type(e).__name__])[:1000]
        fila.publicando_desde = None
        if isinstance(e, ErrorDudoso):
            fila.intentos = max(fila.intentos, CarruselPublicado.MAX_INTENTOS)
        fila.save(update_fields=['intentos', 'error', 'publicando_desde'])
        if isinstance(e, ErrorInstagram):
            return fila, False
        raise
    fila.media_id = media_id
    fila.error = ' · '.join(estado['notas'])[:1000]
    fila.publicada_en = timezone.now()
    fila.publicando_desde = None
    fila.save(update_fields=['media_id', 'error', 'publicada_en', 'publicando_desde'])
    return fila, True


def publicar_carrusel_en_segundo_plano(forzar=False):
    return _en_otro_hilo('carrusel-ig', publicar_carrusel, forzar=forzar)
