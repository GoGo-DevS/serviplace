"""Aprobar el reclamo de un perfil (lo usan el admin y /cuenta/invitar/, 28-12-2026).

Reclamar no asigna el perfil al instante: cualquiera podría quedarse con el
teléfono de un negocio real. Se aprueba después de confirmar por el WhatsApp
del perfil que quien reclama es el dueño.
"""
from django.utils import timezone

from .models import Provider, ProviderReport


def aprobar(reporte, usuario):
    """Pasa el perfil a quien lo reclamó. Devuelve False si no correspondía:
    no es un reclamo, ya estaba resuelto o el perfil ya tiene dueño."""
    perfil = reporte.provider
    if (reporte.kind != ProviderReport.CLAIM or reporte.claimant_id is None
            or reporte.resolved_at or perfil.owner_id):
        return False
    perfil.owner = reporte.claimant
    perfil.claimed_at = timezone.now()
    perfil.data_status = Provider.AUTHORIZED
    perfil.save(update_fields=['owner', 'claimed_at', 'data_status', 'updated_at'])
    reporte.resolved_at = timezone.now()
    reporte.resolution_note = f'Reclamo aprobado por {usuario.username}.'
    reporte.save(update_fields=['resolved_at', 'resolution_note'])
    return True
