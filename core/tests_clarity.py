"""Microsoft Clarity (27-11-2026): la alternativa gratis a Hotjar del reel de las
"5 herramientas SEO". Misma regla que GA4: sin CLARITY_ID no se carga nada, lo
privado no se mide, las visitas de Diego no cuentan y la privacidad lo dice.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

User = get_user_model()
ID = 'abc123prueba'


class Clarity(TestCase):

    @override_settings(CLARITY_ID='')
    def test_sin_id_no_hay_script_ni_aviso(self):
        self.assertNotIn('clarity.ms', self.client.get('/').content.decode())
        self.assertNotIn('Microsoft Clarity', self.client.get('/privacidad/').content.decode())

    @override_settings(CLARITY_ID=ID)
    def test_con_id_se_carga_diferido_y_la_privacidad_lo_cuenta(self):
        h = self.client.get('/').content.decode()
        self.assertIn('https://www.clarity.ms/tag/', h)
        self.assertIn(f"(window, '{ID}')", h)
        privacidad = self.client.get('/privacidad/').content.decode()
        self.assertIn('Microsoft Clarity', privacidad)
        self.assertIn('<strong>Microsoft</strong> (Clarity', privacidad)

    @override_settings(CLARITY_ID=ID)
    def test_lo_privado_y_el_staff_no_se_miden(self):
        User.objects.create_user('ana', password='clave-larga-de-verdad-99')
        self.client.login(username='ana', password='clave-larga-de-verdad-99')
        self.assertNotIn('clarity.ms', self.client.get('/cuenta/dashboard/', follow=True).content.decode())
        self.client.logout()
        User.objects.create_user('diego', password='clave-larga-de-verdad-99', is_staff=True)
        self.client.login(username='diego', password='clave-larga-de-verdad-99')
        self.assertNotIn('clarity.ms', self.client.get('/').content.decode())

    @override_settings(CLARITY_ID="x'; alert(1); '")
    def test_el_id_no_rompe_el_script(self):
        h = self.client.get('/').content.decode()
        self.assertNotIn("alert(1); '')", h)
        self.assertIn('\\u0027', h)
