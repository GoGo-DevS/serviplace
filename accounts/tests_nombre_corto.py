"""El nombre de la ficha es un nombre, no la presentación (27-11-2026).

Una ficha quedó con "Mi nombre es ... soy personal trainer y ofrezco ..." como
nombre: así salió en el título de Google, en la URL y en la historia de
Instagram. Las pruebas cubren las dos caras: lo que debe frenar y lo que NO
(los formatos de nombre que ya existen en las fichas publicadas).
"""
import time
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.forms import NOMBRE_ERROR, nombre_parece_presentacion
from core.antispam import HONEYPOT_FIELD, TIMESTAMP_FIELD
from directory.models import Category, Commune, Provider, Region

User = get_user_model()


class ReglaDelNombre(SimpleTestCase):

    def test_frena_presentaciones(self):
        for texto in [
            'Mi nombre es Pedro soy gásfiter y ofrezco reparaciones a domicilio',
            'mi nombre es Ana',
            'Me llamo Jorge, electricista',
            'Hola, hago tortas personalizadas',
            'Ofrezco clases de inglés online para niños',
            'Pintura Rojas: ofrecemos pintura interior y exterior',
            'Clases de matemáticas física química y lenguaje para todos los niveles en Maipú',  # 13 palabras
            'A' * 91,
        ]:
            with self.subTest(texto=texto):
                self.assertTrue(nombre_parece_presentacion(texto))

    def test_deja_pasar_los_nombres_de_verdad(self):
        for texto in [
            'Camila Rojas Kinesiología',
            'Gasfitería Pérez',
            'Centro de salud integral smile',
            'Paula Fuentes | Asesoría en formalización y gestión de emprendimientos (Temuco)',  # 82, 11 palabras
            'Andrea Soto Asesora de Imagen y Maquilladora Pro',
            'Soy Natural Cosmética',  # marca que empieza con "Soy"
            'Rodrigo Pérez | Midnight Studio',
        ]:
            with self.subTest(texto=texto):
                self.assertFalse(nombre_parece_presentacion(texto))

    def test_los_espacios_repetidos_no_cuentan_como_largo(self):
        self.assertFalse(nombre_parece_presentacion('Gasfitería' + ' ' * 120 + 'Pérez'))


class AlPublicar(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.comuna = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.user = User.objects.create_user('ana', password='clave-larga-de-verdad-99')
        self.client.force_login(self.user)

    def _publicar(self, nombre):
        return self.client.post(reverse('accounts:provider_create'), {
            'business_name': nombre, 'contact_name': 'Ana Rojas',
            'category': Category.objects.get(slug='contabilidad').pk, 'commune': self.comuna.pk,
            'sector': 'Centro', 'short_description': 'Contabilidad para pymes y emprendedores.',
            'description': 'Llevo la contabilidad de pymes, declaraciones mensuales y renta.',
            'phone': '+56 9 1111 2222', 'whatsapp_number': '+56 9 1111 2222',
            TIMESTAMP_FIELD: signing.dumps(int(time.time()) - 60, salt='antispam'), HONEYPOT_FIELD: '',
        })

    def test_una_presentacion_vuelve_con_el_error_en_el_nombre(self):
        r = self._publicar('Mi nombre es Ana soy contadora y ofrezco contabilidad para pymes')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Provider.objects.count(), 0)
        self.assertEqual(r.context['form'].errors['business_name'], [NOMBRE_ERROR])
        self.assertIn('Aquí va solo tu nombre o el de tu negocio', r.content.decode())

    def test_un_nombre_normal_publica(self):
        r = self._publicar('Ana Rojas Contabilidad')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Provider.objects.get().business_name, 'Ana Rojas Contabilidad')
