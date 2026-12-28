"""La historia del día (11-12-2026).

Diego: "la idea es que todos los días". Cada día sale una ficha en las
historias de @serviplace.cl, rotando entre las que marcaron la casilla. Lo que
se prueba aquí es lo que, si falla, se nota afuera:

- solo salen fichas que marcaron la casilla, con WhatsApp confirmado y públicas;
- cada uno de los cinco turnos (instagram.TURNOS) sale una vez aunque el reloj
  llame varias veces, y si no hay ficha sale un tip (27-12-2026);
- va primero la que lleva más tiempo sin salir, y ninguna se repite antes de
  DIAS_ENTRE_HISTORIAS;
- la URL del reloj no publica sin la clave ni fuera de horario.

Nunca se llama a Instagram: se reemplaza _llamar por InstagramFalso.
"""
import time
from datetime import date, datetime
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from directory import contenido, instagram, middleware
from directory.models import (Category, Commune, CredencialInstagram, HistoriaDiaria, HistoriaInstagram, Provider,
                              Region)
from directory.tests_historias_ig import CONECTADO, InstagramFalso

User = get_user_model()
HOY = date(2026, 12, 14)
MEDIODIA = timezone.make_aware(datetime(2026, 12, 14, 12, 0))


@override_settings(**CONECTADO)
class HistoriaDelDia(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.comuna = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.categoria = Category.objects.get(slug='soporte-computacional')
        CredencialInstagram.objects.create(pk=1, token='token-vigente', renovado_en=timezone.now(),
                                           huella_env=instagram._huella(CONECTADO['IG_ACCESS_TOKEN']))
        self.n = 0

    def _ficha(self, nombre, instagram_usuario='', casilla=True, confirmado=True, **kw):
        self.n += 1
        duenio = User.objects.create_user(f'duenio{self.n}', password='clave-larga-de-verdad-99')
        return Provider.objects.create(
            owner=duenio, business_name=nombre, contact_name='Contacto', category=self.categoria,
            commune=self.comuna, sector='Centro', description='Trabajo bien hecho.',
            short_description='Una ficha de prueba para la historia del día.',
            phone=f'+56 9 7186 00{self.n:02d}', whatsapp_number=f'5697186{self.n:04d}',
            instagram=instagram_usuario, historia_ig_autorizada=casilla,
            whatsapp_confirmado_en=timezone.now() if confirmado else None, **kw)

    def _ya_salio(self, provider, hace_dias):
        HistoriaDiaria.objects.create(fecha=HOY - timezone.timedelta(days=hace_dias), provider=provider,
                                      media_id=f'antes-{provider.pk}-{hace_dias}', intentos=1,
                                      publicada_en=MEDIODIA - timezone.timedelta(days=hace_dias))

    def _publicar(self, falso=None, ahora=MEDIODIA, **kw):
        falso = falso or InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=ahora):
            resultado = instagram.publicar_historia_del_dia(hoy=HOY, **kw)
        return resultado, falso

    # --- Quién sale ------------------------------------------------------------

    def test_sale_una_ficha_con_su_mencion(self):
        ficha = self._ficha('Gásfiter Juan', 'gasfiter.juan')
        (dia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual(dia.provider, ficha)
        self.assertEqual(dia.fecha, HOY)
        self.assertEqual(dia.media_id, 'historia-99')
        self.assertEqual(dia.con_mencion, 'gasfiter.juan')
        self.assertIn(f'/prestadores/{ficha.slug}/historia.jpg', falso.contenedores()[0]['image_url'])

    def test_solo_fichas_con_la_casilla_el_whatsapp_confirmado_y_publicas(self):
        self._ficha('Sin casilla', casilla=False)
        self._ficha('Sin WhatsApp confirmado', confirmado=False)
        self._ficha('Apagada', is_active=False)
        (dia, ahora), falso = self._publicar()
        # Ninguna puede salir: el turno saca un tip, nunca una de esas fichas.
        self.assertTrue(ahora)
        self.assertIsNone(dia.provider)
        self.assertEqual(dia.tip, contenido.TIPS[0]['slug'])
        self.assertTrue(all('/historias/tip/' in (d.get('image_url') or d.get('video_url') or '/historias/tip/')
                            for d in falso.contenedores()))
        buena = self._ficha('Con todo')
        HistoriaDiaria.objects.all().delete()
        (dia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual(dia.provider, buena)

    def test_va_primero_la_que_nunca_salio_y_despues_la_que_salio_hace_mas_tiempo(self):
        reciente = self._ficha('Salió hace 8 días')
        antigua = self._ficha('Salió hace 20 días')
        self._ya_salio(reciente, 8)
        self._ya_salio(antigua, 20)
        with mock.patch.object(timezone, 'now', return_value=MEDIODIA):
            self.assertEqual(instagram.candidatas_del_dia(), [antigua, reciente])
            nueva = self._ficha('Nunca salió')
            self.assertEqual(instagram.candidatas_del_dia()[0], nueva)

    def test_cuenta_tambien_la_primera_historia(self):
        primera = self._ficha('Su primera historia fue anteayer')
        HistoriaInstagram.objects.create(provider=primera, media_id='x', intentos=1,
                                         publicada_en=MEDIODIA - timezone.timedelta(days=2))
        otra = self._ficha('Otra')
        with mock.patch.object(timezone, 'now', return_value=MEDIODIA):
            self.assertEqual(instagram.candidatas_del_dia(), [otra])

    def test_los_dias_se_cuentan_por_fecha_y_no_por_hora(self):
        # Salió hace DIAS_ENTRE_HISTORIAS días a las 22:00; hoy al mediodía le toca.
        ficha = self._ficha('Salió de noche')
        HistoriaDiaria.objects.create(
            fecha=HOY - timezone.timedelta(days=instagram.DIAS_ENTRE_HISTORIAS), provider=ficha, media_id='x',
            intentos=1, publicada_en=MEDIODIA + timezone.timedelta(hours=10)
            - timezone.timedelta(days=instagram.DIAS_ENTRE_HISTORIAS))
        with mock.patch.object(timezone, 'now', return_value=MEDIODIA):
            self.assertEqual(instagram.candidatas_del_dia(), [ficha])

    def test_ninguna_se_repite_antes_de_los_dias_minimos(self):
        ficha = self._ficha('Única')
        self._ya_salio(ficha, instagram.DIAS_ENTRE_HISTORIAS - 1)
        (dia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertIsNone(dia.provider)  # salió un tip en su lugar
        self.assertTrue(dia.tip)
        HistoriaDiaria.objects.filter(fecha=HOY).delete()
        HistoriaDiaria.objects.filter(provider=ficha).update(
            publicada_en=MEDIODIA - timezone.timedelta(days=instagram.DIAS_ENTRE_HISTORIAS, hours=1))
        (dia, ahora), falso = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual(dia.provider, ficha)

    # --- Una por día -------------------------------------------------------------

    def test_dos_llamadas_seguidas_no_publican_dos_historias(self):
        self._ficha('Una')
        self._ficha('Otra')
        (dia, ahora), _ = self._publicar()
        self.assertTrue(ahora)
        (dia2, ahora2), falso = self._publicar()
        self.assertFalse(ahora2)
        self.assertEqual(falso.llamadas, [])
        self.assertEqual(HistoriaDiaria.objects.filter(fecha=HOY).count(), 1)

    def test_si_falla_reintenta_la_misma_ficha_y_tiene_tope(self):
        primera = self._ficha('Primera')
        self._ficha('Segunda')
        (dia, ahora), _ = self._publicar(InstagramFalso(falla_publicar=True))
        self.assertFalse(ahora)
        self.assertEqual(dia.provider, primera)
        self.assertIn('HTTP 500', dia.error)
        for _ in range(HistoriaDiaria.MAX_INTENTOS - 1):
            (dia, _), _ = self._publicar(InstagramFalso(falla_publicar=True))
            self.assertEqual((dia.turno, dia.provider), (0, primera))
        self.assertEqual(dia.intentos, HistoriaDiaria.MAX_INTENTOS)
        # Gastados los intentos, el siguiente turno sale con otra ficha.
        (dia, ahora), _ = self._publicar()
        self.assertTrue(ahora)
        self.assertEqual((dia.turno, dia.provider.business_name), (1, 'Segunda'))
        # El botón de comprobaciones reintenta el turno que no salió, con la misma ficha.
        (dia, ahora), _ = self._publicar(forzar=True)
        self.assertTrue(ahora)
        self.assertEqual((dia.turno, dia.provider), (0, primera))

    def test_sin_instagram_conectado_no_hace_nada(self):
        self._ficha('Una')
        with override_settings(IG_USER_ID='', IG_ACCESS_TOKEN=''):
            (dia, ahora), falso = self._publicar()
        self.assertIsNone(dia)
        self.assertEqual(HistoriaDiaria.objects.count(), 0)

    # --- Un intento en curso (15-12-2026) -----------------------------------------
    # gunicorn recicla cada worker a las ~500 visitas y una historia con video
    # tarda ~90 s: el intento se anota ANTES de llamar a Instagram.

    def test_el_intento_queda_anotado_antes_de_llamar_a_instagram(self):
        self._ficha('Una')
        falso, visto = InstagramFalso(), []

        def espia(*a, **kw):
            if not visto:
                d = HistoriaDiaria.objects.get(fecha=HOY)
                visto.append((d.intentos, d.publicando_desde))
            return falso(*a, **kw)
        (dia, ahora), _ = self._publicar(espia)
        self.assertTrue(ahora)
        self.assertEqual(visto, [(1, MEDIODIA)])
        dia.refresh_from_db()
        self.assertIsNone(dia.publicando_desde)

    def test_si_el_worker_muere_a_mitad_el_intento_queda_contado_y_nadie_lo_pisa(self):
        ficha = self._ficha('Una')
        self._ficha('Otra')

        class Muerte(BaseException):
            pass

        def muere(*a, **kw):
            raise Muerte
        with self.assertRaises(Muerte):
            self._publicar(muere)
        dia = HistoriaDiaria.objects.get(fecha=HOY)
        self.assertEqual((dia.intentos, dia.publicando_desde, dia.provider), (1, MEDIODIA, ficha))
        # A los 5 minutos sigue "publicándose": ni el reloj ni el botón suben otra.
        for forzar in (False, True):
            (dia, ahora), falso = self._publicar(ahora=MEDIODIA + timezone.timedelta(minutes=5), forzar=forzar)
            self.assertFalse(ahora)
            self.assertEqual(falso.llamadas, [])
        # Pasado PUBLICANDO_MAXIMO se da por cortado: reintenta la MISMA ficha.
        (dia, ahora), falso = self._publicar(ahora=MEDIODIA + HistoriaDiaria.PUBLICANDO_MAXIMO)
        self.assertTrue(ahora)
        self.assertEqual((dia.intentos, dia.provider), (2, ficha))
        self.assertIsNone(dia.publicando_desde)

    def test_un_error_inesperado_queda_anotado_y_libera_el_intento(self):
        self._ficha('Una')

        def revienta(*a, **kw):
            raise RuntimeError('se cayó el disco')
        with self.assertRaises(RuntimeError):
            self._publicar(revienta)
        dia = HistoriaDiaria.objects.get(fecha=HOY)
        self.assertIn('se cayó el disco', dia.error)
        self.assertEqual(dia.intentos, 1)
        self.assertIsNone(dia.publicando_desde)

    def test_si_no_se_sabe_si_salio_nada_automatico_la_reintenta(self):
        self._ficha('Una')
        (dia, ahora), _ = self._publicar(InstagramFalso(publicar_se_corta=True, estado_tras_publicar=None))
        self.assertFalse(ahora)
        self.assertIn('No se pudo saber si salió', dia.error)
        self.assertEqual(dia.intentos, HistoriaDiaria.MAX_INTENTOS)
        # Lo automático no la reintenta: el turno siguiente saca otra cosa (un tip).
        (dia, ahora), falso = self._publicar()
        self.assertEqual((dia.turno, dia.provider), (1, None))
        self.assertTrue(HistoriaDiaria.objects.get(fecha=HOY, turno=0).provider)
        # Diego mira @serviplace.cl y, si no salió, aprieta el botón.
        (dia, ahora), _ = self._publicar(forzar=True)
        self.assertTrue(ahora)
        self.assertEqual(dia.turno, 0)
        self.assertEqual(dia.provider.business_name, 'Una')

    # --- La URL del reloj ---------------------------------------------------------

    def _reloj(self, clave=None, hora=12):
        ahora = timezone.make_aware(datetime(2026, 12, 14, hora, 0))
        url = reverse('directory:historia_del_dia_reloj', args=[clave or instagram.clave_del_reloj()])
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=ahora):
            return self.client.get(url), falso

    def test_el_reloj_publica_la_de_hoy(self):
        self._ficha('Una')
        r, falso = self._reloj()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['estado'], 'publicada')
        self.assertEqual(len(falso.publicaciones()), 1)
        r, falso = self._reloj()
        self.assertEqual(r.json()['estado'], 'nada pendiente (1 de 5 salieron hoy)')
        self.assertEqual(falso.llamadas, [])

    def test_el_reloj_sin_la_clave_no_existe(self):
        self._ficha('Una')
        r, falso = self._reloj(clave='adivinada')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(falso.llamadas, [])
        self.assertEqual(HistoriaDiaria.objects.count(), 0)

    def test_el_reloj_fuera_de_horario_no_publica(self):
        self._ficha('Una')
        r, falso = self._reloj(hora=4)
        self.assertEqual(r.json()['estado'], 'fuera de horario')
        self.assertEqual(falso.llamadas, [])

    def test_el_reloj_en_produccion_publica_en_otro_hilo(self):
        self._ficha('Una')
        with override_settings(IG_PUBLICAR_EN_HILO=True), \
                mock.patch.object(instagram, 'publicar_del_dia_en_segundo_plano') as hilo:
            r, falso = self._reloj()
        self.assertEqual(r.status_code, 202)
        hilo.assert_called_once_with()

    def test_el_reloj_y_comprobaciones_avisan_que_se_esta_publicando(self):
        ficha = self._ficha('Una')
        HistoriaDiaria.objects.create(fecha=HOY, provider=ficha, intentos=1,
                                      publicando_desde=MEDIODIA - timezone.timedelta(minutes=2))
        r, falso = self._reloj()
        self.assertEqual(r.json()['estado'], 'publicándose')
        self.assertEqual(falso.llamadas, [])
        hoy = HistoriaDiaria.objects.create(fecha=timezone.localdate(), provider=ficha, intentos=1,
                                            publicando_desde=timezone.now() - timezone.timedelta(minutes=2))
        jefe = User.objects.create_user('jefe', password='clave-larga-de-verdad-99', is_staff=True)
        self.client.force_login(jefe)
        r = self.client.get(reverse('accounts:comprobaciones'))
        self.assertContains(r, f'publicándose desde las {timezone.localtime(hoy.publicando_desde):%H:%M}')
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso):
            r = self.client.post(reverse('accounts:comprobaciones'), {'accion': 'historia_del_dia'}, follow=True)
        self.assertContains(r, 'Se está publicando una historia desde las')
        self.assertEqual(falso.llamadas, [])

    def test_la_clave_sale_de_secret_key(self):
        with override_settings(SECRET_KEY='una'):
            una = instagram.clave_del_reloj()
        with override_settings(SECRET_KEY='otra'):
            otra = instagram.clave_del_reloj()
        self.assertNotEqual(una, otra)
        self.assertEqual(len(una), 32)

    # --- Comprobaciones -----------------------------------------------------------

    def test_comprobaciones_muestra_la_que_toca_y_el_boton_publica(self):
        ficha = self._ficha('Gásfiter Juan', 'gasfiter.juan')
        jefe = User.objects.create_user('jefe', password='clave-larga-de-verdad-99', is_staff=True)
        self.client.force_login(jefe)
        r = self.client.get(reverse('accounts:comprobaciones'))
        self.assertContains(r, 'Historias del día')
        self.assertContains(r, 'Le toca a la siguiente ficha:</b> Gásfiter Juan')
        self.assertContains(r, instagram.clave_del_reloj())
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'):
            r = self.client.post(reverse('accounts:comprobaciones'), {'accion': 'historia_del_dia'}, follow=True)
        self.assertContains(r, 'Historia del día publicada')
        self.assertTrue(HistoriaDiaria.objects.get(fecha=timezone.localdate()).publicada)
        self.assertEqual(HistoriaDiaria.objects.get().provider, ficha)

    def test_la_clave_no_la_ve_quien_no_es_staff(self):
        self._ficha('Una')
        normal = User.objects.create_user('normal', password='clave-larga-de-verdad-99')
        self.client.force_login(normal)
        r = self.client.get(reverse('accounts:comprobaciones'))
        self.assertEqual(r.status_code, 404)
        self.assertNotIn(instagram.clave_del_reloj(), r.content.decode())


@override_settings(IG_HISTORIA_DEL_DIA_SOLA=True, **CONECTADO)
class HistoriaDelDiaSola(TestCase):
    """15-12-2026, Diego: "quiero que diariamente se publiquen historias". Sin
    nadie que cree el reloj en cron-job.org, el sitio la lanza solo con la
    primera visita desde las 12:00 (directory/middleware.py)."""

    def setUp(self):
        HistoriaDelDia.setUp(self)
        middleware._proxima_revision = 0.0
        middleware._hilo = None

    _ficha = HistoriaDelDia._ficha

    def _visitar(self, hora=12, minuto=5, publica=False, viva=False, con_error=False):
        """Una visita a la portada a esa hora. El hilo de verdad se reemplaza:
        si `publica`, corre la misma publicación en el acto (con Instagram falso)."""
        ahora = timezone.make_aware(datetime(2026, 12, 14, hora, minuto))
        falso = InstagramFalso()

        def lanzar(**kw):
            if publica:
                instagram.publicar_historia_del_dia(**kw)
            return mock.Mock(is_alive=mock.Mock(return_value=viva))
        log = (self.assertLogs('directory.middleware', 'ERROR') if con_error
               else self.assertNoLogs('directory.middleware'))
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=ahora), log, \
                mock.patch.object(instagram, 'publicar_del_dia_en_segundo_plano', side_effect=lanzar) as hilo:
            r = self.client.get('/')
        return r, hilo, falso

    def _de_nuevo(self):
        middleware._proxima_revision = 0.0

    def test_la_primera_visita_desde_las_12_publica_la_de_hoy(self):
        ficha = self._ficha('Gásfiter Juan', 'gasfiter.juan')
        r, hilo, falso = self._visitar(publica=True)
        hilo.assert_called_once_with()
        self.assertEqual(len(falso.publicaciones()), 1)
        dia = HistoriaDiaria.objects.get(fecha=HOY)
        self.assertTrue(dia.publicada)
        self.assertEqual(dia.provider, ficha)
        # Otra visita enseguida no publica otra; tampoco pasado el intervalo si no
        # hay ESPACIO_ENTRE_HISTORIAS desde la anterior.
        r, hilo, _ = self._visitar(publica=True)
        hilo.assert_not_called()
        self._de_nuevo()
        r, hilo, _ = self._visitar(hora=12, minuto=30, publica=True)
        hilo.assert_not_called()
        # A las 18 sale el turno siguiente (la ficha ya salió hoy: va un tip).
        self._de_nuevo()
        r, hilo, _ = self._visitar(hora=18, publica=True)
        hilo.assert_called_once_with()
        self.assertEqual(list(HistoriaDiaria.objects.order_by('turno').values_list('turno', 'provider', 'tip')),
                         [(0, ficha.pk, ''), (1, None, contenido.TIPS[0]['slug'])])

    def test_si_fallo_la_reintenta_en_la_siguiente_revision(self):
        self._ficha('Una')
        falla = InstagramFalso(falla_publicar=True)
        with mock.patch.object(instagram, '_llamar', falla), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=MEDIODIA):
            instagram.publicar_historia_del_dia()
        self.assertFalse(HistoriaDiaria.objects.get().publicada)
        r, hilo, falso = self._visitar(publica=True)
        hilo.assert_called_once_with()
        self.assertTrue(HistoriaDiaria.objects.get().publicada)

    def test_mira_la_base_una_vez_cada_tanto_y_no_en_cada_visita(self):
        self._ficha('Una')
        self._visitar()
        with self.assertNumQueries(0):
            self.assertIsNone(middleware.revisar_historia_del_dia())
        self.assertGreater(middleware._proxima_revision, time.monotonic() + middleware.REVISAR_CADA - 60)

    def test_antes_de_las_10_y_desde_las_21_no(self):
        self._ficha('Una')
        for hora in (4, 8, 9, 21, 23):
            self._de_nuevo()
            r, hilo, _ = self._visitar(hora=hora, minuto=30)
            hilo.assert_not_called()
        self._de_nuevo()
        r, hilo, _ = self._visitar(hora=20, minuto=59)
        hilo.assert_called_once_with()

    def test_no_lanza_otra_si_ya_salio_si_se_esta_publicando_o_sin_intentos(self):
        ficha = self._ficha('Una')
        mediodia = timezone.make_aware(datetime(2026, 12, 14, 12, 5))
        casos = [{'media_id': 'x', 'publicada_en': mediodia},
                 {'publicando_desde': mediodia - timezone.timedelta(minutes=2)},
                 {'intentos': HistoriaDiaria.MAX_INTENTOS, 'error': 'HTTP 500'}]
        for datos in casos:
            HistoriaDiaria.objects.all().delete()
            HistoriaDiaria.objects.create(fecha=HOY, provider=ficha, **datos)
            if 'intentos' in datos:  # los dos turnos vencidos a las 12:05 sin intentos
                HistoriaDiaria.objects.create(fecha=HOY, turno=1, tip='x', **datos)
            self._de_nuevo()
            r, hilo, _ = self._visitar()
            hilo.assert_not_called()

    def test_no_lanza_otra_si_la_anterior_de_este_proceso_sigue_viva(self):
        self._ficha('Una')
        r, hilo, _ = self._visitar(viva=True)
        hilo.assert_called_once_with()
        self._de_nuevo()
        r, hilo, _ = self._visitar()
        hilo.assert_not_called()

    def test_apagada_o_sin_instagram_no_hace_nada(self):
        self._ficha('Una')
        with override_settings(IG_HISTORIA_DEL_DIA_SOLA=False):
            r, hilo, _ = self._visitar()
        hilo.assert_not_called()
        self._de_nuevo()
        with override_settings(IG_USER_ID='', IG_ACCESS_TOKEN=''):
            r, hilo, _ = self._visitar()
        hilo.assert_not_called()

    def test_si_algo_falla_la_visita_sale_igual(self):
        self._ficha('Una')
        with mock.patch.object(HistoriaDiaria.objects, 'filter', side_effect=RuntimeError('base caída')):
            r, hilo, _ = self._visitar(con_error=True)
        self.assertEqual(r.status_code, 200)
        hilo.assert_not_called()
