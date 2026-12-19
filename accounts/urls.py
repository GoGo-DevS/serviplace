from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('cuenta/registro/', views.register, name='register'),
    path('cuenta/login/', views.LoginThrottledView.as_view(), name='login'),
    path('cuenta/logout/', auth_views.LogoutView.as_view(next_page='core:home'), name='logout'),
    path('cuenta/dashboard/', views.dashboard, name='dashboard'),
    path('cuenta/comprobaciones/', views.comprobaciones, name='comprobaciones'),
    path('cuenta/historias/', views.historias, name='historias'),
    path('cuenta/correo-semanal/', views.correo_semanal_ensayo, name='correo_semanal'),
    path('cuenta/correo-semanal/preferencia/', views.correo_preferencia, name='correo_preferencia'),
    path('cuenta/correo-semanal/baja/<str:token>/', views.correo_baja, name='correo_baja'),
    path('cuenta/trabajo/<str:token>/<str:respuesta>/', views.trabajo_respuesta, name='trabajo_respuesta'),
    path('cuenta/publicar/', views.provider_create, name='provider_create'),
    path('cuenta/publicar/leer-cv/', views.leer_cv, name='leer_cv'),
    path('cuenta/mi-perfil/<slug:slug>/editar/', views.provider_edit, name='provider_edit'),
    path('prestadores/<slug:slug>/reclamar/', views.claim_profile, name='claim_profile'),
    path('perfil-verificado/', views.hazte_verificado, name='hazte_verificado'),
]
