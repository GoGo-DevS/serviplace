"""Reseñas de clientes (21-12-2026, pedido de Diego: "que cada persona que
adquiere un servicio en ServiPlace pueda dejar reseñas").

- Solo con el link personal que el profesional le manda a su cliente desde su
  panel. Cada link sirve UNA vez: lleva un nonce que queda guardado en la reseña
  (único en la base). Un formulario abierto en la ficha atraería reseñas de la
  competencia.
- Nada se publica sin que Diego la apruebe en /cuenta/comprobaciones/.
- El profesional responde una vez (puede editarla).
- El promedio y el total quedan guardados en la ficha (Provider.recalcular_resenas):
  el listado no hace una consulta por tarjeta.
"""
import secrets
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from core.antispam import ip_cliente

from .models import Provider, Resena

SAL = 'resena-de-cliente'


def link_para(provider):
    """Un link nuevo cada vez: el que ya se usó no sirve para otra reseña."""
    token = signing.Signer(salt=SAL).sign(f'{provider.pk}.{secrets.token_hex(8)}')
    return settings.SITE_URL + reverse('directory:dejar_resena', args=[token])


def de_token(token):
    try:
        pk, nonce = signing.Signer(salt=SAL).unsign(token).split('.')
        return int(pk), nonce
    except (signing.BadSignature, ValueError):
        return None


def texto_para_cliente(provider, link):
    return (f'Hola, cómo estás? Gracias por confiar en mí. Me ayudarías mucho dejando una reseña '
            f'de {provider.business_name} en ServiPlace, toma un minuto: {link}')


class ResenaForm(forms.ModelForm):
    contrato = forms.BooleanField(label='Contraté este servicio', required=True)

    class Meta:
        model = Resena
        fields = ['autor', 'estrellas', 'texto']
        labels = {'autor': 'Tu nombre', 'estrellas': 'Cuántas estrellas le das', 'texto': 'Cuéntanos cómo te fue'}
        widgets = {
            'estrellas': forms.RadioSelect(choices=[(n, f'{n}') for n in range(5, 0, -1)]),
            'texto': forms.Textarea(attrs={'rows': 4, 'maxlength': 1000}),
            'autor': forms.TextInput(attrs={'autocomplete': 'name', 'maxlength': 60}),
        }

    def clean_texto(self):
        texto = self.cleaned_data['texto'].strip()
        if len(texto) < 10:
            raise forms.ValidationError('Escribe al menos una frase sobre el trabajo.')
        return texto


@never_cache
def dejar_resena(request, token):
    datos = de_token(token)
    provider = get_object_or_404(Provider.objects.publicos(), pk=datos[0]) if datos else None
    if provider is None:
        return render(request, 'directory/resena_form.html', {'invalido': True, 'robots': 'noindex'}, status=404)
    contexto = {'provider': provider, 'robots': 'noindex', 'page_title': f'Reseña para {provider.business_name} | ServiPlace'}
    if Resena.objects.filter(nonce=datos[1]).exists():
        return render(request, 'directory/resena_form.html', {**contexto, 'usado': True})
    if request.user.is_authenticated and request.user.pk == provider.owner_id:
        return render(request, 'directory/resena_form.html', {**contexto, 'propia': True})
    form = ResenaForm(request.POST or None)
    if request.method == 'POST':
        ip = ip_cliente(request)
        if ip and Resena.objects.filter(created_ip=ip, creada_en__gte=timezone.now() - timezone.timedelta(hours=1)).count() >= 10:
            form.add_error(None, 'Demasiados intentos seguidos. Prueba en un rato.')
        elif form.is_valid():
            resena = form.save(commit=False)
            resena.provider, resena.nonce, resena.created_ip = provider, datos[1], ip
            resena.save()
            return render(request, 'directory/resena_form.html', {**contexto, 'enviada': True})
    return render(request, 'directory/resena_form.html', {**contexto, 'form': form})


def _mi_ficha(request, slug):
    duenio = {} if request.user.is_staff else {'owner': request.user}
    return get_object_or_404(Provider, slug=slug, **duenio)


@login_required
def mis_resenas(request, slug):
    provider = _mi_ficha(request, slug)
    if request.method == 'POST':
        resena = get_object_or_404(Resena, pk=request.POST.get('resena') or 0, provider=provider,
                                   estado=Resena.PUBLICADA)
        resena.respuesta = (request.POST.get('respuesta') or '').strip()[:600]
        resena.respondida_en = timezone.now() if resena.respuesta else None
        resena.save()
        messages.success(request, 'Respuesta guardada.' if resena.respuesta else 'Respuesta borrada.')
        return redirect('accounts:mis_resenas', slug=provider.slug)
    link = link_para(provider)
    return render(request, 'accounts/mis_resenas.html', {
        'provider': provider,
        'link': link,
        'wa_url': 'https://wa.me/?text=' + quote(texto_para_cliente(provider, link)),
        'publicadas': provider.resenas.filter(estado=Resena.PUBLICADA),
        'por_revisar': provider.resenas.filter(estado=Resena.PENDIENTE).count(),
        'page_title': 'Tus reseñas | ServiPlace',
        'robots': 'noindex',
    })


def moderar(request):
    """Lo llama /cuenta/comprobaciones/ (solo staff)."""
    resena = Resena.objects.filter(pk=request.POST.get('resena') or 0, estado=Resena.PENDIENTE).first() \
        if (request.POST.get('resena') or '').isdigit() else None
    if resena is None:
        messages.error(request, 'Esa reseña ya no está por revisar.')
        return
    resena.estado = Resena.PUBLICADA if request.POST.get('accion') == 'resena_publicar' else Resena.RECHAZADA
    resena.save()
    messages.success(request, f'Reseña {"publicada" if resena.estado == Resena.PUBLICADA else "rechazada"}: '
                              f'{resena.provider.business_name}.')
