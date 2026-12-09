"""Quien publica su ficha llega a ella con el cuadro de la historia abierto (09-12-2026).

Diego: "hay que guiar al usuario que cuando se inscriba comparta la tarjeta en
IG". La ficha recién publicada le abre al dueño, una sola vez, el cuadro de la
historia de Instagram; y mientras sea el dueño ve un bloque que le dice para
qué sirve compartirla. Una visita no ve nada de eso.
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

AUTO = "document.querySelector('[data-compartir-duenio] [data-historia-abrir]')"
BLOQUE = 'data-compartir-duenio'


class CompartirAlPublicar(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.comuna = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.user = User.objects.create_user('ana', password='clave-larga-de-verdad-99')
        self.client.force_login(self.user)

    def _publicar(self):
        return self.client.post(reverse('accounts:provider_create'), {
            'business_name': 'Ana Rojas Contabilidad', 'contact_name': 'Ana Rojas',
            'category': Category.objects.get(slug='contabilidad').pk, 'commune': self.comuna.pk,
            'sector': 'Centro', 'short_description': 'Contabilidad para pymes y emprendedores.',
            'description': 'Llevo la contabilidad de pymes, declaraciones mensuales y renta.',
            'phone': '+56 9 1111 2222', 'whatsapp_number': '+56 9 1111 2222',
            TIMESTAMP_FIELD: signing.dumps(int(time.time()) - 60, salt='antispam'), HONEYPOT_FIELD: '',
        })

    def test_al_publicar_la_ficha_abre_el_cuadro_de_la_historia(self):
        r = self._publicar()
        provider = Provider.objects.get()
        self.assertTrue(provider.is_active)
        self.assertRedirects(r, provider.get_absolute_url(), fetch_redirect_response=False)
        html = self.client.get(provider.get_absolute_url()).content.decode()
        self.assertIn(AUTO, html)
        self.assertIn(BLOQUE, html)  # el botón que el script toca
        self.assertIn('Tu ficha ya está publicada. Ahora compártela en tu historia', html)
        self.assertIn('data-ga-origen="publicado"', html)
        self.assertIn('Compártelo en tu historia de Instagram', html)  # el aviso de arriba

    def test_se_abre_una_sola_vez(self):
        self._publicar()
        url = Provider.objects.get().get_absolute_url()
        self.client.get(url)
        html = self.client.get(url).content.decode()
        self.assertNotIn(AUTO, html)
        self.assertNotIn('data-ga-origen="publicado"', html)
        self.assertIn(BLOQUE, html)  # el botón del dueño sigue ahí

    def test_no_se_abre_en_otra_ficha(self):
        self._publicar()
        otra = Provider.objects.create(
            business_name='Otra Contadora', contact_name='Bea', owner=self.user,
            category=Category.objects.get(slug='contabilidad'), commune=self.comuna, sector='Centro',
            short_description='Contabilidad.', description='Contabilidad.', phone='+56 9 3333 4444',
            whatsapp_number='+56 9 3333 4444', is_active=True)
        self.assertNotIn(AUTO, self.client.get(otra.get_absolute_url()).content.decode())
        # La de verdad sigue esperando su primera visita.
        self.assertIn(AUTO, self.client.get(Provider.objects.get(business_name='Ana Rojas Contabilidad')
                                            .get_absolute_url()).content.decode())

    def test_una_visita_no_ve_el_bloque_del_duenio(self):
        self._publicar()
        url = Provider.objects.get().get_absolute_url()
        self.client.logout()
        html = self.client.get(url).content.decode()
        self.assertNotIn(BLOQUE, html)
        self.assertNotIn(AUTO, html)
        self.assertIn('Compartir en tu historia', html)  # el botón para cualquiera sigue

    def test_otro_usuario_no_ve_el_bloque_del_duenio(self):
        self._publicar()
        url = Provider.objects.get().get_absolute_url()
        self.client.force_login(User.objects.create_user('beto', password='otra-clave-larga-99'))
        self.assertNotIn(BLOQUE, self.client.get(url).content.decode())
