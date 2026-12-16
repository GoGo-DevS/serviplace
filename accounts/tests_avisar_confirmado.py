"""El aviso al profesional cuando se le confirma el WhatsApp (16-12-2026).

Diego: "un mensaje que induzca a que comparta en IG y nos etiquete". Al
confirmar en comprobaciones queda, a un clic, su chat de WhatsApp con el
mensaje escrito; lo manda Diego (nada sale solo). Lo que se protege:

- el link abre el chat de ESE número y lleva su imagen y su ficha;
- el mensaje solo promete lo que el sistema hace (la historia en
  @serviplace.cl solo si marcó la casilla);
- nadie más ve el aviso, y no se arma para fichas sin confirmar.
"""
from io import StringIO
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.views import mensaje_whatsapp_confirmado
from directory.models import Category, Commune, Provider, Region

User = get_user_model()
URL = reverse('accounts:comprobaciones')


@override_settings(SITE_URL='https://serviplace.cl', DEFAULT_CONTACT_WHATSAPP='56911112222')
class AvisoAlConfirmar(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.maipu = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.gasfiteria = Category.objects.get(slug='gasfiteria')
        self.dueno = User.objects.create_user('juan', password='clave-larga-de-verdad-99')
        self.staff = User.objects.create_user('diego', password='clave-larga-de-verdad-99', is_staff=True)

    def _perfil(self, **extra):
        datos = {'business_name': 'Gásfiter Maipú', 'contact_name': 'Juan Pérez', 'whatsapp_number': '56987654321'}
        datos.update(extra)
        return Provider.objects.create(owner=self.dueno, category=self.gasfiteria, commune=self.maipu,
                                       short_description='Gásfiter en Maipú.', is_active=True, **datos)

    def _confirmar(self, p):
        self.client.force_login(self.staff)
        return self.client.post(URL, {'perfil': p.pk, 'sello': 'whatsapp'})

    def _link(self, html):
        inicio = html.index('href="https://wa.me/56987654321?')
        url = html[inicio + 6:html.index('"', inicio + 6)].replace('&amp;', '&')
        return urlparse(url), parse_qs(urlparse(url).query)['text'][0]

    def test_al_confirmar_queda_su_chat_con_el_mensaje_escrito(self):
        p = self._perfil()
        r = self._confirmar(p)
        self.assertEqual(r['Location'], f'{URL}?avisar={p.pk}#avisar')
        html = self.client.get(r['Location']).content.decode()
        self.assertIn('Avísale a Gásfiter Maipú', html)
        url, texto = self._link(html)
        self.assertEqual(url.netloc + url.path, 'wa.me/56987654321', 'el aviso tiene que ir al número confirmado')
        p.refresh_from_db()
        self.assertTrue(texto.startswith('Hola Juan!'))
        self.assertIn('@serviplace.cl', texto)
        self.assertIn(f'https://serviplace.cl{p.url_historia}', texto)
        self.assertIn(p.enlace_historia, texto)
        self.assertIn('sale antes en los listados', texto)

    def test_con_la_casilla_le_dice_que_sale_en_nuestras_historias_con_su_arroba(self):
        texto = mensaje_whatsapp_confirmado(self._perfil(historia_ig_autorizada=True, instagram='juan.gasfiter'))
        self.assertIn('va a salir en las historias de @serviplace.cl con tu @juan.gasfiter etiquetado', texto)
        self.assertNotIn('marca la casilla de Instagram', texto)
        sin_ig = mensaje_whatsapp_confirmado(self._perfil(business_name='Otro', historia_ig_autorizada=True))
        self.assertIn('va a salir en las historias de @serviplace.cl.', sin_ig)
        self.assertNotIn('etiquetado', sin_ig)

    def test_sin_la_casilla_no_le_promete_la_historia_y_lo_invita_a_marcarla(self):
        p = self._perfil()
        texto = mensaje_whatsapp_confirmado(p)
        self.assertNotIn('va a salir', texto)
        self.assertIn(f'marca la casilla de Instagram al editar tu ficha: https://serviplace.cl'
                      f'{reverse("accounts:provider_edit", args=[p.slug])}', texto)

    def test_saluda_por_el_nombre_solo_si_es_de_una_persona(self):
        # 16-12-2026: a Casa Ain Wellness le llegó "Hola Casa!".
        casos = [('Alvaro Kaula', 'Casa Ain Wellness', 'Hola Alvaro!'),
                 ('Casa Ain', 'Casa Ain Wellness', 'Hola!'),
                 ('Casa Ain Wellness', 'Casa Ain Wellness', 'Hola!'),
                 ('', 'Gásfiter Maipú', 'Hola!')]
        for contacto, negocio, saludo in casos:
            texto = mensaje_whatsapp_confirmado(self._perfil(contact_name=contacto, business_name=negocio))
            self.assertTrue(texto.startswith(f'{saludo} Gracias por escribirnos.'), (contacto, texto[:30]))

    def test_el_texto_no_lleva_signos_de_apertura_ni_emojis_que_wa_me_pierde(self):
        texto = mensaje_whatsapp_confirmado(self._perfil(historia_ig_autorizada=True, instagram='juan.gasfiter'))
        for signo in ('¿', '¡', '«', '»'):
            self.assertNotIn(signo, texto)
        # WhatsApp Web se comió el 🙌 del link wa.me: nada fuera del plano básico de Unicode.
        self.assertEqual([c for c in texto if ord(c) > 0xFFFF], [])

    def test_no_se_arma_para_fichas_sin_confirmar_ni_con_numero_invalido(self):
        sin_confirmar = self._perfil()
        self.client.force_login(self.staff)
        html = self.client.get(f'{URL}?avisar={sin_confirmar.pk}').content.decode()
        self.assertNotIn('Avísale a', html)
        malo = self._perfil(business_name='Número raro', whatsapp_number='22334455')
        r = self._confirmar(malo)
        self.assertNotIn('Avísale a', self.client.get(r['Location']).content.decode())
        self.assertEqual(self.client.get(f'{URL}?avisar=abc').status_code, 200)

    def test_el_aviso_no_lo_ve_quien_no_es_staff(self):
        p = self._perfil()
        self._confirmar(p)
        self.client.force_login(self.dueno)
        r = self.client.get(f'{URL}?avisar={p.pk}')
        self.assertEqual(r.status_code, 404)
        self.assertNotIn('wa.me/56987654321', r.content.decode())

    def test_el_cuadro_de_compartir_pide_etiquetarnos_menos_en_el_de_serviplace(self):
        p = self._perfil()
        self.assertContains(self.client.get(p.get_absolute_url()), 'Etiquétanos @serviplace.cl')
        self.client.force_login(self.dueno)
        self.assertContains(self.client.get(reverse('accounts:dashboard')), 'Etiquétanos @serviplace.cl')
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(reverse('accounts:historias')), 'Etiquétanos @serviplace.cl')
