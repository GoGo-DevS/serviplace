"""Recuperar la contraseña por correo (19-12-2026). Antes no había cómo: se
pedía por WhatsApp y Diego la cambiaba en el admin."""
import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()
URL = '/cuenta/clave/olvide/'


@override_settings(SITE_URL='https://serviplace.cl')
class RecuperarClave(TestCase):

    def setUp(self):
        cache.clear()
        self.tamara = User.objects.create_user('tamara', email='tamara@example.cl', password='vieja-clave-123')

    def test_llega_el_link_y_con_el_se_crea_una_clave_nueva(self):
        r = self.client.post(URL, {'email': 'Tamara@Example.cl'})
        self.assertRedirects(r, reverse('accounts:clave_enviada'))
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ['tamara@example.cl'])
        self.assertNotIn('¿', correo.subject + correo.body)
        link = re.search(r'https://serviplace\.cl(/cuenta/clave/nueva/\S+/)', correo.body).group(1)
        r = self.client.get(link, follow=True)
        self.assertContains(r, 'Crea tu contraseña nueva')
        r = self.client.post(r.redirect_chain[-1][0], {'new_password1': 'Nueva-Clave-2026!', 'new_password2': 'Nueva-Clave-2026!'})
        self.assertRedirects(r, reverse('accounts:clave_lista'))
        self.tamara.refresh_from_db()
        self.assertTrue(self.tamara.check_password('Nueva-Clave-2026!'))
        # El link sirve una sola vez.
        self.assertContains(self.client.get(link, follow=True), 'Este link ya no sirve')

    def test_un_correo_sin_cuenta_responde_igual_y_no_manda_nada(self):
        r = self.client.post(URL, {'email': 'nadie@example.cl'})
        self.assertRedirects(r, reverse('accounts:clave_enviada'))
        self.assertEqual(len(mail.outbox), 0)

    def test_corta_los_pedidos_en_serie_desde_una_ip(self):
        """Cada correo gasta del cupo diario de Brevo que usa el resumen semanal."""
        for _ in range(8):
            self.client.post(URL, {'email': 'tamara@example.cl'})
        self.assertEqual(len(mail.outbox), 5)

    def test_el_login_lleva_a_recuperarla(self):
        self.assertContains(self.client.get(reverse('accounts:login')), f'href="{URL}"')
