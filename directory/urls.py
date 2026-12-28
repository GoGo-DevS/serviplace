from django.urls import path

from . import resenas, views

app_name = 'directory'

# URLs limpias por especialidad y comuna (18-10-2026). `en/<comuna>/` va antes
# que `<rubro>/<comuna>/`: si no, "en" se leería como una especialidad.
urlpatterns = [
    path('servicios/', views.provider_list, name='provider_list'),
    path('servicios/en/<slug:comuna>/', views.listado_comuna, name='listado_comuna'),
    path('servicios/<slug:rubro>/', views.listado_rubro, name='listado_rubro'),
    path('servicios/<slug:rubro>/<slug:comuna>/', views.listado_rubro_comuna, name='listado_rubro_comuna'),
    path('prestadores/<slug:slug>/', views.provider_detail, name='provider_detail'),
    path('prestadores/<slug:slug>/whatsapp/', views.whatsapp_redirect, name='whatsapp_redirect'),
    path('prestadores/<slug:slug>/historia.jpg', views.historia, name='historia'),
    path('historias/tip/<slug:slug>.jpg', views.historia_tip, name='historia_tip'),
    path('contenido/<slug:slug>/<int:n>.jpg', views.carrusel_lamina, name='carrusel_lamina'),
    path('historias/del-dia/<str:clave>/', views.historia_del_dia_reloj, name='historia_del_dia_reloj'),
    path('resena/<str:token>/', resenas.dejar_resena, name='dejar_resena'),
]
