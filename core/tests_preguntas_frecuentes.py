"""/preguntas-frecuentes/ (27-11-2026).

ChatGPT es la principal fuente de profesionales nuevos y entraba por los términos
de uso buscando si ServiPlace es gratis o cobra comisión. Se prueba que la página
lo responda a la vista, que el FAQPage sea exactamente lo que se ve, que no
invente nada (sin precios) y que los asistentes la encuentren (llms.txt, sitemap,
pie de página y términos).
"""
import html
import json
import re

from django.test import TestCase
from django.urls import reverse

from core.preguntas_frecuentes import PREGUNTAS

URL = '/preguntas-frecuentes/'


def jsonld(texto):
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', texto, re.S)]


class PreguntasFrecuentes(TestCase):

    def setUp(self):
        self.r = self.client.get(URL)
        self.h = self.r.content.decode()

    def test_responde_y_contesta_lo_que_busca_chatgpt(self):
        self.assertEqual(self.r.status_code, 200)
        self.assertEqual(reverse('core:preguntas_frecuentes'), URL)
        self.assertIn('<h1 class="h2 mt-3 mb-2">Preguntas frecuentes sobre ServiPlace</h1>', self.h)
        for pregunta in ('¿ServiPlace es gratis?', '¿ServiPlace cobra comisión?', '¿Cómo contacto a un profesional?'):
            self.assertIn(f'>{pregunta}</h2>', self.h)
        self.assertIn('no cobra comisión', html.unescape(self.h))

    def test_el_faq_del_schema_es_el_que_se_ve(self):
        faq = next(b for b in jsonld(self.h) if b.get('@type') == 'FAQPage')
        self.assertEqual(len(faq['mainEntity']), len(PREGUNTAS))
        visible = html.unescape(self.h)
        for item in faq['mainEntity']:
            # En su <h2> y su <p>, no en cualquier parte: el JSON-LD también trae el texto.
            self.assertIn(f">{item['name']}</h2>", visible)
            self.assertIn(f"<p class=\"mb-1\">{item['acceptedAnswer']['text']}</p>", visible)
        miga = next(b for b in jsonld(self.h) if b.get('@type') == 'BreadcrumbList')
        self.assertEqual([i['name'] for i in miga['itemListElement']], ['Inicio', 'Preguntas frecuentes'])

    def test_title_y_description(self):
        titulo = html.unescape(re.search(r'<title>(.*?)</title>', self.h, re.S).group(1))
        self.assertIn('gratis y sin comisión', titulo)
        self.assertLessEqual(len(titulo), 70)
        descripcion = html.unescape(re.search(r'<meta name="description" content="(.*?)">', self.h).group(1))
        self.assertTrue(70 <= len(descripcion) <= 160, len(descripcion))

    def test_no_inventa_precios(self):
        texto = json.dumps(PREGUNTAS, ensure_ascii=False)
        self.assertNotIn('$', texto, 'un precio sin fuente es el error más caro (G-01)')
        self.assertNotIn('¡', texto)

    def test_cada_enlace_de_respuesta_existe(self):
        for _, _, enlaces in PREGUNTAS:
            for _, nombre in enlaces:
                destino = reverse(nombre)
                self.assertIn(f'href="{destino}"', self.h)
                self.assertIn(self.client.get(destino).status_code, (200, 302), destino)

    def test_los_asistentes_y_google_la_encuentran(self):
        llms = self.client.get('/llms.txt').content.decode()
        self.assertIn(f'[Preguntas frecuentes](http', llms)
        self.assertIn(URL, llms)
        # Arriba, antes del listado de rubros: es lo primero que se lee.
        self.assertLess(llms.index(URL), llms.index('## Buscar un profesional'))
        self.assertIn(URL, self.client.get('/sitemap.xml').content.decode())
        terminos = self.client.get(reverse('core:terms')).content.decode()
        self.assertIn(f'href="{URL}"', terminos)
        portada = self.client.get('/').content.decode()
        self.assertIn(f'<a href="{URL}">Preguntas frecuentes</a>', portada)
