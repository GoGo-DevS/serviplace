"""Programa de referidos (28-12-2026).

El panel decía "gana visibilidad cuando alguien se registre con tu código" y
no daba nada. Desde hoy: cuando un colega se registra con tu enlace, publica su
ficha y Diego confirma su WhatsApp, tus fichas públicas suman DIAS_POR_REFERIDO
días de destacado: primeras en los listados y, si tienen foto, en el inicio.

El premio se da al confirmar el WhatsApp de la invitada, no al registrarse:
confirmar exige un número real que Diego vio escribir, así que crear cuentas
de mentira no regala destacado. Uno por invitado, aunque tenga varias fichas o
se le confirme el WhatsApp dos veces (UserProfile.premio_referido_en).
"""
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from directory.models import Provider

from .models import UserProfile

DIAS_POR_REFERIDO = 7


def url_referido(profile):
    """El enlace que comparte el profesional: la página que explica qué gana
    quien publica, con el código para que el registro lo recuerde."""
    return f"{settings.SITE_URL.rstrip('/')}{reverse('core:para_profesionales')}?ref={profile.referral_code}"


def premiar(provider):
    """Llamar cuando se confirma el WhatsApp de `provider`. Si su dueño llegó con
    el enlace de alguien, ese alguien gana los días. Devuelve (quien_invito,
    fichas_premiadas) o None si no correspondía."""
    if not provider.owner_id:
        return None
    invitado = UserProfile.objects.filter(user_id=provider.owner_id).select_related('referred_by').first()
    if not invitado or not invitado.referred_by_id or invitado.premio_referido_en:
        return None
    if invitado.referred_by_id == provider.owner_id:
        return None
    fichas = list(Provider.objects.publicos().filter(owner_id=invitado.referred_by_id))
    if not fichas:
        # Quien invitó todavía no tiene ficha pública: no hay a quién destacar.
        # No se marca, así el premio queda disponible si se vuelve a confirmar.
        return None
    # La marca va primero y condicionada: dos confirmaciones casi juntas no
    # pueden dar el premio dos veces.
    marcado = UserProfile.objects.filter(pk=invitado.pk, premio_referido_en__isnull=True).update(
        premio_referido_en=timezone.now())
    if not marcado:
        return None
    for ficha in fichas:
        # Un destacado de cortesía no tiene fecha: ponerle días lo haría vencer.
        if not ficha.destacado_de_cortesia:
            ficha.aplicar_destacado(DIAS_POR_REFERIDO)
    return invitado.referred_by, fichas


def resumen(user):
    """Lo que ve el profesional en su panel."""
    invitados = UserProfile.objects.filter(referred_by=user)
    premiados = invitados.filter(premio_referido_en__isnull=False).count()
    publicados = Provider.objects.publicos().filter(owner__profile__referred_by=user).values('owner').distinct().count()
    return {
        'registrados': invitados.count(),
        'publicados': publicados,
        'premiados': premiados,
        'dias_ganados': premiados * DIAS_POR_REFERIDO,
        'dias_por_referido': DIAS_POR_REFERIDO,
    }
