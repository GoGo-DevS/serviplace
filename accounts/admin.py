from django.contrib import admin

from .models import ResumenSemanal, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'whatsapp', 'como_supo', 'correo_semanal', 'referral_code', 'referred_by', 'created_at']
    list_filter = ['como_supo', 'correo_semanal']
    search_fields = ['user__username', 'user__email', 'referral_code']
    raw_id_fields = ['user', 'referred_by']


@admin.register(ResumenSemanal)
class ResumenSemanalAdmin(admin.ModelAdmin):
    """Lo que salió cada lunes (accounts/correo_semanal.py). Se lee, no se edita."""
    list_display = ['semana', 'user', 'tipo', 'visitas', 'clics', 'intentos', 'enviado_en', 'error']
    list_filter = ['tipo', 'semana']
    search_fields = ['user__username', 'user__email']
    readonly_fields = [f.name for f in ResumenSemanal._meta.fields]

    def has_add_permission(self, request):
        return False
