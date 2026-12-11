"""La historia del día (11-12-2026).

Diego: "la idea es que todos los días". Cada día sale una ficha en las
historias de @serviplace.cl, rotando entre las que marcaron la casilla. Lo que
se prueba aquí es lo que, si falla, se nota afuera:

- solo salen fichas que marcaron la casilla, con WhatsApp confirmado y públicas;
- sale UNA por día aunque el reloj llame varias veces;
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

from directory import instagram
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

    def _publicar(self, falso=None, **kw):
        falso = falso or InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=MEDIODIA):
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
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        self.assertIn('Ninguna ficha', dia.error)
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
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        HistoriaDiaria.objects.filter(fecha=HOY).delete()
        HistoriaDiaria.objects.filter(provider=ficha).update(
            publicada_en=MEDIODIA - timezone.timedelta(days=instagram.DIAS_ENTRE_HISTORIAS, hours=1))
        (dia, ahora), falso = self._publicar()
        self.assertTrue(ahora)

    # --- Una por día -------------------------------------------------------------

    def test_una_sola_por_dia_aunque_el_reloj_llame_dos_veces(self):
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
            self._publicar(InstagramFalso(falla_publicar=True))
        (dia, ahora), falso = self._publicar()
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        self.assertEqual(dia.intentos, HistoriaDiaria.MAX_INTENTOS)
        # El botón de comprobaciones reintenta igual, con la misma ficha.
        (dia, ahora), _ = self._publicar(forzar=True)
        self.assertTrue(ahora)
        self.assertEqual(dia.provider, primera)

    def test_sin_instagram_conectado_no_hace_nada(self):
        self._ficha('Una')
        with override_settings(IG_USER_ID='', IG_ACCESS_TOKEN=''):
            (dia, ahora), falso = self._publicar()
        self.assertIsNone(dia)
        self.assertEqual(HistoriaDiaria.objects.count(), 0)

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
        self.assertEqual(r.json()['estado'], 'ya salió la de hoy')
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
        self.assertContains(r, 'Historia del día')
        self.assertContains(r, 'Le toca:</b> Gásfiter Juan')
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
