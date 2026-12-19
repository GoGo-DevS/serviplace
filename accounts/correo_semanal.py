"""Correo "Tu semana en ServiPlace" (16-12-2026).

Diego: "funcionar parecido a LinkedIn, dando los datos: si lo han visitado,
si lo han clickeado, y que se manden correos automáticamente". Tarea y
criterios C1-C7: docs/tareas/correo-semanal.md.

Cada lunes desde las 09:00 (Chile) sale, a cada profesional con ficha
pública, cuántas personas vieron su ficha y tocaron su WhatsApp la semana
pasada (lunes a domingo) contra la anterior, y UNA cosa concreta para subir
esos números. Los números salen de leads/numeros.py: la misma cuenta que el
panel de métricas y que el cuadro "Tu semana" del panel del profesional (C4).

Reglas:
  - Semana en cero, no hay correo (C1). A quien lleva un mes en cero, uno
    al mes con una mejora para su ficha, nada más.
  - Uno por persona por semana: fila única en ResumenSemanal (C2).
  - Baja con un clic, sin iniciar sesión (C3): link firmado en cada correo.
  - El correo de uno solo suma sus fichas (C6).
  - Si el servicio de correo falla, el sitio sigue, queda anotado y se
    reintenta en la pasada siguiente (C7).

Apagado mientras CORREO_SEMANAL no sea "1" en Render (config/settings.py).
El ensayo (`manage.py correo_semanal` o /cuenta/correo-semanal/) muestra a
quién le llegaría y con qué números sin mandar nada.
"""
import logging
import threading
import time as reloj
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.db import close_old_connections, transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from directory.models import Provider
from leads.numeros import por_ficha, sumar

from .models import ResumenSemanal, TrabajoReportado

logger = logging.getLogger(__name__)

HORA = 9            # lunes desde las 09:00
HORA_TOPE = 21      # nadie recibe correos de madrugada
# Si el sitio no tuvo visitas el lunes, sale de martes a jueves. Hasta el jueves
# desde el 17-12-2026: el primer correo se prendió un jueves de madrugada.
DIAS_PARA_PONERSE_AL_DIA = 4
LOTE = 40           # correos por pasada: Brevo gratis permite 300 al día
REVISAR_CADA = 10 * 60
SAL_BAJA = 'correo-semanal-baja'
SAL_TRABAJO = 'correo-semanal-trabajo'
# 19-12-2026 — Diego: el correo va SIN visitas ni clics. GA4 ve unas 7 veces
# menos que nuestro conteo: robots sin JS con agente de navegador pasan el
# filtro de leads/registro.py (diagnóstico de la sesión AGENTE SEO). Vuelven
# cuando haya 2 semanas contadas solo con lo que confirma el navegador. Mientras,
# el correo pregunta lo que de verdad importa: si salió algún trabajo.
MOSTRAR_NUMEROS = False
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre')


# ---- Cuándo -------------------------------------------------------------

def semana_cerrada(hoy=None):
    """(lunes, desde, hasta) de la última semana completa, lunes a domingo, en hora de Chile."""
    hoy = hoy or timezone.localdate()
    este_lunes = hoy - timedelta(days=hoy.weekday())
    lunes = este_lunes - timedelta(days=7)
    desde = timezone.make_aware(datetime.combine(lunes, time.min))
    hasta = timezone.make_aware(datetime.combine(este_lunes, time.min))
    return lunes, desde, hasta


def toca_enviar(ahora=None):
    local = timezone.localtime(ahora)
    return local.weekday() < DIAS_PARA_PONERSE_AL_DIA and HORA <= local.hour < HORA_TOPE


def correo_listo():
    """Prendido por Diego y con un servicio de correo de verdad detrás."""
    return bool(settings.CORREO_SEMANAL) and 'console' not in settings.EMAIL_BACKEND


def texto_semana(lunes):
    domingo = lunes + timedelta(days=6)
    if lunes.month == domingo.month:
        return f'del lunes {lunes.day} al domingo {domingo.day} de {MESES[domingo.month - 1]}'
    return (f'del lunes {lunes.day} de {MESES[lunes.month - 1]} '
            f'al domingo {domingo.day} de {MESES[domingo.month - 1]}')


# ---- Baja con un clic ---------------------------------------------------

def token_baja(user):
    return signing.Signer(salt=SAL_BAJA).sign(str(user.pk))


def usuario_de_token(token):
    """El pk del usuario, o None si el link fue alterado."""
    try:
        return int(signing.Signer(salt=SAL_BAJA).unsign(token))
    except (signing.BadSignature, ValueError):
        return None


def url_baja(user):
    return settings.SITE_URL + reverse('accounts:correo_baja', args=[token_baja(user)])


# ---- "Te salió algún trabajo?" con un toque ------------------------------

def token_trabajo(user_id, lunes):
    return signing.Signer(salt=SAL_TRABAJO).sign(f'{user_id}.{lunes.isoformat()}')


def de_token_trabajo(token):
    """(pk del usuario, lunes), o None si el link fue alterado."""
    try:
        pk, fecha = signing.Signer(salt=SAL_TRABAJO).unsign(token).split('.')
        return int(pk), datetime.strptime(fecha, '%Y-%m-%d').date()
    except (signing.BadSignature, ValueError):
        return None


def opciones_trabajo(user_id, lunes):
    """Los cuatro botones, cada uno con su link firmado. Sirve sin iniciar sesión."""
    token = token_trabajo(user_id, lunes)
    return [{'respuesta': clave, 'texto': texto,
             'url': settings.SITE_URL + reverse('accounts:trabajo_respuesta', args=[token, clave])}
            for clave, texto in TrabajoReportado.RESPUESTAS]


# ---- Qué se le dice a cada uno ------------------------------------------

def _plural(n, singular, plural):
    return f'{n} {singular if n == 1 else plural}'


def nombre_de_pila(provider):
    """El nombre de la persona, si no es parte del nombre del negocio ("Casa Ain" no es una persona)."""
    nombre = (provider.contact_name or '').split()[:1]
    negocio = provider.business_name.lower().split()
    return nombre[0] if nombre and nombre[0].lower() not in negocio else ''


def accion_sugerida(fichas):
    """UNA cosa para subir sus números: la primera que le falte, en este orden."""
    sitio = settings.SITE_URL
    varias = len(fichas) > 1
    for f in fichas:
        if not f.whatsapp_confirmado and not f.por_correo and f.url_confirmar_whatsapp:
            cual = f'el WhatsApp de {f.business_name}' if varias else 'tu WhatsApp'
            return {'texto': f'Confirma {cual}: la ficha lleva el sello y sale antes en los listados. '
                             'Se abre WhatsApp con el mensaje ya escrito; solo lo envías.',
                    'boton': 'Confirmar mi WhatsApp', 'url': f.url_confirmar_whatsapp}
    for f in fichas:
        if not f.images.all():
            return {'texto': f'Sube fotos de tus trabajos a {f.business_name}: quien busca quiere ver lo que haces.',
                    'boton': 'Subir fotos',
                    'url': sitio + reverse('accounts:provider_edit', args=[f.slug]) + '#fotos'}
    for f in fichas:
        if not f.historia_ig_autorizada:
            cual = f.business_name if varias else 'tu ficha'
            return {'texto': f'Marca la casilla de Instagram en {cual} y la publicamos en las historias '
                             'de @serviplace.cl, con tu cuenta etiquetada.',
                    'boton': 'Marcar la casilla',
                    'url': sitio + reverse('accounts:provider_edit', args=[f.slug]) + '#id_historia_ig_autorizada'}
    f = fichas[0]
    cual = f.business_name if varias else 'tu ficha'
    return {'texto': f'Comparte {cual} en tu historia de Instagram y etiquétanos @serviplace.cl: '
                     'la compartimos en la nuestra.',
            'boton': 'Bajar mi imagen para la historia', 'url': sitio + f.url_historia}


@dataclass
class Plan:
    """Lo que le tocaría a una persona esta semana. `tipo` vacío = no se le manda, por `motivo`."""
    user: object
    fichas: list
    visitas: int = 0
    clics: int = 0
    visitas_antes: int = 0
    clics_antes: int = 0
    detalle: list = field(default_factory=list)
    tipo: str = ''
    motivo: str = ''
    accion: dict = field(default_factory=dict)
    resumen: object = None  # la fila de ResumenSemanal de esta semana, si ya existe

    @property
    def nombre(self):
        return next((n for n in map(nombre_de_pila, self.fichas) if n), '')

    @property
    def estado(self):
        r = self.resumen
        if r is None:
            return 'pendiente' if self.tipo else 'no se manda'
        if r.enviado_en:
            return f'enviado {timezone.localtime(r.enviado_en):%d-%m %H:%M}'
        if r.enviandose():
            return 'enviándose'
        if r.intentos >= ResumenSemanal.MAX_INTENTOS:
            return f'sin más intentos: {r.error}'
        return f'reintenta ({r.intentos}/{ResumenSemanal.MAX_INTENTOS}): {r.error}' if r.error else 'pendiente'

    @property
    def por_enviar(self):
        r = self.resumen
        return bool(self.tipo) and (r is None or (
            not r.enviado_en and not r.enviandose() and r.intentos < ResumenSemanal.MAX_INTENTOS))


def fichas_con_dueno():
    """Fichas públicas de cuentas activas con correo que no se dieron de baja, por dueño.

    Sin las cuentas del equipo: la de ServiPlace tiene las fichas de los clientes
    de GoGoDevS, y un resumen de 14 fichas a contacto@ no le sirve a nadie.
    """
    fichas = (Provider.objects.publicos()
              .filter(owner__isnull=False, owner__is_active=True, owner__is_staff=False)
              .exclude(owner__email='')
              .exclude(owner__profile__correo_semanal=False)
              .select_related('owner', 'category', 'commune')
              .prefetch_related('images')
              .order_by('owner_id', 'created_at'))
    por_dueno = {}
    for f in fichas:
        por_dueno.setdefault(f.owner_id, []).append(f)
    return por_dueno


def armar(hoy=None, solo_usuario=None):
    """Un Plan por persona, con el motivo de cada omisión (para el ensayo). Consultas fijas (G-04)."""
    lunes, desde, hasta = semana_cerrada(hoy)
    por_dueno = fichas_con_dueno()
    if solo_usuario is not None:
        por_dueno = {k: v for k, v in por_dueno.items() if k == solo_usuario}
    ids = [f.pk for fichas in por_dueno.values() for f in fichas]
    semana = por_ficha(desde, hasta, antes_desde=desde - timedelta(days=7), providers=ids)
    mes = por_ficha(hasta - timedelta(days=28), hasta, providers=ids)
    resumenes = {r.user_id: r for r in ResumenSemanal.objects.filter(semana=lunes, user_id__in=list(por_dueno))}
    mensual_reciente = set(ResumenSemanal.objects.filter(
        tipo=ResumenSemanal.MENSUAL, enviado_en__isnull=False, semana__gt=lunes - timedelta(days=28),
        user_id__in=list(por_dueno)).values_list('user_id', flat=True))

    planes = []
    for fichas in por_dueno.values():
        user = fichas[0].owner
        plan = Plan(user=user, fichas=fichas, resumen=resumenes.get(user.pk))
        for f in fichas:
            fila = semana.get(f.pk, {})
            n = {k: fila.get(k, 0) for k in ('visitas', 'clics', 'visitas_antes', 'clics_antes')}
            plan.detalle.append({'ficha': f, **n})
            plan.visitas += n['visitas']
            plan.clics += n['clics']
            plan.visitas_antes += n['visitas_antes']
            plan.clics_antes += n['clics_antes']
        plan.accion = accion_sugerida(fichas)
        if plan.visitas or plan.clics:
            plan.tipo = ResumenSemanal.SEMANAL
        elif any(mes.get(f.pk, {}).get('visitas') or mes.get(f.pk, {}).get('clics') for f in fichas):
            plan.motivo = 'semana en cero'
        elif min(f.created_at for f in fichas) > hasta - timedelta(days=28):
            plan.motivo = 'semana en cero (lleva menos de un mes publicado)'
        elif user.pk in mensual_reciente:
            plan.motivo = 'mes en cero, ya recibió el correo del mes'
        else:
            plan.tipo = ResumenSemanal.MENSUAL
        planes.append(plan)
    return lunes, planes


def numeros_de(fichas, hoy=None):
    """El cuadro "Tu semana" del panel del profesional: lo mismo que dice su correo (C4)."""
    lunes, desde, hasta = semana_cerrada(hoy)
    filas = por_ficha(desde, hasta, antes_desde=desde - timedelta(days=7), providers=[f.pk for f in fichas])
    dueno = fichas[0].owner_id if fichas else None
    respondio = (TrabajoReportado.objects.filter(user_id=dueno, semana=lunes).first() if dueno else None)
    return {'semana': texto_semana(lunes), 'accion': accion_sugerida(fichas) if fichas else None,
            'numeros': MOSTRAR_NUMEROS, 'respondio': respondio,
            'trabajo': opciones_trabajo(dueno, lunes) if dueno else [],
            **sumar(filas.values(), 'visitas', 'clics', 'visitas_antes', 'clics_antes')}


# ---- El correo ------------------------------------------------------------

def asunto(plan):
    if plan.tipo == ResumenSemanal.MENSUAL:
        return 'Una idea para tu ficha en ServiPlace'
    if not MOSTRAR_NUMEROS:
        return 'Tu semana en ServiPlace: te salió algún trabajo?'
    a_que = 'a tus fichas' if len(plan.fichas) > 1 else 'a tu ficha'
    texto = f'Tu semana en ServiPlace: {_plural(plan.visitas, "visita", "visitas")} {a_que}'
    if plan.clics:
        texto += f' y {_plural(plan.clics, "clic", "clics")} a tu WhatsApp'
    return texto


def historias(fichas):
    """Lo que necesita para subir cada ficha a su historia: la imagen y el link del sticker."""
    return [{'nombre': f.business_name, 'imagen': settings.SITE_URL + f.url_historia,
             'enlace': f.enlace_historia} for f in fichas]


def contexto(plan, lunes):
    # 17-12-2026 — Diego: la idea es que suban su ficha a sus historias. Va en
    # todos los correos; si la acción sugerida era esa misma, no se repite.
    accion = plan.accion if plan.accion and not plan.accion['url'].endswith(plan.fichas[0].url_historia) else None
    return {
        'historias': historias(plan.fichas), 'accion': accion,
        'numeros': MOSTRAR_NUMEROS, 'trabajo': opciones_trabajo(plan.user.pk, lunes),
        'plan': plan, 'semana': texto_semana(lunes), 'saludo': f'Hola {plan.nombre}' if plan.nombre else 'Hola',
        'varias': len(plan.fichas) > 1, 'mensual': plan.tipo == ResumenSemanal.MENSUAL,
        'cambio_visitas': plan.visitas - plan.visitas_antes, 'cambio_clics': plan.clics - plan.clics_antes,
        'url_panel': settings.SITE_URL + reverse('accounts:dashboard'),
        'url_baja': url_baja(plan.user), 'sitio': settings.SITE_URL,
        # PNG y ruta sin hash: los correos no muestran SVG, y el correo de hoy
        # se sigue abriendo después de un deploy que cambie el hash.
        'logo': settings.SITE_URL + '/static/img/marca/serviplace-logo-horizontal.png',
    }


def mensaje(plan, lunes):
    ctx = contexto(plan, lunes)
    correo = EmailMultiAlternatives(
        subject=asunto(plan),
        body=render_to_string('accounts/correo/semanal.txt', ctx),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[plan.user.email],
        reply_to=[settings.CONTACT_EMAIL],
        headers={
            # Gmail y Yahoo muestran "Anular suscripción" con esto (RFC 8058).
            'List-Unsubscribe': f'<{ctx["url_baja"]}>',
            'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
        },
    )
    correo.attach_alternative(render_to_string('accounts/correo/semanal.html', ctx), 'text/html')
    return correo


# ---- El envío ---------------------------------------------------------------

def enviar(plan, lunes):
    """Manda el correo de `plan` una sola vez. Devuelve True si salió ahora.

    1. Reserva el intento en una transacción corta (fila única, con candado).
    2. Llama al servicio de correo SIN el candado puesto.
    3. Anota el resultado. Si falló, queda el error y se reintenta después.
    """
    with transaction.atomic():
        resumen, _ = ResumenSemanal.objects.select_for_update().get_or_create(
            user=plan.user, semana=lunes, defaults={'tipo': plan.tipo})
        if resumen.enviado_en or resumen.enviandose() or resumen.intentos >= ResumenSemanal.MAX_INTENTOS:
            plan.resumen = resumen
            return False
        resumen.tipo, resumen.visitas, resumen.clics = plan.tipo, plan.visitas, plan.clics
        resumen.intentos += 1
        resumen.enviando_desde = timezone.now()
        resumen.save()
    plan.resumen = resumen
    try:
        mensaje(plan, lunes).send()
    except Exception as error:  # noqa: BLE001 — un correo caído no puede tumbar el sitio (C7)
        resumen.error = f'{type(error).__name__}: {error}'[:500]
        resumen.enviando_desde = None
        resumen.save(update_fields=['error', 'enviando_desde'])
        logger.warning('No salió el resumen semanal de %s', plan.user.pk, exc_info=True)
        return False
    resumen.enviado_en = timezone.now()
    resumen.enviando_desde = None
    resumen.error = ''
    resumen.save(update_fields=['enviado_en', 'enviando_desde', 'error'])
    return True


def enviar_pendientes(hoy=None, limite=LOTE):
    """Una pasada: manda hasta `limite` correos pendientes. Devuelve cuántos salieron y cuántos quedan."""
    lunes, planes = armar(hoy)
    pendientes = [p for p in planes if p.por_enviar]
    enviados = sum(1 for p in pendientes[:limite] if enviar(p, lunes))
    return {'semana': lunes, 'enviados': enviados, 'quedan': max(0, len(pendientes) - limite),
            'fallidos': sum(1 for p in pendientes[:limite] if p.resumen and not p.resumen.enviado_en)}


# ---- El disparador (el sitio es su propio reloj, como la historia del día) ----

_candado = threading.Lock()
_proxima_revision = 0.0
_hilo = None
_semana_lista = None  # lunes de la semana ya despachada por este proceso


def revisar_correo_semanal():
    """Lanza una pasada en otro hilo si toca. Devuelve el hilo, o None."""
    global _proxima_revision, _hilo
    ahora = reloj.monotonic()
    if ahora < _proxima_revision:
        return None
    with _candado:
        if ahora < _proxima_revision:
            return None
        _proxima_revision = ahora + REVISAR_CADA
        if _hilo is not None and _hilo.is_alive():
            return None
    if not correo_listo() or not toca_enviar():
        return None
    if _semana_lista == semana_cerrada()[0]:
        return None
    _hilo = threading.Thread(target=_pasada, name='correo-semanal', daemon=True)
    _hilo.start()
    return _hilo


def _pasada():
    global _semana_lista
    close_old_connections()
    try:
        resultado = enviar_pendientes()
        if not resultado['quedan'] and not resultado['fallidos']:
            _semana_lista = resultado['semana']
    except Exception:
        logger.exception('Falló la pasada del correo semanal')
    finally:
        close_old_connections()


class CorreoSemanalMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if settings.CORREO_SEMANAL:
            try:
                revisar_correo_semanal()
            except Exception:
                logger.exception('No se pudo revisar el correo semanal')
        return response
