"""SP-09 — Enlaces rastreables desde /servicios/ y los grupos (15-11-2026).

Lo que se vio en vivo el 15-11: /servicios/ y /servicios/hogar-y-oficios/ solo
enlazaban a los otros grupos. A los rubros y comunas se llegaba por el filtro
(un formulario), que Google no envía. Ahora el hub enlaza con <a href> a los
listados indexables, la MISMA lista que el sitemap (directory/indexables.py).

Verificación al revés: sin el bloque del hub, las pruebas de enlaces fallan
(no hay ningún <a> a /servicios/gasfiteria/ ni a /servicios/en/maipu/).
"""
import re

from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from directory.models import Category, Commune
from directory.tests_seo import Base

MARCA_HUB = 'aria-label="Explorar el directorio"'


def _head(html):
    return html.split('</head>')[0]


def _hub(html):
    """Los href del bloque del hub ('' si no está)."""
    if MARCA_HUB not in html:
        return []
    bloque = html.split(MARCA_HUB, 1)[1].split('</nav>', 1)[0]
    return re.findall(r'<a href="([^"]+)"', bloque)


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class EnlacesDelHub(Base):
    def setUp(self):
        super().setUp()
        self._perfil('Gasfitería Uno', self.gasfiter, self.maipu)
        self._perfil('Gasfitería Dos', self.gasfiter, self.maipu)
        self._perfil('Kine Florida', self.kine, self.florida)        # 1 perfil: no indexable
        # SP-20 (16-11): sin estos dos, gasfiteria/ y en/maipu/ mostrarían los mismos
        # perfiles que gasfiteria/maipu/ y saldrían del índice. Con ellos cada uno es distinto.
        pudahuel = Commune.objects.create(region=self.maipu.region, name='Pudahuel', slug='pudahuel', is_active=True)
        self._perfil('Gasfitería Pudahuel', self.gasfiter, pudahuel)
        self._perfil('Electricista Maipú', Category.objects.get(slug='electricidad'), self.maipu)

    def _locs(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        return {re.sub(r'^https?://[^/]+', '', loc) for loc in re.findall(r'<loc>([^<]+)</loc>', xml)}

    def test_servicios_enlaza_rubros_y_comunas_indexables(self):
        enlaces = _hub(self.client.get('/servicios/').content.decode())
        self.assertIn('/servicios/gasfiteria/', enlaces)
        self.assertIn('/servicios/en/maipu/', enlaces)

    def test_no_enlaza_listados_bajo_el_umbral(self):
        enlaces = _hub(self.client.get('/servicios/').content.decode())
        self.assertNotIn('/servicios/kinesiologia/', enlaces)
        self.assertNotIn('/servicios/en/la-florida/', enlaces)

    def test_cada_enlace_responde_200_indexable_y_con_canonica_propia(self):
        enlaces = _hub(self.client.get('/servicios/').content.decode())
        self.assertTrue(enlaces)
        for url in enlaces:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            head = _head(r.content.decode())
            self.assertNotIn('noindex', head, url)
            self.assertIn(f'<link rel="canonical" href="{settings.SITE_URL}{url}">', head, url)

    def test_los_enlaces_del_hub_estan_todos_en_el_sitemap(self):
        enlaces = set(_hub(self.client.get('/servicios/').content.decode()))
        self.assertTrue(enlaces)
        self.assertLessEqual(enlaces, self._locs())

    def test_un_grupo_enlaza_solo_sus_rubros(self):
        # kinesiología pasa a 2, en otra comuna: si los dos estuvieran en La Florida,
        # kinesiologia/ sería igual a kinesiologia/la-florida/ y el hub enlazaría esa (SP-20).
        self._perfil('Kine Dos', self.kine, self.maipu)
        hogar = _hub(self.client.get('/servicios/hogar-y-oficios/').content.decode())
        salud = _hub(self.client.get('/servicios/salud-y-bienestar/').content.decode())
        self.assertIn('/servicios/gasfiteria/', hogar)
        self.assertNotIn('/servicios/kinesiologia/', hogar)
        self.assertIn('/servicios/kinesiologia/', salud)
        self.assertNotIn('/servicios/gasfiteria/', salud)

    def test_el_hub_no_aparece_en_rubros_comunas_ni_busquedas(self):
        for url in ('/servicios/gasfiteria/', '/servicios/en/maipu/', '/servicios/gasfiteria/maipu/',
                    '/servicios/?q=gasfiter'):
            self.assertNotIn(MARCA_HUB, self.client.get(url).content.decode(), url)

    def test_toda_ficha_publica_queda_enlazada_desde_servicios_que_es_indexable(self):
        """Con el umbral, una ficha puede quedar solo en listados con noindex; /servicios/
        (indexable) las sigue enlazando a todas, paginadas."""
        from directory.models import Provider
        r = self.client.get('/servicios/')
        html = r.content.decode()
        self.assertNotIn('noindex', _head(html))
        for p in Provider.objects.publicos():
            self.assertIn(f'href="{p.get_absolute_url()}"', html, p.business_name)

    def test_las_consultas_no_crecen_con_los_perfiles(self):
        """G-04: el bloque del hub no hace una consulta por perfil."""
        def contar():
            with CaptureQueriesContext(connection) as q:
                self.client.get('/servicios/')
            return len(q)
        antes = contar()
        for i in range(4):
            self._perfil(f'Gasfitería Extra {i}', self.gasfiter, self.florida)
        self.assertEqual(contar(), antes)


@override_settings(MIN_PERFILES_INDEXAR=2)
class ExcepcionDocumentada(Base):
    """LISTADOS_INDEXAR_SIEMPRE: una ruta con 1 perfil se indexa si está en la lista."""

    def setUp(self):
        super().setUp()
        self._perfil('Kine Florida', self.kine, self.florida)

    def test_sin_excepcion_un_perfil_queda_fuera(self):
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=frozenset()):
            html = self.client.get('/servicios/kinesiologia/la-florida/').content.decode()
            self.assertIn('noindex, follow', _head(html))

    def test_con_excepcion_se_indexa_y_entra_al_sitemap(self):
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=frozenset({'/servicios/kinesiologia/la-florida/'})):
            html = self.client.get('/servicios/kinesiologia/la-florida/').content.decode()
            self.assertNotIn('noindex', _head(html))
            self.assertIn('/servicios/kinesiologia/la-florida/', self.client.get('/sitemap.xml').content.decode())
            # Las demás páginas de 1 perfil siguen fuera.
            self.assertIn('noindex, follow', _head(self.client.get('/servicios/en/la-florida/').content.decode()))

    def test_la_excepcion_no_salva_una_pagina_vacia(self):
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=frozenset({'/servicios/gasfiteria/la-florida/'})):
            self.assertEqual(self.client.get('/servicios/gasfiteria/la-florida/').status_code, 404)
            self.assertNotIn('/servicios/gasfiteria/la-florida/', self.client.get('/sitemap.xml').content.decode())
