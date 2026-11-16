"""Umbral de densidad para indexar listados (15-11-2026).

Medido el 13-11 en producción: 60 de 80 listados con UN solo perfil, la misma
ficha repetida bajo otro título; Google dejó 81 URLs "descubiertas sin indexar"
y rechazó los tres hubs. Desde ahora un listado necesita MIN_PERFILES_INDEXAR
perfiles públicos para ir sin noindex y entrar al sitemap. Debajo, la página
sigue abierta (200) con "noindex, follow".

Verificación al revés: con la vista y el sitemap anteriores, las pruebas de
"1 perfil = fuera" fallan (el listado sale sin noindex y en el sitemap).
"""
import re

from django.conf import settings
from django.test import override_settings

from directory.tests_seo import Base, bloques_jsonld, tipos


def _head(html):
    return html.split('</head>')[0]


class Densidad(Base):
    def setUp(self):
        super().setUp()
        # Gasfitería en Maipú: 2 perfiles (uno con gasfitería como OTRO rubro).
        self._perfil('Gasfitería Uno', self.gasfiter, self.maipu)
        doble = self._perfil('Kine que también es gásfiter', self.kine, self.maipu)
        doble.otras_categorias.add(self.gasfiter)
        # Kinesiología en La Florida: 1 perfil.
        self._perfil('Kine Florida', self.kine, self.florida)
        # Un importado sin dueño no cuenta (no es público).
        self._perfil('Importado', self.kine, self.florida, owner=None)

    def _locs(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        return [loc.replace(settings.SITE_URL, '').replace('http://testserver', '').replace('https://testserver', '')
                for loc in re.findall(r'<loc>([^<]+)</loc>', xml)]

    @override_settings(MIN_PERFILES_INDEXAR=2)
    def test_con_un_perfil_la_pagina_sigue_abierta_pero_fuera_del_indice(self):
        r = self.client.get('/servicios/kinesiologia/la-florida/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('<meta name="robots" content="noindex, follow">', _head(html))
        self.assertIn('Kine Florida', html, 'el perfil se sigue viendo')
        self.assertNotIn('CollectionPage', tipos(bloques_jsonld(html)))

    @override_settings(MIN_PERFILES_INDEXAR=2)
    def test_con_dos_perfiles_se_indexa_contando_el_otro_rubro(self):
        html = self.client.get('/servicios/gasfiteria/maipu/').content.decode()
        self.assertNotIn('noindex', _head(html))
        self.assertIn('CollectionPage', tipos(bloques_jsonld(html)))

    @override_settings(MIN_PERFILES_INDEXAR=2)
    def test_el_sitemap_aplica_el_mismo_umbral(self):
        locs = self._locs()
        self.assertIn('/servicios/gasfiteria/maipu/', locs)         # 2 (principal + otro rubro)
        # 2 en la comuna, pero SP-20 (16-11): son los mismos 2 de gasfiteria/maipu/, que es la que se indexa.
        self.assertNotIn('/servicios/en/maipu/', locs)
        self.assertNotIn('/servicios/kinesiologia/la-florida/', locs)  # 1
        self.assertNotIn('/servicios/en/la-florida/', locs)         # 1 público (el importado no cuenta)
        self.assertIn('/servicios/kinesiologia/', locs)             # 2 en el rubro

    @override_settings(MIN_PERFILES_INDEXAR=2)
    def test_nada_del_sitemap_lleva_noindex_y_todo_responde_200(self):
        for loc in self._locs():
            r = self.client.get(loc)
            self.assertEqual(r.status_code, 200, loc)
            self.assertNotIn('noindex', _head(r.content.decode()), f'{loc} está en el sitemap con noindex')

    @override_settings(MIN_PERFILES_INDEXAR=1)
    def test_con_umbral_1_vuelve_el_comportamiento_anterior(self):
        self.assertIn('/servicios/kinesiologia/la-florida/', self._locs())
        html = self.client.get('/servicios/kinesiologia/la-florida/').content.decode()
        self.assertNotIn('noindex', _head(html))

    def test_por_defecto_el_umbral_es_2(self):
        self.assertEqual(settings.MIN_PERFILES_INDEXAR, 2)

    @override_settings(MIN_PERFILES_INDEXAR=2)
    def test_un_listado_vacio_sigue_dando_404(self):
        self.assertEqual(self.client.get('/servicios/gasfiteria/la-florida/').status_code, 404)
