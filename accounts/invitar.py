"""Invitar a reclamar (28-12-2026).

Los 361 perfiles importados de Google Maps no se muestran desde el 18-10: eran
datos sin consentimiento (Ley 21.719). Se guardaron como lista para invitar a
sus dueños. Esta es esa lista: Diego les escribe por WhatsApp a mano, de a
pocos por día (escribirle a muchos desconocidos el mismo día arriesga que Meta
bloquee el número), con el mensaje y el enlace listos.

Reglas que vienen de errores ya cometidos (AGENTS.md D-06, D-08):
- A cada uno se le escribe UNA vez: al abrir su WhatsApp queda marcado.
- Quien pide que no le escriban, o que borremos sus datos, sale de la lista
  para siempre (no_contactar). El mensaje dice cómo pedirlo.
- Solo números de celular: un fijo no tiene WhatsApp y el enlace fallaría.
"""
import re
from datetime import timedelta
from urllib.parse import quote, urlencode

from django.conf import settings
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from directory.models import Provider
from leads.models import LeadEvent

TOPE_DIARIO = 20


def numero_movil(texto):
    """'+56 9 8765 4321', '9 8765 4321' o '56987654321' -> '56987654321'.
    Un fijo o un número raro devuelve '' (no se le puede escribir por WhatsApp)."""
    digitos = re.sub(r'\D', '', texto or '')
    if len(digitos) == 9 and digitos.startswith('9'):
        digitos = '56' + digitos
    return digitos if len(digitos) == 11 and digitos.startswith('569') else ''


def movil_de(provider):
    return numero_movil(provider.whatsapp_number) or numero_movil(provider.phone)


def link_reclamo(provider):
    """Al registro y, apenas crea la cuenta, a reclamar SU ficha. No al login:
    quien recibe la invitación todavía no tiene cuenta (lección del 15-11)."""
    destino = reverse('accounts:claim_profile', args=[provider.slug])
    return f"{settings.SITE_URL.rstrip('/')}{reverse('accounts:register')}?{urlencode({'next': destino})}"


def mensaje(provider):
    comuna = provider.commune.name if provider.commune_id else 'tu comuna'
    return (
        f'Hola, cómo estás? Soy Diego, de ServiPlace, un directorio gratis de profesionales por comuna. '
        f'Tenemos a {provider.business_name} guardado desde Google Maps, pero no lo mostramos sin tu permiso.\n\n'
        f'Si quieres que te escriban clientes de {comuna}, activa tu ficha gratis acá: {link_reclamo(provider)}\n'
        f'No cobramos comisión: el cliente te escribe directo a tu WhatsApp.\n\n'
        f'Si prefieres que borremos tus datos, me avisas y listo.'
    )


def url_whatsapp(provider):
    numero = movil_de(provider)
    return f'https://wa.me/{numero}?{urlencode({"text": mensaje(provider)})}' if numero else ''


def url_app(provider):
    """Modo ráfaga (29-12-2026): abre el chat en la app de WhatsApp del computador
    con el mensaje escrito. WhatsApp Web abre una pestaña nueva por cada uno y se
    queja de "abierto en otra ventana"; la app reutiliza la misma ventana.
    Espacios como %20: la app no traduce el '+' a espacio."""
    numero = movil_de(provider)
    return (f'whatsapp://send?{urlencode({"phone": numero, "text": mensaje(provider)}, quote_via=quote)}'
            if numero else '')


def url_web(provider):
    """Respaldo del modo ráfaga si el computador no tiene la app de WhatsApp."""
    numero = movil_de(provider)
    return (f'https://web.whatsapp.com/send?{urlencode({"phone": numero, "text": mensaje(provider)}, quote_via=quote)}'
            if numero else '')


def demanda_por_rubro(dias=30):
    """Cuántas búsquedas tuvo cada rubro: primero se invita a los rubros que la gente busca."""
    desde = timezone.now() - timedelta(days=dias)
    filas = (LeadEvent.objects.filter(event_type=LeadEvent.SEARCH, created_at__gte=desde)
             .exclude(category_slug='').values('category_slug').annotate(n=Count('id')))
    return {f['category_slug']: f['n'] for f in filas}


def por_invitar():
    return (Provider.objects.filter(is_active=True, owner__isnull=True, invitado_a_reclamar_en__isnull=True,
                                    no_contactar=False)
            .select_related('category', 'commune'))


def candidatos(categoria='', comuna=''):
    """Los que se pueden invitar hoy, los rubros más buscados primero.
    Devuelve (lista, cuántos quedaron fuera por no tener celular)."""
    qs = por_invitar()
    if categoria:
        qs = qs.filter(category__slug=categoria)
    if comuna:
        qs = qs.filter(commune__slug=comuna)
    demanda = demanda_por_rubro()
    lista, sin_movil = [], 0
    for p in qs:
        if not movil_de(p):
            sin_movil += 1
            continue
        lista.append(p)
    lista.sort(key=lambda p: (-demanda.get(p.category.slug if p.category_id else '', 0), p.business_name.lower()))
    for p in lista:
        p.busquedas = demanda.get(p.category.slug if p.category_id else '', 0)
    return lista, sin_movil


def invitados_hoy():
    hoy = timezone.localdate()
    return Provider.objects.filter(invitado_a_reclamar_en__date=hoy).count()
