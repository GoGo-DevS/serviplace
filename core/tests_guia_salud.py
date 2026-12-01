"""Guía de salud (tanda SEO del 01-12-2026): que responda «cómo saber si un médico
está registrado» sin perder lo que ya le trae impresiones.

Es la página con más impresiones del sitio (374 en 28 días, posición 15,5). La
línea base por consulta, tomada ANTES del cambio, está en GoGoCRM:
docs/seo-semanal/2026-12-01/datos/serviplace-linea-base-guia-salud.json. Las
consultas visibles con impresiones hablan de «médico» (47), «profesional(es) de
la salud» y «registro de profesionales» (25), RNPI y Superintendencia (10) y
«enfermera» (7). Por eso el title y el H1 suman «médico» y conservan «registro»,
«profesional(es) de (la) salud» y «registrado».

Al revés (01-12-2026), copiando solo este archivo sobre el código anterior:
- sobre b10b2da (SP-20 rebasado, el commit de abajo): fallan 11 de 12; pasa solo
  la de las guías sin preguntas, que es una guarda;
- sobre origin/main (7f9af4d): fallan 10 de 12; también pasa la de "cada listado
  enlazado es indexable", porque ahí no existe el umbral y nada lleva noindex;
- con `igual_a` antes que los listados propios en
  indexables.destinos_indexables_por_rubro: falla la de un perfil con dos rubros
  (y directory/tests_rubros, la del suegro).
"""
import html
import json
import re
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from core.guias import GUIAS, POR_SLUG
from directory.models import Category, Commune, Provider, Region

User = get_user_model()
SLUG = 'verificar-registro-profesional-de-salud'


def _jsonld(texto):
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', texto, re.S)]


def _robots(texto):
    m = re.search(r'<meta name="robots" content="([^"]*)">', texto.split('</head>')[0])
    return m.group(1) if m else ''


class Base(TestCase):
    def setUp(self):
        region = Region.objects.create(name='Región Metropolitana de Santiago', slug='rm', is_active=True)
        self.maipu = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.dueno = User.objects.create_user('dueno', password='clave-larga-de-verdad-99')

    def _guia(self):
        r = self.client.get(reverse('core:guia', args=[SLUG]))
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def _perfil(self, nombre, slug_rubro):
        return Provider.objects.create(
            business_name=nombre, contact_name='Ana', category=Category.objects.get(slug=slug_rubro),
            commune=self.maipu, sector='Centro', description='Descripción del servicio.',
            short_description='Resumen corto.', phone='+56 9 1111 2222', whatsapp_number='56911112222',
            is_active=True, owner=self.dueno)


class TitleH1Meta(Base):

    def test_title_suma_medico_y_conserva_registro_y_profesionales_de_salud(self):
        h = self._guia()
        titulo = html.unescape(re.search(r'<title>(.*?)</title>', h, re.S).group(1).strip())
        self.assertLessEqual(len(titulo), 60, titulo)
        bajo = titulo.lower()
        for palabra in ('médico', 'registro', 'profesionales de salud'):
            self.assertIn(palabra, bajo, titulo)

    def test_h1_responde_como_saber_si_un_medico_esta_registrado(self):
        h = self._guia()
        h1 = html.unescape(re.search(r'<h1[^>]*>(.*?)</h1>', h, re.S).group(1))
        self.assertIn('Cómo saber si un médico', h1)
        self.assertIn('profesional de la salud', h1)
        self.assertIn('está registrado', h1)

    def test_meta_con_nombre_rut_y_superintendencia(self):
        h = self._guia()
        meta = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', h).group(1))
        self.assertLessEqual(len(meta), 155, meta)
        for texto in ('nombre o RUT', 'Superintendencia de Salud', 'médico', 'registrado'):
            self.assertIn(texto, meta)


class BloqueBuscar(Base):

    def test_buscar_por_nombre_o_rut_va_arriba_con_el_enlace_oficial(self):
        h = self._guia()
        inicio = h.index('<h2>Buscar a un médico por nombre o por RUT</h2>')
        # Antes del paso a paso, y es lo primero después de la introducción.
        self.assertLess(inicio, h.index('<h2>Cómo buscar en el registro, paso a paso</h2>'))
        self.assertLess(inicio, h.index('<h2>Por qué vale la pena revisarlo</h2>'))
        bloque = h[inicio:h.index('<h2>Por qué vale la pena revisarlo</h2>')]
        self.assertIn('href="https://rnpi.superdesalud.gob.cl/"', bloque)
        self.assertIn('casilla «Buscar»', bloque)
        self.assertIn('<h3>Qué muestra la ficha del registro</h3>', bloque)


class PreguntasVisibles(Base):

    def test_el_faqpage_es_exactamente_lo_que_se_ve(self):
        h = self._guia()
        faq = next(b for b in _jsonld(h) if b.get('@type') == 'FAQPage')
        esquema = [(q['name'], q['acceptedAnswer']['text']) for q in faq['mainEntity']]
        self.assertEqual(esquema, [tuple(p) for p in POR_SLUG[SLUG]['preguntas']])
        visible = html.unescape(h.split('<section class="guia-preguntas">', 1)[1].split('</section>', 1)[0])
        for pregunta, respuesta in esquema:
            # En su <h3> y su <p>, no en cualquier parte: el JSON-LD también trae el texto.
            self.assertIn(f'<h3>{pregunta}</h3>', visible)
            self.assertIn(f'<p>{respuesta}</p>', visible)

    def test_las_tres_preguntas_del_plan(self):
        preguntas = [p for p, _ in POR_SLUG[SLUG]['preguntas']]
        self.assertEqual(preguntas, ['¿Cómo busco a un médico por nombre?', '¿Qué hago si no aparece?',
                                     '¿El registro sirve para psicólogos y enfermeras?'])
        texto = json.dumps(POR_SLUG[SLUG]['preguntas'], ensure_ascii=False)
        self.assertNotIn('$', texto, 'nada de precios en una guía (G-01)')
        self.assertNotIn('¡', texto)

    def test_las_guias_sin_preguntas_no_llevan_faqpage(self):
        for g in GUIAS:
            if g.get('preguntas'):
                continue
            h = self.client.get(reverse('core:guia', args=[g['slug']])).content.decode()
            self.assertFalse([b for b in _jsonld(h) if b.get('@type') == 'FAQPage'], g['slug'])
            self.assertNotIn('class="guia-preguntas"', h, g['slug'])


@override_settings(MIN_PERFILES_INDEXAR=2)
class EnlacesALosListados(Base):
    """Una kinesióloga sola en Maipú (bajo el umbral: su listado lleva noindex) y
    dos psicólogas en Maipú (/servicios/psicologia/ muestra lo mismo que
    /servicios/psicologia/maipu/: SP-20 indexa el de la comuna)."""

    def setUp(self):
        super().setUp()
        self._perfil('Kine Maipú', 'kinesiologia')
        self._perfil('Psicóloga Uno', 'psicologia')
        self._perfil('Psicóloga Dos', 'psicologia')

    def _lateral(self):
        h = self._guia()
        return h.split('<ul class="guia-rubros">', 1)[1].split('</ul>', 1)[0]

    def test_no_enlaza_un_listado_con_noindex(self):
        lateral = self._lateral()
        self.assertNotIn('href="/servicios/kinesiologia/"', lateral)
        self.assertNotIn('href="/servicios/psicologia/"', lateral)
        self.assertIn('href="/servicios/psicologia/maipu/"', lateral)

    def test_cada_listado_enlazado_responde_y_es_indexable(self):
        hrefs = re.findall(r'href="([^"]+)"', self._lateral())
        self.assertTrue(hrefs)
        for href in hrefs:
            r = self.client.get(href)
            self.assertEqual(r.status_code, 200, href)
            self.assertNotIn('noindex', _robots(r.content.decode()), href)

    def test_sin_listados_indexables_no_queda_una_lista_vacia(self):
        Provider.objects.exclude(business_name='Kine Maipú').delete()
        self.assertNotIn('<ul class="guia-rubros">', self._guia())


@override_settings(MIN_PERFILES_INDEXAR=1)
class UnPerfilConDosRubros(Base):
    """Una kinesióloga que también ofrece psicología: SP-20 deja indexables
    /servicios/kinesiologia/maipu/ y /servicios/psicologia/maipu/ (mismo
    conjunto, dos búsquedas distintas). Cada rubro tiene que enlazar SU listado:
    con `igual_a` los dos apuntaban al primero por orden alfabético."""

    def test_cada_rubro_enlaza_su_propio_listado_por_comuna(self):
        p = self._perfil('Kine y Psico Maipú', 'kinesiologia')
        p.otras_categorias.add(Category.objects.get(slug='psicologia'))
        h = self._guia()
        lateral = h.split('<ul class="guia-rubros">', 1)[1].split('</ul>', 1)[0]
        self.assertIn('href="/servicios/kinesiologia/maipu/"', lateral)
        self.assertIn('href="/servicios/psicologia/maipu/"', lateral)
        self.assertNotIn('href="/servicios/psicologia/"', lateral)


class DeVueltaALaGuia(Base):

    def test_preguntas_frecuentes_enlaza_la_guia(self):
        h = self.client.get(reverse('core:preguntas_frecuentes')).content.decode()
        self.assertIn(f'href="{reverse("core:guia", args=[SLUG])}"', h)
