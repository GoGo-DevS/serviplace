"""Destacar una ficha con un plan pagado (21-12-2026). Mismo diseño que MIRALO.

- El profesional elige un plan y queda una compra PENDIENTE. La ficha no se
  destaca por eso.
- Se destaca solo cuando Diego confirma el pago en /cuenta/comprobaciones/
  (transferencia). Mercado Pago, cuando llegue, llamará a la misma confirmar_pago.
- Lo destacado y vigente sale primero en los listados (ProviderQuerySet.por_confianza)
  y deja de subir solo al vencer.
"""
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import CompraDestacado, PlanDestacado
from .resenas import _mi_ficha


def _wa_serviplace(compra):
    numero = ''.join(c for c in settings.DEFAULT_CONTACT_WHATSAPP if c.isdigit())
    if not numero:
        return ''
    monto = f'{compra.monto:,}'.replace(',', '.')
    texto = (f'Hola, cómo estás? Elegí el plan {compra.nombre_plan} (${monto}) para destacar '
             f'mi ficha {compra.provider.business_name}. Cómo hago el pago?')
    return f'https://wa.me/{numero}?text={quote(texto)}'


@login_required
def destacar(request, slug):
    provider = _mi_ficha(request, slug)
    if request.method == 'POST':
        if request.POST.get('accion') == 'cancelar':
            pendiente = provider.compras_destacado.filter(estado=CompraDestacado.PENDIENTE).first()
            if pendiente:
                pendiente.cancelar()
                messages.success(request, 'Cancelaste el destacado. No se cobró nada.')
            return redirect('accounts:destacar', slug=provider.slug)
        elegido = request.POST.get('plan', '')
        plan = PlanDestacado.objects.filter(pk=elegido, activo=True).first() if elegido.isdigit() else None
        if plan is None:
            messages.error(request, 'Elige uno de los planes.')
        else:
            try:
                CompraDestacado.elegir(provider, plan)
            except ValidationError as e:
                messages.error(request, e.messages[0])
        return redirect('accounts:destacar', slug=provider.slug)
    pendiente = provider.compras_destacado.filter(estado=CompraDestacado.PENDIENTE).first()
    return render(request, 'accounts/destacar.html', {
        'provider': provider,
        'planes': [p for p in PlanDestacado.objects.filter(activo=True) if p.precio],
        'pendiente': pendiente,
        'wa_pago': _wa_serviplace(pendiente) if pendiente else '',
        'page_title': 'Destaca tu ficha | ServiPlace',
        'robots': 'noindex',
    })


def confirmar_desde_comprobaciones(request):
    """Lo llama /cuenta/comprobaciones/ (solo staff): pago recibido o cancelar."""
    pk = request.POST.get('compra') or ''
    compra = CompraDestacado.objects.select_related('provider').filter(pk=pk).first() if pk.isdigit() else None
    if compra is None:
        messages.error(request, 'No encontré esa compra.')
        return
    try:
        if request.POST.get('accion') == 'destacado_cancelar':
            compra.cancelar()
            messages.success(request, f'Compra cancelada: {compra.provider.business_name}.')
            return
        # Sin referencia: la única es para el número de pago de Mercado Pago, y
        # dos transferencias con la misma nota chocarían.
        if compra.confirmar_pago(CompraDestacado.MANUAL, usuario=request.user):
            compra.provider.refresh_from_db()
            messages.success(request, f'Pago confirmado: {compra.provider.business_name} destacado hasta el '
                                      f'{timezone.localtime(compra.provider.destacado_hasta):%d-%m-%Y}.')
        else:
            messages.info(request, 'Ese pago ya estaba confirmado: no se sumaron días.')
    except ValidationError as e:
        messages.error(request, e.messages[0])
