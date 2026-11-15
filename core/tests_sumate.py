"""`/sumate/` (15-11-2026): el enlace que se comparte para invitar negocios.

Antes un negocio sin cuenta terminaba en "Iniciar sesión" (publicar exige
sesión). Ahora va al registro, con `next` hacia Publicar y el `ref` de
referidos intacto. Verificación al revés: con la vista anterior, las pruebas
de anónimo fallan porque la redirección apunta a /cuenta/publicar/.
"""
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import UserProfile
from core.antispam import HONEYPOT_FIELD, TIMESTAMP_FIELD

User = get_user_model()


def _sello_viejo(segundos=30):
    """Sello firmado con antigüedad suficiente para no parecer bot (igual que accounts/tests.py)."""
    from django.core import signing
    from django.utils import timezone
    return signing.dumps(timezone.now().timestamp() - segundos)


class SumateLlevaAlRegistro(TestCase):
    def _destino(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        return urlparse(r['Location'])

    def test_sin_cuenta_va_al_registro_y_despues_a_publicar(self):
        destino = self._destino('/sumate/')
        self.assertEqual(destino.path, reverse('accounts:register'))
        self.assertEqual(parse_qs(destino.query)['next'], [reverse('accounts:provider_create')])

    def test_el_codigo_de_referido_llega_al_registro(self):
        destino = self._destino('/sumate/?ref=ABC123')
        self.assertEqual(destino.path, reverse('accounts:register'))
        self.assertEqual(parse_qs(destino.query)['ref'], ['ABC123'])

    def test_con_cuenta_va_directo_a_publicar(self):
        User.objects.create_user('ana', password='clave-larga-de-verdad-99')
        self.client.login(username='ana', password='clave-larga-de-verdad-99')
        self.assertEqual(self._destino('/sumate/').path, reverse('accounts:provider_create'))

    def test_registrarse_desde_sumate_termina_en_publicar_con_el_referido(self):
        """El recorrido completo: /sumate/?ref -> registro -> Publicar, y el referido queda guardado."""
        quien_invita = User.objects.create_user('invita', password='clave-larga-de-verdad-99')
        codigo = UserProfile.objects.get_or_create(user=quien_invita)[0].referral_code
        destino = self._destino(f'/sumate/?ref={codigo}')
        pagina = self.client.get(f'{destino.path}?{destino.query}')
        self.assertEqual(pagina.status_code, 200)
        datos = {'username': 'nuevo', 'email': 'nuevo@example.com',
                 'password1': 'clave-larga-de-verdad-99', 'password2': 'clave-larga-de-verdad-99',
                 TIMESTAMP_FIELD: _sello_viejo(), HONEYPOT_FIELD: ''}
        r = self.client.post(f'{destino.path}?{destino.query}', datos)
        self.assertEqual(r.status_code, 302, getattr(r, 'context', {}) and r.context['form'].errors)
        self.assertEqual(urlparse(r['Location']).path, reverse('accounts:provider_create'))
        nuevo = User.objects.get(username='nuevo')
        self.assertEqual(nuevo.profile.referred_by, quien_invita)


class BotonDelPieSinCuenta(TestCase):
    """El botón "Publicar mi servicio gratis" del pie está en TODAS las páginas.
    Apuntaba a /cuenta/publicar/, que exige sesión: el negocio sin cuenta
    terminaba en "Iniciar sesión". Encontrado en el recorrido móvil del 15-11.
    Verificación al revés: con el pie anterior, la prueba de anónimo falla."""

    def _boton(self):
        html = self.client.get('/sobre-serviplace/').content.decode()
        pie = html.split('<footer', 1)[1]
        inicio = pie.index('Publicar mi servicio gratis')
        etiqueta = pie[pie.rindex('<a ', 0, inicio):inicio]
        return etiqueta.split('href="', 1)[1].split('"', 1)[0]

    def test_sin_cuenta_el_pie_lleva_al_registro(self):
        href = self._boton()
        self.assertEqual(urlparse(href).path, reverse('accounts:register'))

    def test_con_cuenta_el_pie_lleva_a_publicar(self):
        User.objects.create_user('ana', password='clave-larga-de-verdad-99')
        self.client.login(username='ana', password='clave-larga-de-verdad-99')
        self.assertEqual(self._boton(), reverse('accounts:provider_create'))
