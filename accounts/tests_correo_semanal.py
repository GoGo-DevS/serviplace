"""Correo "Tu semana en ServiPlace" (16-12-2026).

Criterios de docs/tareas/correo-semanal.md, cada uno con su prueba:

  C1 Semana en cero: no sale correo.
  C2 Dos disparos el mismo lunes: un solo correo por persona.
  C3 El link de baja funciona sin sesión y después no sale más correo.
  C4 Los números del correo = los del panel = los de LeadEvent de esa semana.
  C5 Un bot no suma, y 5 recargas del mismo visitante el mismo día cuentan 1.
  C6 El correo de un profesional nunca lleva datos de otro (G-02).
  C7 Si el servicio de correo falla, el sitio sigue, queda anotado y se reintenta.

Los eventos se crean con visitas de verdad (el cliente de pruebas) y se
corren 7 días hacia atrás: así caen en la última semana cerrada, la que
informa el correo del lunes.
"""
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import F
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts import correo_semanal
from accounts.models import ResumenSemanal, TrabajoReportado, UserProfile
from directory.models import Category, Commune, Provider, ProviderImage, Region
from leads.models import LeadEvent

User = get_user_model()
CLAVE = 'clave-larga-de-verdad-99'
HUMANO = {'HTTP_USER_AGENT': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1'}
OTRO_HUMANO = {'HTTP_USER_AGENT': 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120.0 Mobile'}
GOOGLE = {'HTTP_USER_AGENT': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'}


class BackendCaido(BaseEmailBackend):
    """Un servicio de correo que no responde."""

    def send_messages(self, mensajes):
        raise ConnectionRefusedError('smtp-relay.brevo.com no responde')


# CORREO_SEMANAL queda apagado (como en settings para las pruebas): prendido,
# cada visita del cliente de pruebas podría lanzar una pasada real en otro hilo.
@override_settings(SITE_URL='https://serviplace.cl', DEFAULT_CONTACT_WHATSAPP='56911112222',
                   DEFAULT_FROM_EMAIL='ServiPlace <hola@serviplace.cl>')
class Base(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.maipu = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.gasfiteria = Category.objects.get(slug='gasfiteria')
        self.juan = User.objects.create_user('juan', email='juan@example.cl', password=CLAVE)
        self.ficha = self.crear_ficha(self.juan, 'Gásfiter Maipú', 'Juan Pérez')

    def crear_ficha(self, dueno, nombre, contacto, **extra):
        ficha = Provider.objects.create(
            owner=dueno, business_name=nombre, contact_name=contacto, category=self.gasfiteria,
            commune=self.maipu, short_description='Gásfiter en Maipú.', description='Descripción.',
            whatsapp_number='56987654321', whatsapp_codigo='SP-1234', is_active=True, **extra)
        # Publicada hace dos meses: no es nueva.
        Provider.objects.filter(pk=ficha.pk).update(created_at=timezone.now() - timedelta(days=60))
        return Provider.objects.get(pk=ficha.pk)

    def visitar(self, ficha, cabeceras=HUMANO, veces=1, clic=False):
        cliente = Client()
        for _ in range(veces):
            cliente.get(ficha.get_absolute_url(), **cabeceras)
        if clic:
            cliente.get(reverse('directory:whatsapp_redirect', args=[ficha.slug]) + '?desde=ficha', **cabeceras)

    def a_la_semana_pasada(self, dias=7):
        LeadEvent.objects.filter(created_at__gt=timezone.now() - timedelta(minutes=5)).update(
            created_at=F('created_at') - timedelta(days=dias))

    def correos_para(self, usuario):
        return [m for m in mail.outbox if m.to == [usuario.email]]


class SemanaEnCero(Base):
    """C1."""

    def test_semana_en_cero_no_sale_correo(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada(dias=14)  # tuvo visitas, pero no esta semana
        correo_semanal.enviar_pendientes()
        self.assertEqual(mail.outbox, [])
        self.assertFalse(ResumenSemanal.objects.exists())

    def test_una_ficha_nueva_en_cero_tampoco_recibe_el_del_mes(self):
        Provider.objects.filter(pk=self.ficha.pk).update(created_at=timezone.now() - timedelta(days=5))
        correo_semanal.enviar_pendientes()
        self.assertEqual(mail.outbox, [])

    def test_un_mes_en_cero_recibe_uno_al_mes_con_una_mejora(self):
        correo_semanal.enviar_pendientes()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'Una idea para tu ficha en ServiPlace')
        self.assertIn('Confirma tu WhatsApp', mail.outbox[0].body)
        self.assertNotIn('Visitas a tu ficha', mail.outbox[0].body)
        # La semana siguiente sigue en cero: no le llega otro.
        hoy = timezone.localdate() + timedelta(days=7)
        correo_semanal.enviar_pendientes(hoy)
        self.assertEqual(len(mail.outbox), 1)
        # Pasado el mes, sí.
        correo_semanal.enviar_pendientes(timezone.localdate() + timedelta(days=28))
        self.assertEqual(len(mail.outbox), 2)


class UnoPorSemana(Base):
    """C2."""

    def test_dos_disparos_el_mismo_lunes_mandan_uno(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()
        correo_semanal.enviar_pendientes()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(ResumenSemanal.objects.get().intentos, 1)

    def test_si_otro_proceso_lo_esta_mandando_no_lo_repite(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        lunes = correo_semanal.semana_cerrada()[0]
        ResumenSemanal.objects.create(user=self.juan, semana=lunes, intentos=1, enviando_desde=timezone.now())
        correo_semanal.enviar_pendientes()
        self.assertEqual(mail.outbox, [])

    def test_dos_procesos_con_el_mismo_plan_mandan_uno(self):
        """Dos workers de gunicorn arman la lista al mismo tiempo, antes de que
        cualquiera mande: la fila única decide, no la lista."""
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        lunes, [plan_a] = correo_semanal.armar()
        _, [plan_b] = correo_semanal.armar()
        self.assertTrue(correo_semanal.enviar(plan_a, lunes))
        self.assertFalse(correo_semanal.enviar(plan_b, lunes))
        self.assertEqual(len(mail.outbox), 1)

    def test_si_otro_proceso_ya_reservo_el_envio_no_lo_repite(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        lunes, [plan] = correo_semanal.armar()
        ResumenSemanal.objects.create(user=self.juan, semana=lunes, intentos=1, enviando_desde=timezone.now())
        self.assertFalse(correo_semanal.enviar(plan, lunes))
        self.assertEqual(mail.outbox, [])

    def test_un_envio_cortado_hace_rato_se_reintenta(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        lunes = correo_semanal.semana_cerrada()[0]
        ResumenSemanal.objects.create(user=self.juan, semana=lunes, intentos=1,
                                      enviando_desde=timezone.now() - timedelta(minutes=30))
        correo_semanal.enviar_pendientes()
        self.assertEqual(len(mail.outbox), 1)


class BajaConUnClic(Base):
    """C3."""

    def setUp(self):
        super().setUp()
        self.visitar(self.ficha)
        self.a_la_semana_pasada()

    def test_cada_correo_trae_su_link_de_baja_y_la_cabecera(self):
        correo_semanal.enviar_pendientes()
        correo = mail.outbox[0]
        url = correo_semanal.url_baja(self.juan)
        self.assertIn(url, correo.body)
        self.assertEqual(correo.extra_headers['List-Unsubscribe'], f'<{url}>')
        self.assertEqual(correo.extra_headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click')

    def test_sin_sesion_y_sin_csrf_da_de_baja_y_no_sale_mas(self):
        ruta = reverse('accounts:correo_baja', args=[correo_semanal.token_baja(self.juan)])
        cliente = Client(enforce_csrf_checks=True)
        r = cliente.get(ruta)
        self.assertContains(r, 'Sí, no quiero el correo')
        self.assertTrue(UserProfile.objects.get_or_create(user=self.juan)[0].correo_semanal,
                        'abrir el link no da de baja: un antivirus que revisa links lo abriría')
        r = cliente.post(ruta, {'List-Unsubscribe': 'One-Click'})
        self.assertContains(r, 'ya no te llega el resumen semanal')
        self.assertFalse(UserProfile.objects.get(user=self.juan).correo_semanal)
        correo_semanal.enviar_pendientes()
        self.assertEqual(mail.outbox, [])

    def test_un_link_alterado_no_da_de_baja_a_nadie(self):
        token = correo_semanal.token_baja(self.juan)
        otro = User.objects.create_user('otro', email='otro@example.cl', password=CLAVE)
        falso = f'{otro.pk}:{token.split(":", 1)[1]}'
        r = self.client.post(reverse('accounts:correo_baja', args=[falso]))
        self.assertEqual(r.status_code, 404)
        self.assertFalse(UserProfile.objects.filter(correo_semanal=False).exists())

    def test_desde_el_panel_se_apaga_y_se_vuelve_a_prender(self):
        self.client.force_login(self.juan)
        self.client.post(reverse('accounts:correo_preferencia'), {'recibir': '0'})
        self.assertFalse(UserProfile.objects.get(user=self.juan).correo_semanal)
        r = self.client.get(reverse('accounts:dashboard'))
        self.assertContains(r, 'Quiero recibirlo cada lunes')
        self.client.post(reverse('accounts:correo_preferencia'), {'recibir': '1'})
        self.assertTrue(UserProfile.objects.get(user=self.juan).correo_semanal)


# 19-12-2026 — Estas pruebas miran los números: corren con el correo "con números".
@mock.patch('accounts.correo_semanal.MOSTRAR_NUMEROS', True)
class LosMismosNumerosEnTodasPartes(Base):
    """C4 y C5."""

    def test_correo_panel_del_profesional_metricas_y_lead_event_coinciden(self):
        self.visitar(self.ficha, veces=5, clic=True)        # una persona: 5 recargas y un clic
        self.visitar(self.ficha, OTRO_HUMANO)                # otra persona
        self.visitar(self.ficha, GOOGLE, veces=3, clic=True)  # un bot
        self.a_la_semana_pasada()
        self.assertEqual(LeadEvent.objects.filter(event_type=LeadEvent.DETAIL_VIEW).count(), 6)

        correo_semanal.enviar_pendientes()
        cuerpo = mail.outbox[0].body
        self.assertIn('Visitas a tu ficha: 2 (la semana anterior: 0)', cuerpo)
        self.assertIn('Clics a tu WhatsApp: 1 (la semana anterior: 0)', cuerpo)
        self.assertEqual(mail.outbox[0].subject,
                         'Tu semana en ServiPlace: 2 visitas a tu ficha y 1 clic a tu WhatsApp')

        self.client.force_login(self.juan)
        semana = self.client.get(reverse('accounts:dashboard')).context['tu_semana']
        self.assertEqual((semana['visitas'], semana['clics']), (2, 1))

        staff = User.objects.create_user('diego', password=CLAVE, is_staff=True)
        self.client.force_login(staff)
        fila = self.client.get(reverse('core:metricas')).context['perfiles_top'][0]
        self.assertEqual((fila['visitas'], fila['clics']), (2, 1))

    def test_la_semana_anterior_sale_aparte(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada(dias=14)
        self.visitar(self.ficha, OTRO_HUMANO)
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()
        self.assertIn('Visitas a tu ficha: 2 (la semana anterior: 1)', mail.outbox[0].body)


# 19-12-2026 — Estas pruebas miran los números: corren con el correo "con números".
@mock.patch('accounts.correo_semanal.MOSTRAR_NUMEROS', True)
class CadaUnoLoSuyo(Base):
    """C6 (G-02)."""

    def test_el_correo_de_uno_no_lleva_nada_del_otro(self):
        ana = User.objects.create_user('ana', email='ana@example.cl', password=CLAVE)
        de_ana = self.crear_ficha(ana, 'Electricidad Ana', 'Ana Rojas')
        otra_de_juan = self.crear_ficha(self.juan, 'Juan Soldaduras', 'Juan Pérez')
        self.visitar(self.ficha)
        self.visitar(otra_de_juan, OTRO_HUMANO)
        for agente in ('Firefox/120', 'Firefox/121', 'Firefox/122'):
            self.visitar(de_ana, {'HTTP_USER_AGENT': f'Mozilla/5.0 {agente}'}, clic=True)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()

        [de_juan_correo] = self.correos_para(self.juan)
        [de_ana_correo] = self.correos_para(ana)
        self.assertIn('Visitas a tus fichas: 2 ', de_juan_correo.body)
        self.assertIn('Confirma el WhatsApp de Gásfiter Maipú', de_juan_correo.body)
        self.assertEqual(de_juan_correo.subject, 'Tu semana en ServiPlace: 2 visitas a tus fichas')
        self.assertIn('Gásfiter Maipú', de_juan_correo.body)
        self.assertIn('Juan Soldaduras', de_juan_correo.body)
        self.assertIn('Visitas a tu ficha: 3 ', de_ana_correo.body)
        for texto in (de_ana.business_name, 'ana@example.cl', de_ana.slug, correo_semanal.token_baja(ana)):
            self.assertNotIn(texto, de_juan_correo.body + de_juan_correo.alternatives[0][0])
        for texto in (self.ficha.business_name, 'Juan Soldaduras', correo_semanal.token_baja(self.juan)):
            self.assertNotIn(texto, de_ana_correo.body + de_ana_correo.alternatives[0][0])


    def test_las_cuentas_del_equipo_no_reciben_el_correo(self):
        """La cuenta de ServiPlace tiene las fichas de los clientes de GoGoDevS (16-12-2026)."""
        equipo = User.objects.create_user('equipo', email='contacto@serviplace.cl', password=CLAVE, is_staff=True)
        cliente = self.crear_ficha(equipo, 'Cliente GoGoDevS', 'Tamara')
        self.visitar(cliente)
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()
        self.assertEqual([m.to for m in mail.outbox], [['juan@example.cl']])


# 19-12-2026 — Estas pruebas miran los números: corren con el correo "con números".
@mock.patch('accounts.correo_semanal.MOSTRAR_NUMEROS', True)
class LosClicsEnSerieNoCuentan(Base):
    """Quien toca WhatsApp en 6 fichas el mismo día es un robot (16-12-2026): no
    suma en el correo ni en "Tu semana", aunque solo UNA de esas fichas sea de
    esta persona y las otras cinco de otro."""

    def test_un_robot_que_toco_seis_fichas_no_suma_en_la_de_juan(self):
        pedro = User.objects.create_user('pedro', email='pedro@example.cl', password=CLAVE)
        otras = [self.crear_ficha(pedro, f'Pintura {i}', 'Pedro Soto') for i in range(5)]
        robot = Client()
        for f in (self.ficha, *otras):
            robot.get(reverse('directory:whatsapp_redirect', args=[f.slug]) + '?desde=tarjeta', **HUMANO)
        self.visitar(self.ficha, OTRO_HUMANO, clic=True)  # una persona de verdad
        self.a_la_semana_pasada()

        correo_semanal.enviar_pendientes()
        [correo] = self.correos_para(self.juan)
        self.assertIn('Clics a tu WhatsApp: 1 (la semana anterior: 0)', correo.body)
        self.client.force_login(self.juan)
        self.assertEqual(self.client.get(reverse('accounts:dashboard')).context['tu_semana']['clics'], 1)


class SiElCorreoSeCae(Base):
    """C7."""

    def setUp(self):
        super().setUp()
        self.visitar(self.ficha)
        self.a_la_semana_pasada()

    def test_queda_anotado_y_se_reintenta(self):
        with self.settings(EMAIL_BACKEND='accounts.tests_correo_semanal.BackendCaido'), \
                self.assertLogs('accounts.correo_semanal', 'WARNING'):
            resultado = correo_semanal.enviar_pendientes()
        self.assertEqual((resultado['enviados'], resultado['fallidos']), (0, 1))
        r = ResumenSemanal.objects.get()
        self.assertIn('no responde', r.error)
        self.assertIsNone(r.enviado_en)
        self.assertIsNone(r.enviando_desde, 'un intento fallido no puede quedar como en curso')
        correo_semanal.enviar_pendientes()  # el servicio volvió
        self.assertEqual(len(mail.outbox), 1)
        r.refresh_from_db()
        self.assertEqual((r.intentos, r.error), (2, ''))
        self.assertIsNotNone(r.enviado_en)

    def test_tras_tres_fallas_deja_de_intentar(self):
        with self.settings(EMAIL_BACKEND='accounts.tests_correo_semanal.BackendCaido'), \
                self.assertLogs('accounts.correo_semanal', 'WARNING'):
            for _ in range(5):
                correo_semanal.enviar_pendientes()
        self.assertEqual(ResumenSemanal.objects.get().intentos, ResumenSemanal.MAX_INTENTOS)

    def test_si_el_disparador_falla_la_pagina_responde_igual(self):
        with self.settings(CORREO_SEMANAL=True), \
                mock.patch('accounts.correo_semanal.revisar_correo_semanal', side_effect=RuntimeError('caído')), \
                self.assertLogs('accounts.correo_semanal', 'ERROR'):
            r = self.client.get(reverse('core:home'), **HUMANO)
        self.assertEqual(r.status_code, 200)


@override_settings(CORREO_SEMANAL=True)
class ElDisparador(Base):
    """El sitio es su propio reloj: la primera visita desde el lunes 09:00 lanza la pasada."""

    def setUp(self):
        super().setUp()
        # Bloqueado mientras se preparan los datos: las visitas de setUp no lanzan nada.
        correo_semanal._proxima_revision = float('inf')
        correo_semanal._hilo = None
        correo_semanal._semana_lista = None

    def tearDown(self):
        correo_semanal._proxima_revision = 0.0
        correo_semanal._hilo = None
        correo_semanal._semana_lista = None

    def test_cuando_toca(self):
        zona = timezone.get_current_timezone()
        lunes = datetime(2026, 12, 21, tzinfo=zona)
        casos = [(lunes.replace(hour=8, minute=59), False), (lunes.replace(hour=9), True),
                 (lunes.replace(day=23, hour=20, minute=59), True), (lunes.replace(day=24, hour=10), True),
                 (lunes.replace(day=25, hour=10), False),
                 (lunes.replace(hour=21), False)]
        for momento, toca in casos:
            self.assertEqual(correo_semanal.toca_enviar(momento), toca, momento)

    def test_la_semana_que_se_informa_es_la_cerrada(self):
        from datetime import date
        self.assertEqual(correo_semanal.semana_cerrada(date(2026, 12, 21))[0], date(2026, 12, 14))
        self.assertEqual(correo_semanal.semana_cerrada(date(2026, 12, 20))[0], date(2026, 12, 7))
        self.assertEqual(correo_semanal.texto_semana(date(2026, 11, 30)),
                         'del lunes 30 de noviembre al domingo 6 de diciembre')

    def test_lanza_la_pasada_en_otro_hilo_y_una_vez_cada_diez_minutos(self):
        with mock.patch.object(correo_semanal, 'toca_enviar', return_value=True), \
                mock.patch.object(correo_semanal.threading, 'Thread') as hilo:
            hilo.return_value.is_alive.return_value = True
            correo_semanal._proxima_revision = 0.0
            self.assertIsNotNone(correo_semanal.revisar_correo_semanal())
            self.assertIsNone(correo_semanal.revisar_correo_semanal())
        self.assertEqual(hilo.call_count, 1)

    def test_apagado_no_lanza_nada(self):
        with self.settings(CORREO_SEMANAL=False), \
                mock.patch.object(correo_semanal, 'toca_enviar', return_value=True), \
                mock.patch.object(correo_semanal.threading, 'Thread') as hilo:
            correo_semanal._proxima_revision = 0.0
            self.assertIsNone(correo_semanal.revisar_correo_semanal())
        hilo.assert_not_called()

    def test_sin_servicio_de_correo_no_lanza_nada(self):
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend'), \
                mock.patch.object(correo_semanal, 'toca_enviar', return_value=True), \
                mock.patch.object(correo_semanal.threading, 'Thread') as hilo:
            correo_semanal._proxima_revision = 0.0
            self.assertIsNone(correo_semanal.revisar_correo_semanal())
        hilo.assert_not_called()

    def test_la_pasada_manda_y_marca_la_semana_lista(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        with mock.patch.object(correo_semanal, 'close_old_connections'):
            correo_semanal._pasada()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(correo_semanal._semana_lista, correo_semanal.semana_cerrada()[0])


class LaAccionSugerida(Base):

    def test_en_orden_whatsapp_fotos_casilla_y_compartir(self):
        f = self.ficha
        self.assertIn('Confirma tu WhatsApp', correo_semanal.accion_sugerida([f])['texto'])
        Provider.objects.filter(pk=f.pk).update(whatsapp_confirmado_en=timezone.now())
        f = Provider.objects.get(pk=f.pk)
        self.assertTrue(correo_semanal.accion_sugerida([f])['url'].endswith('#fotos'))
        ProviderImage.objects.create(provider=f, image='providers/trabajo.webp')
        f = Provider.objects.get(pk=f.pk)
        self.assertIn('casilla de Instagram', correo_semanal.accion_sugerida([f])['texto'])
        Provider.objects.filter(pk=f.pk).update(historia_ig_autorizada=True)
        f = Provider.objects.get(pk=f.pk)
        accion = correo_semanal.accion_sugerida([f])
        self.assertIn('etiquétanos @serviplace.cl', accion['texto'])
        self.assertEqual(accion['url'], 'https://serviplace.cl' + f.url_historia)


# 19-12-2026 — Estas pruebas miran los números: corren con el correo "con números".
@mock.patch('accounts.correo_semanal.MOSTRAR_NUMEROS', True)
class ElTexto(Base):

    def test_saluda_por_el_nombre_y_sin_signos_que_no_usamos(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()
        correo = mail.outbox[0]
        html = correo.alternatives[0][0]
        self.assertTrue(correo.body.startswith('Hola Juan, cómo estás.'))
        self.assertEqual(correo.subject, 'Tu semana en ServiPlace: 1 visita a tu ficha')
        self.assertEqual(correo.from_email, 'ServiPlace <hola@serviplace.cl>')
        for signo in ('¿', '«', '»', '&amp;#x27;'):
            self.assertNotIn(signo, correo.body + correo.subject + html)
        self.assertIn('visita a tu ficha', html)
        self.assertNotIn('visitas a tu ficha', html)

    def test_un_negocio_sin_nombre_de_persona_no_inventa_uno(self):
        Provider.objects.filter(pk=self.ficha.pk).update(business_name='Casa Ain Ocean', contact_name='Casa Ain')
        self.ficha.refresh_from_db()
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()
        self.assertTrue(mail.outbox[0].body.startswith('Hola, cómo estás.'))


class LasHistorias(Base):
    """17-12-2026 — Diego: la idea es que suban su ficha a sus historias de
    Instagram y así ganen visitas. Va en todos los correos, con la imagen y el
    link del sticker de CADA ficha."""

    def _correo(self):
        correo_semanal.enviar_pendientes()
        [correo] = self.correos_para(self.juan)
        return correo.body, correo.alternatives[0][0]

    def test_cada_correo_trae_la_imagen_y_el_link_del_sticker(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        texto, html = self._correo()
        imagen = 'https://serviplace.cl' + self.ficha.url_historia
        for cuerpo in (texto, html.replace('&amp;', '&')):
            self.assertIn('Súbela a tu historia de Instagram', cuerpo)
            self.assertIn(imagen, cuerpo)
            self.assertIn(self.ficha.enlace_historia, cuerpo)
            self.assertIn('@serviplace.cl', cuerpo)
        self.assertIn(f'<img src="{imagen.replace("&", "&amp;")}"', html)
        self.assertIn('Y algo que le falta a tu ficha', texto)  # además, confirmar su WhatsApp
        self.assertIn('<img src="https://serviplace.cl/static/img/marca/serviplace-logo-horizontal.png"', html)

    def test_con_varias_fichas_va_la_de_cada_una(self):
        otra = self.crear_ficha(self.juan, 'Juan Soldaduras', 'Juan Pérez')
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        texto, html = self._correo()
        for f in (self.ficha, otra):
            self.assertIn(f.enlace_historia, texto)
            self.assertIn('https://serviplace.cl' + f.url_historia, texto)

    def test_si_lo_unico_que_falta_es_la_historia_no_se_repite(self):
        Provider.objects.filter(pk=self.ficha.pk).update(
            whatsapp_confirmado_en=timezone.now(), historia_ig_autorizada=True)
        ProviderImage.objects.create(provider=self.ficha, image='providers/trabajo.webp')
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        texto, html = self._correo()
        self.assertEqual(html.count('Bajar mi imagen para la historia'), 1)
        self.assertNotIn('Y algo que le falta', texto + html)

    def test_el_del_mes_en_cero_tambien(self):
        self.visitar(self.ficha)
        self.a_la_semana_pasada(dias=40)
        texto, html = self._correo()
        self.assertIn('Lo que más ayuda es mostrarla donde ya te conocen', texto)
        self.assertIn(self.ficha.enlace_historia, texto)


# 19-12-2026 — Estas pruebas miran los números: corren con el correo "con números".
@mock.patch('accounts.correo_semanal.MOSTRAR_NUMEROS', True)
class ElEnsayo(Base):
    """Antes del primer envío real: a quién y con qué números, sin mandar ni escribir nada."""

    def setUp(self):
        super().setUp()
        self.visitar(self.ficha)
        self.a_la_semana_pasada()
        self.staff = User.objects.create_user('diego', password=CLAVE, is_staff=True)

    def test_la_pagina_del_ensayo_no_manda_ni_guarda_nada(self):
        self.client.force_login(self.staff)
        r = self.client.get(reverse('accounts:correo_semanal'))
        self.assertContains(r, 'juan@example.cl')
        self.assertContains(r, 'Tu semana en ServiPlace: 1 visita a tu ficha')
        previa = self.client.get(reverse('accounts:correo_semanal') + f'?usuario={self.juan.pk}')
        self.assertContains(previa, 'Gásfiter Maipú')
        self.assertEqual(mail.outbox, [])
        self.assertFalse(ResumenSemanal.objects.exists())

    def test_solo_el_equipo(self):
        self.client.force_login(self.juan)
        self.assertEqual(self.client.get(reverse('accounts:correo_semanal')).status_code, 404)

    def test_el_comando_por_defecto_es_ensayo(self):
        salida = StringIO()
        call_command('correo_semanal', stdout=salida)
        self.assertIn('ENSAYO', salida.getvalue())
        self.assertIn('juan <juan@example.cl>: 1 visitas (0), 0 clics (0)', salida.getvalue())
        self.assertEqual(mail.outbox, [])
        self.assertFalse(ResumenSemanal.objects.exists())

    def test_el_comando_no_manda_si_esta_apagado(self):
        with self.settings(CORREO_SEMANAL=False), self.assertRaises(CommandError):
            call_command('correo_semanal', '--enviar', stdout=StringIO())
        self.assertEqual(mail.outbox, [])


class LaPreguntaDeTrabajos(Base):
    """19-12-2026 — El correo va sin números (robots inflan las visitas) y pregunta
    "Te salió algún trabajo por ServiPlace?" con cuatro botones firmados."""

    def _correo(self):
        self.visitar(self.ficha, clic=True)
        self.a_la_semana_pasada()
        correo_semanal.enviar_pendientes()
        correo = self.correos_para(self.juan)[0]
        return correo, correo.alternatives[0][0]

    def test_el_correo_pregunta_y_no_muestra_numeros(self):
        correo, html = self._correo()
        self.assertEqual(correo.subject, 'Tu semana en ServiPlace: te salió algún trabajo?')
        for texto in ('Sí, 1', 'Sí, 2 o más', 'Me escribieron, no se concretó', 'Nadie me escribió'):
            self.assertIn(texto, correo.body)
            self.assertIn(texto, html)
        self.assertEqual(correo.body.count('https://serviplace.cl/cuenta/trabajo/'), 4)
        self.assertNotIn('clic a tu WhatsApp', html)
        self.assertNotIn('Visitas a tu ficha', correo.body)
        for signo in ('¿', '«', '»'):
            self.assertNotIn(signo, correo.body + correo.subject + html)

    def _url(self, clave):
        lunes, _, _ = correo_semanal.semana_cerrada()
        return next(o['url'] for o in correo_semanal.opciones_trabajo(self.juan.pk, lunes)
                    if o['respuesta'] == clave).replace('https://serviplace.cl', '')

    def test_abrir_el_link_no_guarda_nada_y_el_boton_si(self):
        """Un antivirus que abre los cuatro links no puede marcar las cuatro respuestas."""
        for clave, _ in TrabajoReportado.RESPUESTAS:
            self.assertEqual(Client().get(self._url(clave)).status_code, 200)
        self.assertFalse(TrabajoReportado.objects.exists())
        r = Client(enforce_csrf_checks=True).post(self._url(TrabajoReportado.UNO))
        self.assertContains(r, 'quedó anotado')
        t = TrabajoReportado.objects.get()
        self.assertEqual((t.user, t.respuesta), (self.juan, TrabajoReportado.UNO))

    def test_volver_a_tocar_cambia_la_respuesta_no_suma_otra(self):
        Client().post(self._url(TrabajoReportado.NADIE))
        Client().post(self._url(TrabajoReportado.VARIOS))
        self.assertEqual(TrabajoReportado.objects.get().respuesta, TrabajoReportado.VARIOS)

    def test_un_link_alterado_o_una_respuesta_inventada_no_guardan(self):
        url = self._url(TrabajoReportado.UNO)
        otro = url.replace(f'/{self.juan.pk}.', f'/{self.juan.pk + 1}.')
        self.assertEqual(Client().post(otro).status_code, 404)
        self.assertEqual(Client().post(url.replace('/uno/', '/cien/')).status_code, 404)
        self.assertFalse(TrabajoReportado.objects.exists())

    def test_el_panel_pregunta_lo_mismo_y_muestra_lo_respondido(self):
        Client().post(self._url(TrabajoReportado.VARIOS))
        self.client.force_login(self.juan)
        r = self.client.get(reverse('accounts:dashboard'))
        self.assertContains(r, 'Te salió algún trabajo por ServiPlace')
        self.assertContains(r, 'Respondiste: <b>Sí, 2 o más</b>')
        self.assertNotContains(r, 'data-tu-semana="visitas"')

    def test_metricas_suma_los_trabajos_confirmados(self):
        otro = User.objects.create_user('pedro', email='pedro@example.cl', password=CLAVE)
        lunes, _, _ = correo_semanal.semana_cerrada()
        TrabajoReportado.objects.create(user=self.juan, semana=lunes, respuesta=TrabajoReportado.VARIOS)
        TrabajoReportado.objects.create(user=otro, semana=lunes, respuesta=TrabajoReportado.UNO)
        staff = User.objects.create_user('diego', password=CLAVE, is_staff=True)
        self.client.force_login(staff)
        bloques = self.client.get('/cuenta/metricas/').context['bloques']
        filas = {f['nombre']: f['valor'] for f in bloques[0]['filas']}
        self.assertEqual(bloques[0]['titulo'], 'Trabajos')
        self.assertEqual(filas['Trabajos confirmados'], 3)
        self.assertEqual(filas['Respondieron'], 2)
