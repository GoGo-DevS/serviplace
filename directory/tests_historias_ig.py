"""Historias automáticas en el Instagram de ServiPlace (09-12-2026).

Ninguna prueba llama a Instagram: `_llamar` se reemplaza por un doble que
anota cada llamada y responde como la API. Lo que se comprueba:
- solo se publica con la casilla marcada, el WhatsApp confirmado e Instagram conectado;
- con usuario de Instagram va la mención; si Instagram la rechaza, sale sin ella;
- se da por publicada SOLO con el id que devuelve Instagram al publicar;
- una ficha nunca se publica dos veces y los reintentos automáticos tienen tope;
- confirmar el WhatsApp en comprobaciones la publica; sin la casilla, no llama a Instagram;
- el token renovado se usa, y se descarta si Diego pega uno nuevo en la variable;
- un token de Facebook (EAA…) va a graph.facebook.com y no se renueva; uno de
  Instagram (IGAA…) va a graph.instagram.com;
- con video: sale el MP4 con música; si no se arma o Instagram lo rechaza antes
  de publicarlo, sale la imagen; si falla AL publicar, no se prueba otra vez;
- la versión de la API lleva el @ escrito, y nunca un texto que venga en la URL;
- en producción se publica en un hilo aparte y comprobaciones lo avisa.
"""
import json
import shutil
import tempfile
import time
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.antispam import HONEYPOT_FIELD, TIMESTAMP_FIELD
from directory import historia_video, instagram
from directory.models import Category, Commune, CredencialInstagram, HistoriaInstagram, Provider, Region

User = get_user_model()
CONECTADO = {'IG_USER_ID': '1784', 'IG_ACCESS_TOKEN': 'IGAA-token-de-la-variable', 'SITE_URL': 'https://serviplace.cl',
             'IG_HISTORIA_VIDEO': False, 'IG_PUBLICAR_EN_HILO': False}


class RespuestaFalsa:
    def __init__(self, datos):
        self.datos = datos

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self.datos).encode()


class UrlopenFalso:
    """Reemplaza urlopen: anota cada URL pedida y responde como la API."""

    def __init__(self):
        self.urls = []
        self.cuerpos = []

    def __call__(self, peticion, timeout=None):
        url = peticion.full_url
        self.urls.append(url)
        self.cuerpos.append((peticion.data or b'').decode())
        ruta = url.split('?')[0]
        if ruta.endswith('/refresh_access_token'):
            return RespuestaFalsa({'access_token': 'IGAA-renovado', 'expires_in': 5184000})
        if ruta.endswith('/media_publish'):
            return RespuestaFalsa({'id': 'historia-99'})
        if ruta.endswith('/media'):
            return RespuestaFalsa({'id': 'contenedor-1'})
        if ruta.endswith('/contenedor-1'):
            return RespuestaFalsa({'status_code': 'FINISHED'})
        raise AssertionError(f'URL inesperada: {ruta}')


class InstagramFalso:
    """Responde como la API de Instagram y anota (método, ruta, datos)."""

    def __init__(self, falla_mencion=False, falla_publicar=False, publica_sin_id=False, rechaza_video=False,
                 publicar_se_corta=False, estado_tras_publicar='FINISHED'):
        self.llamadas = []
        self.timeouts = []
        self.falla_mencion = falla_mencion
        self.falla_publicar = falla_publicar
        self.publica_sin_id = publica_sin_id
        self.rechaza_video = rechaza_video
        # media_publish sin respuesta (como Salón Amanda el 09-12) y lo que dice
        # el contenedor después; None = tampoco se puede preguntar.
        self.publicar_se_corta = publicar_se_corta
        self.estado_tras_publicar = estado_tras_publicar

    def __call__(self, metodo, ruta, datos, versionada=True, timeout=10):
        self.llamadas.append((metodo, ruta, dict(datos)))
        self.timeouts.append((ruta, timeout))
        if ruta == 'refresh_access_token':
            return {'access_token': 'token-renovado', 'expires_in': 5184000}
        if ruta.endswith('/media'):
            if self.falla_mencion and 'user_tags' in datos:
                raise instagram.ErrorInstagram('HTTP 400: The user cannot be tagged')
            if self.rechaza_video and 'video_url' in datos:
                raise instagram.ErrorInstagram('HTTP 400: The video format is not supported')
            return {'id': 'contenedor-1'}
        if ruta.endswith('/media_publish'):
            if self.publicar_se_corta:
                raise instagram.ErrorInstagram('Sin conexión con Instagram (TimeoutError)')
            if self.falla_publicar:
                raise instagram.ErrorInstagram('HTTP 500: An unknown error occurred')
            return {} if self.publica_sin_id else {'id': 'historia-99'}
        if ruta == 'contenedor-1':
            if not self.publicaciones():
                return {'status_code': 'FINISHED'}
            if self.estado_tras_publicar is None:
                raise instagram.ErrorInstagram('Sin conexión con Instagram (TimeoutError)')
            return {'status_code': self.estado_tras_publicar}
        raise AssertionError(f'llamada inesperada: {metodo} {ruta}')

    def rutas(self):
        return [r for _, r, _ in self.llamadas]

    def contenedores(self):
        return [d for _, r, d in self.llamadas if r.endswith('/media')]

    def publicaciones(self):
        return [d for _, r, d in self.llamadas if r.endswith('/media_publish')]


@override_settings(**CONECTADO)
class HistoriasInstagram(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.comuna = Commune.objects.create(region=region, name='San Bernardo', slug='san-bernardo', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.duenio = User.objects.create_user('carlos', password='clave-larga-de-verdad-99')
        self.provider = Provider.objects.create(
            owner=self.duenio, business_name='CHF Servicio Técnico', contact_name='Carlos',
            category=Category.objects.get(slug='soporte-computacional'), commune=self.comuna, sector='Centro',
            description='Soporte y redes.', short_description='Soporte computacional para pymes y hogares.',
            phone='+56 9 7186 0000', whatsapp_number='56971860000', instagram='chf.servicioti',
            historia_ig_autorizada=True, whatsapp_confirmado_en=timezone.now(),
        )
        # Una credencial ya renovada hace poco: estas pruebas no prueban la renovación.
        CredencialInstagram.objects.create(pk=1, token='token-vigente', renovado_en=timezone.now(),
                                           huella_env=instagram._huella(CONECTADO['IG_ACCESS_TOKEN']))

    def _publicar(self, falso=None, **kw):
        falso = falso or InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'):
            resultado = instagram.publicar_historia(Provider.objects.get(pk=self.provider.pk), **kw)
        return resultado, falso

    # --- Cuándo corresponde -----------------------------------------------------

    def test_publica_con_mencion_y_la_imagen_de_la_ficha(self):
        (historia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual(historia.media_id, 'historia-99')
        self.assertEqual(historia.con_mencion, 'chf.servicioti')
        datos = falso.contenedores()[0]
        self.assertEqual(datos['media_type'], 'STORIES')
        self.assertEqual(datos['access_token'], 'token-vigente')
        self.assertTrue(datos['image_url'].startswith(
            f'https://serviplace.cl/prestadores/{self.provider.slug}/historia.jpg?v='))
        self.assertEqual(json.loads(datos['user_tags'])[0]['username'], 'chf.servicioti')
        self.assertEqual(falso.rutas()[-1], '1784/media_publish')

    def test_sin_la_casilla_no_llama_a_instagram(self):
        Provider.objects.filter(pk=self.provider.pk).update(historia_ig_autorizada=False)
        (historia, ahora), falso = self._publicar()
        self.assertIsNone(historia)
        self.assertEqual(falso.llamadas, [])

    def test_sin_whatsapp_confirmado_no_llama_a_instagram(self):
        Provider.objects.filter(pk=self.provider.pk).update(whatsapp_confirmado_en=None)
        (historia, ahora), falso = self._publicar()
        self.assertIsNone(historia)
        self.assertEqual(falso.llamadas, [])

    @override_settings(IG_ACCESS_TOKEN='')
    def test_sin_instagram_conectado_no_hace_nada(self):
        (historia, ahora), falso = self._publicar()
        self.assertIsNone(historia)
        self.assertEqual(falso.llamadas, [])
        self.assertFalse(HistoriaInstagram.objects.exists())

    def test_sin_usuario_de_instagram_sale_sin_mencion(self):
        Provider.objects.filter(pk=self.provider.pk).update(instagram='')
        (historia, ahora), falso = self._publicar()
        self.assertTrue(historia.publicada)
        self.assertEqual(historia.con_mencion, '')
        self.assertNotIn('user_tags', falso.contenedores()[0])

    def test_si_rechaza_la_mencion_sale_sin_ella_y_queda_anotado(self):
        (historia, ahora), falso = self._publicar(InstagramFalso(falla_mencion=True))
        self.assertTrue(historia.publicada)
        self.assertEqual(historia.con_mencion, '')
        self.assertIn('Salió sin mención a @chf.servicioti', historia.error)
        self.assertEqual(len(falso.contenedores()), 2)

    # --- Evidencia, duplicados y reintentos --------------------------------------

    def test_sin_el_id_de_instagram_no_se_da_por_publicada(self):
        (historia, ahora), falso = self._publicar(InstagramFalso(falla_publicar=True))
        self.assertFalse(ahora)
        self.assertEqual(historia.media_id, '')
        self.assertIsNone(historia.publicada_en)
        self.assertEqual(historia.intentos, 1)
        self.assertIn('HTTP 500', historia.error)

    def test_respuesta_sin_id_no_cuenta_como_publicada(self):
        (historia, ahora), falso = self._publicar(InstagramFalso(publica_sin_id=True))
        self.assertFalse(ahora)
        self.assertFalse(historia.publicada)
        self.assertIn('no devolvió el id', historia.error)

    # --- Publicar sin respuesta (Salón Amanda, 09-12-2026) ----------------------

    def test_publicar_tiene_60_segundos_y_lo_demas_10(self):
        (historia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual([t for r, t in falso.timeouts if r.endswith('/media_publish')], [instagram.ESPERA_PUBLICAR])
        self.assertEqual(instagram.ESPERA_PUBLICAR, 60)
        self.assertEqual({t for r, t in falso.timeouts if not r.endswith('/media_publish')}, {10})

    def test_sin_respuesta_pero_el_contenedor_quedo_publicado_cuenta_como_publicada(self):
        (historia, ahora), falso = self._publicar(InstagramFalso(publicar_se_corta=True, estado_tras_publicar='PUBLISHED'))
        self.assertTrue(ahora)
        self.assertEqual(historia.media_id, 'contenedor:contenedor-1')
        self.assertIsNotNone(historia.publicada_en)
        self.assertIn('quedó publicada', historia.error)
        # Una sola publicación: no se reintentó nada.
        self.assertEqual(len(falso.contenedores()), 1)
        self.assertEqual(len(falso.publicaciones()), 1)
        # Y ya no sale en pendientes con el botón que la duplicaría.
        (historia, ahora), falso = self._publicar(forzar=True)
        self.assertEqual(falso.llamadas, [])

    def test_sin_respuesta_y_el_contenedor_no_salio_queda_el_error(self):
        (historia, ahora), falso = self._publicar(InstagramFalso(publicar_se_corta=True, estado_tras_publicar='FINISHED'))
        self.assertFalse(ahora)
        self.assertFalse(historia.publicada)
        self.assertIn('Sin conexión con Instagram', historia.error)
        self.assertEqual(len(falso.publicaciones()), 1)

    def test_sin_respuesta_y_sin_poder_preguntar_avisa_que_hay_que_revisar(self):
        (historia, ahora), falso = self._publicar(InstagramFalso(publicar_se_corta=True, estado_tras_publicar=None))
        self.assertFalse(ahora)
        self.assertFalse(historia.publicada)
        self.assertIn('revisa @serviplace.cl antes de reintentar', historia.error)

    def test_video_sin_respuesta_no_sube_ademas_la_imagen(self):
        # El video se publicó sin respuesta y el contenedor no dice nada: subir la
        # imagen encima podría dejar dos historias de la misma ficha.
        with self._con_video(), mock.patch.object(historia_video, 'ffmpeg', return_value='ffmpeg'), \
                mock.patch.object(historia_video, 'armar_mp4', return_value=b'mp4'):
            (historia, ahora), falso = self._publicar(InstagramFalso(publicar_se_corta=True, estado_tras_publicar=None))
        self.assertFalse(ahora)
        self.assertEqual(len(falso.contenedores()), 1)
        self.assertIn('video_url', falso.contenedores()[0])

    def test_admin_marca_como_publicada_la_que_ya_esta_en_instagram(self):
        self._publicar(InstagramFalso(publicar_se_corta=True, estado_tras_publicar=None))
        otra_duenia = User.objects.create_user('ana', password='clave-larga-de-verdad-99')
        otra = Provider.objects.create(
            owner=otra_duenia, business_name='Otra Ficha', contact_name='Ana',
            category=self.provider.category, commune=self.comuna, sector='Centro',
            description='Otra.', short_description='Otra ficha publicada de verdad por la API.',
            phone='+56 9 7186 0001', whatsapp_number='56971860001',
            historia_ig_autorizada=True, whatsapp_confirmado_en=timezone.now(),
        )
        publicada = HistoriaInstagram.objects.create(provider=otra, media_id='historia-1', intentos=1,
                                                     publicada_en=timezone.now() - timezone.timedelta(days=1))
        fallida = HistoriaInstagram.objects.get(provider=self.provider)
        admin_user = User.objects.create_superuser('jefe', password='clave-larga-de-verdad-99')
        self.client.force_login(admin_user)
        r = self.client.post(reverse('admin:directory_historiainstagram_changelist'), {
            'action': 'marcar_publicada', '_selected_action': [fallida.pk, publicada.pk]})
        self.assertEqual(r.status_code, 302)
        fallida.refresh_from_db()
        self.assertTrue(fallida.publicada)
        self.assertEqual(fallida.media_id, 'marcada-a-mano')
        self.assertEqual(fallida.con_mencion, 'chf.servicioti')
        # La que ya tenía el id de Instagram no se toca.
        anterior = publicada.publicada_en
        publicada.refresh_from_db()
        self.assertEqual(publicada.media_id, 'historia-1')
        self.assertEqual(publicada.publicada_en, anterior)
        # Y el botón ya no la vuelve a publicar.
        (historia, ahora), falso = self._publicar(forzar=True)
        self.assertEqual(falso.llamadas, [])

    def test_nunca_publica_dos_veces_la_misma_ficha(self):
        self._publicar()
        (historia, ahora), falso = self._publicar(forzar=True)
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        self.assertEqual(HistoriaInstagram.objects.count(), 1)

    def test_los_reintentos_automaticos_tienen_tope_y_el_boton_los_salta(self):
        for _ in range(HistoriaInstagram.MAX_INTENTOS):
            self._publicar(InstagramFalso(falla_publicar=True))
        (historia, ahora), falso = self._publicar()
        self.assertEqual(falso.llamadas, [])
        self.assertEqual(historia.intentos, HistoriaInstagram.MAX_INTENTOS)
        (historia, ahora), falso = self._publicar(forzar=True)
        self.assertTrue(ahora)

    # --- Token -------------------------------------------------------------------

    def test_token_viejo_se_renueva_y_se_guarda(self):
        CredencialInstagram.objects.filter(pk=1).update(renovado_en=timezone.now() - timezone.timedelta(days=30))
        (historia, ahora), falso = self._publicar()
        self.assertEqual(falso.rutas()[0], 'refresh_access_token')
        self.assertEqual(falso.contenedores()[0]['access_token'], 'token-renovado')
        self.assertEqual(CredencialInstagram.objects.get(pk=1).token, 'token-renovado')

    @override_settings(IG_ACCESS_TOKEN='IGAA-token-nuevo-pegado-por-diego')
    def test_token_nuevo_en_la_variable_descarta_el_guardado(self):
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso):
            token = instagram.renovar_token_si_toca()
        # Partió del token nuevo de la variable (no del guardado) y lo renovó.
        self.assertEqual(falso.llamadas[0][2]['access_token'], 'IGAA-token-nuevo-pegado-por-diego')
        self.assertEqual(token, 'token-renovado')

    def _publicar_por_urlopen(self):
        falso = UrlopenFalso()
        with mock.patch.object(instagram, 'urlopen', falso), mock.patch.object(time, 'sleep'):
            historia, ahora = instagram.publicar_historia(Provider.objects.get(pk=self.provider.pk))
        return historia, ahora, falso

    @override_settings(IG_ACCESS_TOKEN='EAA-token-de-usuario-del-sistema')
    def test_token_de_facebook_publica_por_graph_facebook_y_no_se_renueva(self):
        # El que entrega hoy la app "ServiPlace Historias" (inicio de sesión unificado).
        CredencialInstagram.objects.filter(pk=1).update(renovado_en=timezone.now() - timezone.timedelta(days=30))
        historia, ahora, falso = self._publicar_por_urlopen()
        self.assertTrue(ahora)
        self.assertEqual(historia.media_id, 'historia-99')
        self.assertTrue(falso.urls)
        for url in falso.urls:
            self.assertTrue(url.startswith('https://graph.facebook.com/v23.0/'), url)
            self.assertNotIn('refresh_access_token', url)
        # Publicó con el token de la variable tal cual (no hay renovado que usar).
        self.assertTrue(falso.urls[-1].endswith('/1784/media_publish'))
        self.assertIn('access_token=EAA-token-de-usuario-del-sistema', falso.cuerpos[-1])

    def test_token_de_instagram_publica_por_graph_instagram(self):
        historia, ahora, falso = self._publicar_por_urlopen()
        self.assertTrue(ahora)
        for url in falso.urls:
            self.assertTrue(url.startswith('https://graph.instagram.com/v23.0/'), url)

    # --- Comprobaciones y formulario ---------------------------------------------

    def _staff(self):
        self.client.force_login(User.objects.create_user('diego', password='clave-larga-de-verdad-99', is_staff=True))

    def test_confirmar_whatsapp_publica_la_historia(self):
        Provider.objects.filter(pk=self.provider.pk).update(whatsapp_confirmado_en=None)
        self._staff()
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'):
            r = self.client.post(reverse('accounts:comprobaciones'),
                                 {'perfil': self.provider.pk, 'sello': 'whatsapp'}, follow=True)
        self.assertContains(r, 'Historia publicada en Instagram, con @chf.servicioti')
        self.assertTrue(HistoriaInstagram.objects.get().publicada)

    def test_confirmar_whatsapp_sin_casilla_no_llama_a_instagram(self):
        Provider.objects.filter(pk=self.provider.pk).update(whatsapp_confirmado_en=None, historia_ig_autorizada=False)
        self._staff()
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso):
            self.client.post(reverse('accounts:comprobaciones'), {'perfil': self.provider.pk, 'sello': 'whatsapp'})
        self.assertEqual(falso.llamadas, [])
        self.assertTrue(Provider.objects.get(pk=self.provider.pk).whatsapp_confirmado)

    def test_comprobaciones_lista_las_pendientes_y_no_las_publicadas(self):
        self._staff()
        url = reverse('accounts:comprobaciones')
        self.assertContains(self.client.get(url), 'name="accion" value="historia"')
        self._publicar()
        self.assertNotContains(self.client.get(url), 'name="accion" value="historia"')

    def test_la_casilla_viene_desmarcada_y_se_guarda_si_la_marca(self):
        usuario = User.objects.create_user('pedro', password='clave-larga-de-verdad-99')
        self.client.force_login(usuario)
        html = self.client.get(reverse('accounts:provider_create')).content.decode()
        self.assertIn('name="historia_ig_autorizada"', html)
        self.assertNotIn('name="historia_ig_autorizada" checked', html)
        datos = {
            'business_name': 'Pedro Soto Soporte', 'contact_name': 'Pedro Soto',
            'category': Category.objects.get(slug='soporte-computacional').pk, 'commune': self.comuna.pk,
            'sector': 'Centro', 'short_description': 'Soporte computacional a domicilio.',
            'description': 'Formateo, redes y respaldos para hogares y pymes.',
            'phone': '+56 9 1111 2222', 'whatsapp_number': '+56 9 1111 2222',
            'instagram': '@pedro.soporte', 'historia_ig_autorizada': 'on',
            TIMESTAMP_FIELD: signing.dumps(int(time.time()) - 60, salt='antispam'), HONEYPOT_FIELD: '',
        }
        self.client.post(reverse('accounts:provider_create'), datos)
        self.assertTrue(Provider.objects.get(business_name='Pedro Soto Soporte').historia_ig_autorizada)

    # --- Video con música ----------------------------------------------------------

    def _con_video(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        return override_settings(IG_HISTORIA_VIDEO=True, MEDIA_ROOT=carpeta, MEDIA_URL='/media/')

    def test_con_video_publica_el_mp4_con_musica_y_la_mencion_escrita(self):
        armados = []

        def armar(jpeg, pista):
            armados.append((jpeg, pista))
            return b'mp4-de-prueba'
        with self._con_video(), mock.patch.object(historia_video, 'ffmpeg', return_value='ffmpeg'), \
                mock.patch.object(historia_video, 'armar_mp4', armar):
            (historia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        datos = falso.contenedores()[0]
        self.assertNotIn('image_url', datos)
        self.assertEqual(datos['media_type'], 'STORIES')
        self.assertTrue(datos['video_url'].startswith(f'https://serviplace.cl/media/historias-video/{self.provider.slug}-'))
        self.assertTrue(datos['video_url'].endswith('.mp4'))
        self.assertEqual(json.loads(datos['user_tags'])[0]['username'], 'chf.servicioti')
        jpeg, pista = armados[0]
        self.assertTrue(jpeg.startswith(b'\xff\xd8'))           # le pasó la imagen de la ficha
        self.assertTrue(pista.exists() and pista.suffix == '.m4a')
        self.assertIn(pista.stem, datos['video_url'])
        self.assertEqual(historia.error, '')

    def test_si_el_video_no_se_arma_sale_la_imagen(self):
        with self._con_video(), mock.patch.object(historia_video, 'ffmpeg', return_value='ffmpeg'), \
                mock.patch.object(historia_video, 'armar_mp4', side_effect=historia_video.ErrorVideo('ffmpeg falló')):
            (historia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual(len(falso.contenedores()), 1)
        self.assertIn('image_url', falso.contenedores()[0])
        self.assertIn('Salió en imagen, sin música', historia.error)

    def test_si_instagram_rechaza_el_video_sale_la_imagen(self):
        with self._con_video(), mock.patch.object(historia_video, 'ffmpeg', return_value='ffmpeg'), \
                mock.patch.object(historia_video, 'armar_mp4', return_value=b'mp4'):
            (historia, ahora), falso = self._publicar(InstagramFalso(rechaza_video=True))
        self.assertTrue(ahora)
        tipos = ['video_url' in d for d in falso.contenedores()]
        self.assertEqual(tipos, [True, True, False])             # video con y sin mención, después la imagen
        self.assertEqual(len(falso.publicaciones()), 1)
        self.assertIn('no aceptó el video', historia.error)
        # Lo rechazado era el video, no la mención: la imagen sale con el @.
        self.assertIn('user_tags', falso.contenedores()[-1])
        self.assertEqual(historia.con_mencion, 'chf.servicioti')
        self.assertNotIn('sin mención', historia.error)

    def test_si_falla_al_publicar_el_video_no_prueba_con_la_imagen(self):
        # Pudo haber quedado publicado: probar con la imagen arriesgaría subir dos historias.
        with self._con_video(), mock.patch.object(historia_video, 'ffmpeg', return_value='ffmpeg'), \
                mock.patch.object(historia_video, 'armar_mp4', return_value=b'mp4'):
            (historia, ahora), falso = self._publicar(InstagramFalso(falla_publicar=True))
        self.assertFalse(ahora)
        self.assertEqual(len(falso.contenedores()), 1)
        self.assertEqual(len(falso.publicaciones()), 1)
        self.assertIn('HTTP 500', historia.error)

    def test_el_video_ya_armado_se_reutiliza(self):
        with self._con_video(), mock.patch.object(historia_video, 'armar_mp4', return_value=b'mp4') as armar:
            primera = historia_video.subir(self.provider, b'jpeg')
            segunda = historia_video.subir(self.provider, b'jpeg')
        self.assertEqual(primera, segunda)
        self.assertEqual(armar.call_count, 1)

    def test_sin_ffmpeg_no_intenta_el_video(self):
        with self._con_video(), mock.patch.object(historia_video, 'ffmpeg', return_value=None), \
                mock.patch.object(historia_video, 'armar_mp4') as armar:
            (historia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        armar.assert_not_called()
        self.assertIn('image_url', falso.contenedores()[0])
        self.assertEqual(historia.error, '')

    # --- Mención escrita en la imagen ----------------------------------------------

    def _imagen(self, consulta=''):
        r = self.client.get(reverse('directory:historia', args=[self.provider.slug]) + consulta)
        self.assertEqual(r.status_code, 200)
        return r.content

    def test_la_version_de_la_api_lleva_el_arroba_escrito(self):
        self.assertNotEqual(self._imagen('?mencion=1'), self._imagen())
        (historia, ahora), falso = self._publicar()
        self.assertIn('&mencion=1', falso.contenedores()[0]['image_url'])

    def test_la_url_no_puede_escribir_otro_texto(self):
        normal = self._imagen()
        self.assertEqual(self._imagen('?mencion=hackeado'), normal)
        Provider.objects.filter(pk=self.provider.pk).update(instagram='no valido!')
        self.assertEqual(Provider.objects.get(pk=self.provider.pk).usuario_instagram, '')
        self.assertEqual(self._imagen('?mencion=1'), self._imagen())

    # --- En segundo plano ----------------------------------------------------------

    @override_settings(IG_PUBLICAR_EN_HILO=True)
    def test_en_produccion_confirmar_whatsapp_publica_en_segundo_plano(self):
        Provider.objects.filter(pk=self.provider.pk).update(whatsapp_confirmado_en=None)
        self._staff()
        with mock.patch.object(instagram, 'publicar_en_segundo_plano') as lanzar:
            r = self.client.post(reverse('accounts:comprobaciones'),
                                 {'perfil': self.provider.pk, 'sello': 'whatsapp'}, follow=True)
        lanzar.assert_called_once_with(self.provider.pk, forzar=False)
        self.assertContains(r, 'Publicando la historia de CHF Servicio Técnico')

    @override_settings(IG_PUBLICAR_EN_HILO=True)
    def test_en_segundo_plano_sin_casilla_no_lanza_nada(self):
        Provider.objects.filter(pk=self.provider.pk).update(whatsapp_confirmado_en=None, historia_ig_autorizada=False)
        self._staff()
        with mock.patch.object(instagram, 'publicar_en_segundo_plano') as lanzar:
            self.client.post(reverse('accounts:comprobaciones'), {'perfil': self.provider.pk, 'sello': 'whatsapp'})
        lanzar.assert_not_called()

    def test_el_hilo_publica_la_historia_de_esa_ficha(self):
        class HiloInmediato:
            def __init__(self, target, **kw):
                self.target = target

            def start(self):
                self.target()
        falso = InstagramFalso()
        with mock.patch.object(instagram.threading, 'Thread', HiloInmediato), \
                mock.patch.object(instagram, 'close_old_connections'), \
                mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'):
            instagram.publicar_en_segundo_plano(self.provider.pk, forzar=True)
        self.assertTrue(HistoriaInstagram.objects.get(provider=self.provider).publicada)
