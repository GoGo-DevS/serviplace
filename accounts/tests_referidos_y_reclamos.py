"""Referidos con premio y la página para invitar a reclamar (28-12-2026).

Diego: "un sistema de referidos y ganar mejor posición en serviplace, para
aparecer en el inicio". Lo que se protege:

- el premio (7 días de destacado) se da UNA vez por invitado, y solo cuando
  Diego confirma su WhatsApp: crear cuentas falsas no regala nada;
- no se premia a uno mismo, y un destacado de cortesía (sin fecha) no vence;
- la lista de importados de Google Maps no le escribe dos veces a nadie ni a
  quien pidió que no le escribieran (D-06), y solo la ve el equipo (G-03);
- aprobar un reclamo deja el perfil público y de quien lo reclamó.
"""
from datetime import timedelta
from io import StringIO
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.antispam import HONEYPOT_FIELD, TIMESTAMP_FIELD
from accounts import invitar, referidos
from accounts.tests import _sello_viejo
from accounts.models import UserProfile
from directory.models import Category, Commune, Provider, ProviderReport, Region
from leads.models import LeadEvent

User = get_user_model()
CLAVE = 'clave-larga-de-verdad-99'


class Base(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.maipu = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.gasfiteria = Category.objects.get(slug='gasfiteria')
        self.staff = User.objects.create_user('diego', password=CLAVE, is_staff=True)

    def _ficha(self, owner, nombre, **extra):
        datos = {'whatsapp_number': '56987654321', 'short_description': 'Trabajos en Maipú.', 'is_active': True,
                 'category': self.gasfiteria, 'commune': self.maipu}
        datos.update(extra)
        return Provider.objects.create(owner=owner, business_name=nombre, **datos)


@override_settings(SITE_URL='https://serviplace.cl')
class PremioPorReferido(Base):

    def setUp(self):
        super().setUp()
        self.ana = User.objects.create_user('ana', password=CLAVE)
        self.ficha_ana = self._ficha(self.ana, 'Ana Electricista')
        self.pedro = User.objects.create_user('pedro', password=CLAVE)
        UserProfile.objects.filter(user=self.pedro).update(referred_by=self.ana)
        self.ficha_pedro = self._ficha(self.pedro, 'Pedro Gásfiter', whatsapp_number='56911223344')

    def _confirmar(self, ficha):
        self.client.force_login(self.staff)
        return self.client.post(reverse('accounts:comprobaciones'), {'perfil': ficha.pk, 'sello': 'whatsapp'},
                                follow=True)

    def test_al_confirmar_el_whatsapp_del_invitado_quien_invito_sale_destacada_7_dias(self):
        antes = timezone.now()
        r = self._confirmar(self.ficha_pedro)
        self.ficha_ana.refresh_from_db()
        self.assertTrue(self.ficha_ana.destacado_vigente)
        self.assertAlmostEqual((self.ficha_ana.destacado_hasta - antes).total_seconds(), 7 * 86400, delta=60)
        self.assertContains(r, 'Referido: ana gana 7 días')
        self.assertIsNotNone(UserProfile.objects.get(user=self.pedro).premio_referido_en)

    def test_el_premio_se_da_una_sola_vez_por_invitado(self):
        self.assertIsNotNone(referidos.premiar(self.ficha_pedro))
        self.ficha_ana.refresh_from_db()
        hasta = self.ficha_ana.destacado_hasta
        segunda = self._ficha(self.pedro, 'Pedro Eléctrico', whatsapp_number='56911223355')
        self.assertIsNone(referidos.premiar(segunda))
        self.assertIsNone(referidos.premiar(self.ficha_pedro))
        self.ficha_ana.refresh_from_db()
        self.assertEqual(self.ficha_ana.destacado_hasta, hasta)

    def test_dos_invitados_suman_sus_dias(self):
        referidos.premiar(self.ficha_pedro)
        luis = User.objects.create_user('luis', password=CLAVE)
        UserProfile.objects.filter(user=luis).update(referred_by=self.ana)
        referidos.premiar(self._ficha(luis, 'Luis Pintor', whatsapp_number='56911223366'))
        self.ficha_ana.refresh_from_db()
        self.assertGreater(self.ficha_ana.destacado_hasta, timezone.now() + timedelta(days=13))
        resumen = referidos.resumen(self.ana)
        self.assertEqual((resumen['registrados'], resumen['publicados'], resumen['dias_ganados']), (2, 2, 14))

    def test_sin_referido_no_hay_premio(self):
        sola = User.objects.create_user('sola', password=CLAVE)
        self.assertIsNone(referidos.premiar(self._ficha(sola, 'Sola', whatsapp_number='56911223377')))
        self.ficha_ana.refresh_from_db()
        self.assertFalse(self.ficha_ana.is_featured)

    def test_no_se_premia_a_uno_mismo(self):
        UserProfile.objects.filter(user=self.ana).update(referred_by=self.ana)
        self.assertIsNone(referidos.premiar(self.ficha_ana))
        self.ficha_ana.refresh_from_db()
        self.assertFalse(self.ficha_ana.is_featured)

    def test_si_quien_invito_no_tiene_ficha_publica_el_premio_queda_guardado(self):
        Provider.objects.filter(pk=self.ficha_ana.pk).update(is_active=False)
        self.assertIsNone(referidos.premiar(self.ficha_pedro))
        self.assertIsNone(UserProfile.objects.get(user=self.pedro).premio_referido_en)
        Provider.objects.filter(pk=self.ficha_ana.pk).update(is_active=True)
        self.assertIsNotNone(referidos.premiar(self.ficha_pedro))

    def test_un_destacado_de_cortesia_no_queda_con_fecha_de_termino(self):
        Provider.objects.filter(pk=self.ficha_ana.pk).update(is_featured=True, destacado_hasta=None)
        referidos.premiar(Provider.objects.get(pk=self.ficha_pedro.pk))
        self.ficha_ana.refresh_from_db()
        self.assertTrue(self.ficha_ana.is_featured)
        self.assertIsNone(self.ficha_ana.destacado_hasta)

    def test_el_panel_muestra_el_enlace_a_la_pagina_para_profesionales_y_el_premio(self):
        self.client.force_login(self.ana)
        html = self.client.get(reverse('accounts:dashboard')).content.decode()
        codigo = UserProfile.objects.get(user=self.ana).referral_code
        self.assertIn(f'https://serviplace.cl{reverse("core:para_profesionales")}?ref={codigo}', html)
        self.assertIn('destacada 7 días', html)
        self.assertIn('Se registraron <b>1</b>', html)

    def test_la_pagina_para_profesionales_lleva_el_codigo_hasta_el_registro(self):
        codigo = UserProfile.objects.get(user=self.ana).referral_code
        html = self.client.get(reverse('core:para_profesionales') + f'?ref={codigo}').content.decode()
        self.assertIn(f'?desde=landing&amp;ref={codigo}', html)
        sin = self.client.get(reverse('core:para_profesionales')).content.decode()
        self.assertNotIn('?desde=landing&amp;ref=', sin)

    def test_registrarse_con_el_codigo_deja_anotado_quien_invito(self):
        codigo = UserProfile.objects.get(user=self.ana).referral_code
        self.client.post(reverse('accounts:register') + f'?desde=landing&ref={codigo}', {
            'username': 'nuevo', 'email': 'nuevo@example.cl', 'password1': CLAVE, 'password2': CLAVE,
            TIMESTAMP_FIELD: _sello_viejo(), HONEYPOT_FIELD: '',
        })
        self.assertEqual(UserProfile.objects.get(user__username='nuevo').referred_by, self.ana)


@override_settings(SITE_URL='https://serviplace.cl')
class InvitarAReclamar(Base):
    URL = reverse('accounts:invitar')

    def _importado(self, nombre, **extra):
        return self._ficha(None, nombre, **extra)

    def test_numero_movil_solo_acepta_celulares_chilenos(self):
        self.assertEqual(invitar.numero_movil('+56 9 8765 4321'), '56987654321')
        self.assertEqual(invitar.numero_movil('9 8765 4321'), '56987654321')
        self.assertEqual(invitar.numero_movil('+56 2 2345 6789'), '')
        self.assertEqual(invitar.numero_movil(''), '')

    def test_solo_el_equipo_ve_la_pagina(self):
        self.assertEqual(self.client.get(self.URL).status_code, 302)
        self.client.force_login(User.objects.create_user('cliente', password=CLAVE))
        self.assertEqual(self.client.get(self.URL).status_code, 404)
        p = self._importado('Taller X')
        self.assertEqual(self.client.post(self.URL, {'accion': 'no_contactar', 'perfil': p.pk}).status_code, 404)
        p.refresh_from_db()
        self.assertFalse(p.no_contactar)

    def test_lista_solo_importados_sin_invitar_con_celular_y_los_rubros_buscados_primero(self):
        electricidad = Category.objects.exclude(pk=self.gasfiteria.pk).first()
        self._importado('Zeta Gásfiter')
        self._importado('Alfa Eléctrico', category=electricidad, whatsapp_number='56922223333')
        self._importado('Fijo', whatsapp_number='', phone='+56 2 2345 6789')
        self._importado('Ya invitado', invitado_a_reclamar_en=timezone.now())
        self._importado('No quiere', no_contactar=True)
        self._ficha(User.objects.create_user('dueno', password=CLAVE), 'Con dueño')
        LeadEvent.objects.create(event_type=LeadEvent.SEARCH, category_slug='gasfiteria')
        lista, sin_movil = invitar.candidatos()
        self.assertEqual([p.business_name for p in lista], ['Zeta Gásfiter', 'Alfa Eléctrico'])
        self.assertEqual(sin_movil, 1)
        self.client.force_login(self.staff)
        html = self.client.get(self.URL).content.decode()
        self.assertIn('Zeta Gásfiter', html)
        self.assertNotIn('No quiere', html)

    def test_abrir_su_whatsapp_lo_marca_y_lleva_el_mensaje_con_el_enlace_para_reclamar(self):
        p = self._importado('Gásfiter Pérez')
        self.client.force_login(self.staff)
        r = self.client.post(self.URL, {'accion': 'whatsapp', 'perfil': p.pk})
        url = urlparse(r['Location'])
        self.assertEqual(url.netloc + url.path, 'wa.me/56987654321')
        texto = parse_qs(url.query)['text'][0]
        self.assertIn('Gásfiter Pérez', texto)
        self.assertIn('no lo mostramos sin tu permiso', texto)
        self.assertIn('borremos tus datos', texto)
        self.assertIn(f'https://serviplace.cl{reverse("accounts:register")}?next=', texto)
        p.refresh_from_db()
        self.assertIsNotNone(p.invitado_a_reclamar_en)
        lista, _ = invitar.candidatos()
        self.assertNotIn(p, lista)

    def test_a_quien_pidio_no_contactar_no_se_le_abre_el_whatsapp(self):
        p = self._importado('No quiere')
        self.client.force_login(self.staff)
        self.client.post(self.URL, {'accion': 'no_contactar', 'perfil': p.pk})
        r = self.client.post(self.URL, {'accion': 'whatsapp', 'perfil': p.pk})
        self.assertFalse(r['Location'].startswith('https://wa.me'))
        p.refresh_from_db()
        self.assertTrue(p.no_contactar)
        self.assertIsNone(p.invitado_a_reclamar_en)

    def test_aprobar_el_reclamo_lo_deja_publico_y_de_quien_reclamo(self):
        p = self._importado('Gásfiter Pérez')
        juan = User.objects.create_user('juan', password=CLAVE)
        reporte = ProviderReport.objects.create(provider=p, kind=ProviderReport.CLAIM, claimant=juan,
                                                message='Es mío')
        self.assertFalse(Provider.objects.publicos().filter(pk=p.pk).exists())
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.URL), 'Gásfiter Pérez')
        self.client.post(self.URL, {'accion': 'aprobar', 'reclamo': reporte.pk})
        p.refresh_from_db()
        reporte.refresh_from_db()
        self.assertEqual(p.owner, juan)
        self.assertTrue(Provider.objects.publicos().filter(pk=p.pk).exists())
        self.assertIsNotNone(reporte.resolved_at)
        otro = ProviderReport.objects.create(provider=p, kind=ProviderReport.CLAIM,
                                             claimant=User.objects.create_user('pillo', password=CLAVE),
                                             message='Es mío')
        self.client.post(self.URL, {'accion': 'aprobar', 'reclamo': otro.pk})
        p.refresh_from_db()
        self.assertEqual(p.owner, juan, 'un segundo reclamo no puede quitarle el perfil a quien ya lo tiene')

    def test_el_enlace_de_la_invitacion_lleva_a_reclamar_aunque_ya_tenga_sesion(self):
        p = self._importado('Gásfiter Pérez')
        destino = reverse('accounts:claim_profile', args=[p.slug])
        self.client.force_login(User.objects.create_user('juan', password=CLAVE))
        r = self.client.get(reverse('accounts:register') + f'?next={destino}')
        self.assertRedirects(r, destino, fetch_redirect_response=False)
        r = self.client.get(reverse('accounts:register') + '?next=https://otro-sitio.com/')
        self.assertNotIn('otro-sitio', r['Location'])


@override_settings(SITE_URL='https://serviplace.cl')
class InvitarEnRafaga(Base):
    """29-12-2026: un perfil a la vez, se marca al confirmar el envío y el tope lo pone el servidor."""
    URL = reverse('accounts:invitar_rafaga')

    def _importado(self, nombre, **extra):
        return self._ficha(None, nombre, **extra)

    def test_solo_el_equipo(self):
        p = self._importado('Taller X')
        self.assertEqual(self.client.get(self.URL).status_code, 302)
        self.client.force_login(User.objects.create_user('cliente', password=CLAVE))
        self.assertEqual(self.client.get(self.URL).status_code, 404)
        self.assertEqual(self.client.post(self.URL, {'accion': 'enviado', 'perfil': p.pk}).status_code, 404)
        p.refresh_from_db()
        self.assertIsNone(p.invitado_a_reclamar_en)

    def test_muestra_uno_con_su_chat_en_whatsapp_web_y_abrirlo_no_lo_marca(self):
        p = self._importado('Gásfiter Pérez')
        self._importado('Zeta Gásfiter')
        self.client.force_login(self.staff)
        html = self.client.get(self.URL).content.decode()
        self.assertIn('Gásfiter Pérez', html)
        self.assertNotIn('Zeta Gásfiter', html)
        self.assertIn('href="https://web.whatsapp.com/send?phone=56987654321&amp;text=Hola%2C%20c', html)
        self.assertIn('target="_blank" rel="noopener" data-abrir data-primero', html)
        self.assertNotIn('whatsapp://', html)
        url = urlparse(invitar.url_web(p))
        texto = parse_qs(url.query)['text'][0]
        self.assertIn('Gásfiter Pérez', texto)
        # El enlace se lee limpio en el WhatsApp: sin %2F.
        self.assertIn(f'https://serviplace.cl{reverse("accounts:register")}?next=/prestadores/{p.slug}/', texto)
        self.assertNotIn('+', invitar.url_web(p))
        p.refresh_from_db()
        self.assertIsNone(p.invitado_a_reclamar_en)

    def test_ya_lo_mande_lo_marca_y_pasa_al_siguiente(self):
        p = self._importado('Alfa Gásfiter')
        self._importado('Beta Gásfiter', whatsapp_number='56911112222')
        self.client.force_login(self.staff)
        r = self.client.post(self.URL, {'accion': 'enviado', 'perfil': p.pk})
        self.assertEqual(r['Location'], self.URL)
        p.refresh_from_db()
        marca = p.invitado_a_reclamar_en
        self.assertIsNotNone(marca)
        html = self.client.get(self.URL).content.decode()
        self.assertIn('Beta Gásfiter', html)
        self.assertNotIn('Alfa Gásfiter', html)
        self.client.post(self.URL, {'accion': 'enviado', 'perfil': p.pk})
        p.refresh_from_db()
        self.assertEqual(p.invitado_a_reclamar_en, marca)

    def test_saltar_no_lo_marca_y_no_vuelve_hoy(self):
        p = self._importado('Alfa Gásfiter')
        self._importado('Beta Gásfiter', whatsapp_number='56911112222')
        self.client.force_login(self.staff)
        self.client.post(self.URL, {'accion': 'saltar', 'perfil': p.pk})
        p.refresh_from_db()
        self.assertIsNone(p.invitado_a_reclamar_en)
        html = self.client.get(self.URL).content.decode()
        self.assertIn('Beta Gásfiter', html)
        self.assertNotIn('Alfa Gásfiter', html)

    def test_no_escribirle_lo_saca_para_siempre(self):
        p = self._importado('No quiere')
        self.client.force_login(self.staff)
        self.client.post(self.URL, {'accion': 'no_contactar', 'perfil': p.pk})
        self.client.post(self.URL, {'accion': 'enviado', 'perfil': p.pk})
        p.refresh_from_db()
        self.assertTrue(p.no_contactar)
        self.assertIsNone(p.invitado_a_reclamar_en)
        self.assertNotIn('href="https://web.whatsapp.com', self.client.get(self.URL).content.decode())

    def test_pasado_el_tope_del_dia_no_muestra_a_nadie(self):
        for i in range(invitar.TOPE_DIARIO):
            self._importado(f'Invitado {i}', invitado_a_reclamar_en=timezone.now())
        self._importado('Uno más')
        self.client.force_login(self.staff)
        html = self.client.get(self.URL).content.decode()
        self.assertIn('Listo por hoy', html)
        self.assertNotIn('Uno más', html)
        self.assertNotIn('href="https://web.whatsapp.com', html)

    def test_la_lista_enlaza_al_modo_rafaga_con_el_filtro(self):
        self.client.force_login(self.staff)
        html = self.client.get(reverse('accounts:invitar') + '?comuna=maipu').content.decode()
        self.assertIn(f'href="{self.URL}?comuna=maipu"', html)


class AyudaAQuienNoTerminoSuFicha(Base):

    def test_el_whatsapp_y_el_correo_le_piden_el_cv_sin_signo_de_apertura(self):
        nuevo = User.objects.create_user('maria', email='maria@example.cl', password=CLAVE)
        UserProfile.objects.filter(user=nuevo).update(whatsapp='+56 9 1234 5678')
        self.client.force_login(self.staff)
        html = self.client.get(reverse('accounts:comprobaciones')).content.decode()
        inicio = html.index('href="https://wa.me/56912345678?text=')
        texto = parse_qs(urlparse(html[inicio + 6:html.index('"', inicio + 6)].replace('&amp;', '&')).query)['text'][0]
        self.assertIn('mándame por acá tu CV', texto)
        self.assertNotIn('¿', texto)
        self.assertIn('href="mailto:maria@example.cl?subject=Tu%20ficha%20en%20ServiPlace&amp;body=', html)
