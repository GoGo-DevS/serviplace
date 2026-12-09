"""Quien elige que le escriban por correo no muestra su número (09-12-2026).

Antonio, en el grupo Networking TI Chile: "sería ideal tener el número de
WhatsApp en privado, que el único contacto sea por correo". Diego: que cada uno
elija. Con 'correo' el teléfono y el WhatsApp no salen en ninguna parte pública:
ni en la ficha, ni en la tarjeta del listado, ni en el JSON-LD, ni por la ruta
/whatsapp/, que antes redirigía a wa.me con el número.

Cada prueba de "no aparece" tiene su control con WhatsApp, donde el mismo
número SÍ aparece: así una prueba no puede pasar porque la página no muestra
números en general.
"""
import time
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from core.antispam import HONEYPOT_FIELD, TIMESTAMP_FIELD
from directory.models import Category, Commune, Provider, Region

User = get_user_model()

TELEFONO = '+56 9 7531 9864'
FORMAS_DEL_NUMERO = ('7531 9864', '75319864', '56975319864')
CORREO = 'antonio.vega@example.com'


class ContactoPorCorreo(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.comuna = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.categoria = Category.objects.get(slug='contabilidad')
        self.duenio = User.objects.create_user('antonio', password='clave-larga-de-verdad-99')
        self.provider = Provider.objects.create(
            owner=self.duenio, business_name='Antonio Vega Contabilidad', contact_name='Antonio Vega',
            category=self.categoria, commune=self.comuna, sector='Centro',
            description='Contabilidad para pymes.', short_description='Contabilidad para pymes y emprendedores.',
            phone=TELEFONO, whatsapp_number='56975319864', email=CORREO,
            contacto_por=Provider.CONTACTO_CORREO,
        )
        self.ruta_whatsapp = reverse('directory:whatsapp_redirect', args=[self.provider.slug])

    def _usar_whatsapp(self):
        self.provider.contacto_por = Provider.CONTACTO_WHATSAPP
        self.provider.save()

    def _assert_sin_numero(self, html):
        for forma in FORMAS_DEL_NUMERO:
            self.assertNotIn(forma, html)
        self.assertNotIn(self.ruta_whatsapp, html)

    # --- La ficha -------------------------------------------------------------

    def test_ficha_por_correo_no_muestra_el_numero(self):
        html = self.client.get(self.provider.get_absolute_url()).content.decode()
        self._assert_sin_numero(html)
        self.assertNotIn('"telephone"', html)  # JSON-LD
        self.assertIn(f'href="mailto:{CORREO}?subject=', html)
        self.assertIn('data-ga="contacto_correo"', html)
        self.assertIn('Escribir por correo', html)

    def test_control_ficha_por_whatsapp_si_muestra_el_numero(self):
        self._usar_whatsapp()
        html = self.client.get(self.provider.get_absolute_url()).content.decode()
        self.assertIn(TELEFONO, html)
        self.assertIn(self.ruta_whatsapp, html)
        self.assertIn('"telephone"', html)
        self.assertNotIn('mailto:', html)

    # --- La tarjeta del listado -----------------------------------------------

    def test_tarjeta_por_correo_no_lleva_a_whatsapp(self):
        html = self.client.get(reverse('directory:listado_rubro', args=['contabilidad'])).content.decode()
        self.assertIn('Antonio Vega Contabilidad', html)
        self._assert_sin_numero(html)
        self.assertIn(f'href="mailto:{CORREO}?subject=', html)

    def test_control_tarjeta_por_whatsapp(self):
        self._usar_whatsapp()
        html = self.client.get(reverse('directory:listado_rubro', args=['contabilidad'])).content.decode()
        self.assertIn(self.ruta_whatsapp, html)
        self.assertNotIn('mailto:', html)

    # --- La ruta /whatsapp/ ---------------------------------------------------

    def test_ruta_whatsapp_no_entrega_el_numero(self):
        r = self.client.get(self.ruta_whatsapp)
        self.assertRedirects(r, self.provider.get_absolute_url(), fetch_redirect_response=False)
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.whatsapp_clicks_count, 0)

    def test_control_ruta_whatsapp_con_whatsapp(self):
        self._usar_whatsapp()
        r = self.client.get(self.ruta_whatsapp, HTTP_USER_AGENT='Mozilla/5.0 (Linux; Android 14)')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('https://wa.me/56975319864'))

    # --- El formulario --------------------------------------------------------

    def _datos(self, **extra):
        datos = {
            'business_name': 'Pedro Soto Contabilidad', 'contact_name': 'Pedro Soto',
            'category': self.categoria.pk, 'commune': self.comuna.pk,
            'sector': 'Centro', 'short_description': 'Contabilidad para pymes y emprendedores.',
            'description': 'Llevo la contabilidad de pymes, declaraciones mensuales y renta.',
            'phone': '+56 9 1111 2222', 'whatsapp_number': '+56 9 1111 2222',
            TIMESTAMP_FIELD: signing.dumps(int(time.time()) - 60, salt='antispam'), HONEYPOT_FIELD: '',
        }
        datos.update(extra)
        return datos

    def test_elegir_correo_sin_correo_no_publica(self):
        self.client.force_login(User.objects.create_user('pedro', password='clave-larga-de-verdad-99'))
        r = self.client.post(reverse('accounts:provider_create'), self._datos(contacto_por='correo'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Para que te escriban por correo, escribe tu correo.')
        self.assertFalse(Provider.objects.filter(business_name='Pedro Soto Contabilidad').exists())

    def test_elegir_correo_con_correo_publica_por_correo(self):
        self.client.force_login(User.objects.create_user('pedro', password='clave-larga-de-verdad-99'))
        self.client.post(reverse('accounts:provider_create'),
                         self._datos(contacto_por='correo', email='pedro@example.com'))
        self.assertEqual(Provider.objects.get(business_name='Pedro Soto Contabilidad').contacto_por, 'correo')

    def test_sin_elegir_queda_whatsapp(self):
        self.client.force_login(User.objects.create_user('pedro', password='clave-larga-de-verdad-99'))
        self.client.post(reverse('accounts:provider_create'), self._datos())
        self.assertEqual(Provider.objects.get(business_name='Pedro Soto Contabilidad').contacto_por, 'whatsapp')

    def test_editar_sin_el_campo_conserva_lo_elegido(self):
        self.client.force_login(self.duenio)
        datos = self._datos(business_name='Antonio Vega Contabilidad', email=CORREO)
        r = self.client.post(reverse('accounts:provider_edit', args=[self.provider.slug]), datos)
        self.assertEqual(r.status_code, 302)
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.contacto_por, 'correo')
