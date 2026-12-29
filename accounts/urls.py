from django.contrib.auth import views as auth_views
from django.urls import path

from directory import destacar, resenas

from . import views

app_name = 'accounts'

urlpatterns = [
    path('cuenta/registro/', views.register, name='register'),
    path('cuenta/login/', views.LoginThrottledView.as_view(), name='login'),
    path('cuenta/clave/olvide/', views.ClaveOlvidada.as_view(), name='clave_olvide'),
    path('cuenta/clave/enviada/', auth_views.PasswordResetDoneView.as_view(
        template_name='accounts/clave_enviada.html',
        extra_context={'page_title': 'Revisa tu correo | ServiPlace', 'robots': 'noindex'}), name='clave_enviada'),
    path('cuenta/clave/nueva/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='accounts/clave_nueva.html', success_url='/cuenta/clave/lista/',
        extra_context={'page_title': 'Tu contraseña nueva | ServiPlace', 'robots': 'noindex'}), name='clave_nueva'),
    path('cuenta/clave/lista/', auth_views.PasswordResetCompleteView.as_view(
        template_name='accounts/clave_lista.html',
        extra_context={'page_title': 'Contraseña cambiada | ServiPlace', 'robots': 'noindex'}), name='clave_lista'),
    path('cuenta/logout/', auth_views.LogoutView.as_view(next_page='core:home'), name='logout'),
    path('cuenta/dashboard/', views.dashboard, name='dashboard'),
    path('cuenta/comprobaciones/', views.comprobaciones, name='comprobaciones'),
    path('cuenta/historias/', views.historias, name='historias'),
    path('cuenta/correo-semanal/', views.correo_semanal_ensayo, name='correo_semanal'),
    path('cuenta/invitar/', views.invitar_reclamar, name='invitar'),
    path('cuenta/invitar/rafaga/', views.invitar_rafaga, name='invitar_rafaga'),
    path('cuenta/correo-semanal/preferencia/', views.correo_preferencia, name='correo_preferencia'),
    path('cuenta/correo-semanal/baja/<str:token>/', views.correo_baja, name='correo_baja'),
    path('cuenta/trabajo/<str:token>/<str:respuesta>/', views.trabajo_respuesta, name='trabajo_respuesta'),
    path('cuenta/publicar/', views.provider_create, name='provider_create'),
    path('cuenta/publicar/leer-cv/', views.leer_cv, name='leer_cv'),
    path('cuenta/mi-perfil/<slug:slug>/editar/', views.provider_edit, name='provider_edit'),
    path('cuenta/mi-perfil/<slug:slug>/resenas/', resenas.mis_resenas, name='mis_resenas'),
    path('cuenta/mi-perfil/<slug:slug>/destacar/', destacar.destacar, name='destacar'),
    path('prestadores/<slug:slug>/reclamar/', views.claim_profile, name='claim_profile'),
    path('perfil-verificado/', views.hazte_verificado, name='hazte_verificado'),
]
