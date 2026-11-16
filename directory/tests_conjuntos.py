"""SP-20 — Listados que muestran exactamente los mismos perfiles que uno más
específico (16-11-2026).

Lo que midió la auditoría jev-seo del 16-11 en producción: 92 de 113 listados
indexables se repartían en 31 grupos con el MISMO conjunto de perfiles. Con el
umbral de SP-01 (2 perfiles) igual sobrevivían 7 grupos: un grupo y su rubro,
o un rubro y su comuna, mostrando a las mismas personas bajo otro título.

La regla: entre listados emparentados (grupo ⊇ rubro ⊇ rubro×comuna,
grupo ⊇ grupo×comuna ⊇ rubro×comuna, comuna ⊇ grupo×comuna/rubro×comuna) que
muestran el mismo conjunto, se indexa uno: el que esté en
LISTADOS_INDEXAR_SIEMPRE o, si no hay, el que nombra lo que la gente busca
(servicio en comuna > servicio > comuna > grupo en comuna > grupo). Los demás quedan abiertos (200) con
"noindex, follow" y fuera del sitemap. Dos servicios DISTINTOS con las mismas
personas (diseño gráfico y edición de video) no están emparentados: los dos
siguen indexables, porque responden búsquedas distintas.

También (SP-17 ampliado): los listados de grupo×comuna que pasan la regla
entran al sitemap, y la vista y el sitemap cuentan igual (base, cobertura o
toda la región). Antes un rubro×comuna con 1 perfil de base y 1 de cobertura
salía indexable en la página pero no estaba en el sitemap.

Verificación al revés: con directory/indexables.py y la vista de 6c5dc1f,
las pruebas de "conjunto repetido = fuera" y la de coherencia fallan.
"""
import re

from django.conf import settings
from django.test import override_settings

from directory.models import Category, Commune
from directory.tests_seo import Base

NOINDEX = '<meta name="robots" content="noindex, follow">'


def _head(html):
    return html.split('</head>')[0]


class ConBase(Base):
    def _locs(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        return {re.sub(r'^https?://[^/]+', '', loc) for loc in re.findall(r'<loc>([^<]+)</loc>', xml)}

    def _indexable(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return NOINDEX not in _head(r.content.decode())


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class ConjuntoRepetido(ConBase):
    """Dos gásfiter con base en Maipú, y una kinesióloga también en Maipú.

    gasfiteria/ = hogar-y-oficios/ = hogar-y-oficios/maipu/ = gasfiteria/maipu/ = {Uno, Dos}
    en/maipu/ = {Uno, Dos, Kine}: distinto, se indexa.
    """

    def setUp(self):
        super().setUp()
        self._perfil('Gasfitería Uno', self.gasfiter, self.maipu)
        self._perfil('Gasfitería Dos', self.gasfiter, self.maipu)
        self._perfil('Kine Maipú', self.kine, self.maipu)

    def test_se_indexa_solo_el_servicio_en_la_comuna(self):
        self.assertTrue(self._indexable('/servicios/gasfiteria/maipu/'))
        for url in ('/servicios/gasfiteria/', '/servicios/hogar-y-oficios/', '/servicios/hogar-y-oficios/maipu/'):
            self.assertFalse(self._indexable(url), f'{url} muestra lo mismo que /servicios/gasfiteria/maipu/')

    def test_el_repetido_queda_fuera_del_sitemap_y_el_especifico_dentro(self):
        locs = self._locs()
        self.assertIn('/servicios/gasfiteria/maipu/', locs)
        for url in ('/servicios/gasfiteria/', '/servicios/hogar-y-oficios/', '/servicios/hogar-y-oficios/maipu/'):
            self.assertNotIn(url, locs)

    def test_el_repetido_sigue_abierto_con_sus_perfiles_y_canonica_propia(self):
        r = self.client.get('/servicios/gasfiteria/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('Gasfitería Uno', html)
        self.assertIn('Gasfitería Dos', html)
        self.assertIn(f'<link rel="canonical" href="{settings.SITE_URL}/servicios/gasfiteria/">', _head(html))

    def test_la_comuna_con_otro_perfil_mas_sigue_indexable(self):
        """La página útil y diferenciada no se excluye por error."""
        self.assertTrue(self._indexable('/servicios/en/maipu/'))
        self.assertIn('/servicios/en/maipu/', self._locs())

    def test_la_pagina_2_de_un_repetido_tambien_lleva_noindex(self):
        for i in range(30):
            self._perfil(f'Gasfitería Extra {i}', self.gasfiter, self.maipu)
        # Ahora gasfiteria/ y gasfiteria/maipu/ siguen siendo iguales (32 perfiles, todos en Maipú).
        r = self.client.get('/servicios/gasfiteria/?page=2')
        self.assertIn(NOINDEX, _head(r.content.decode()))

    def test_robots_txt_no_bloquea_los_listados_con_noindex(self):
        """Google tiene que poder leer el noindex: si robots.txt los bloquea, no lo ve."""
        robots = self.client.get('/robots.txt').content.decode()
        disallow = [l.split(':', 1)[1].strip() for l in robots.splitlines() if l.lower().startswith('disallow:')]
        for regla in disallow:
            self.assertFalse('/servicios/'.startswith(regla.rstrip('*')) or regla.startswith('/servicios'), regla)


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class ServiciosDistintosConLasMismasPersonas(ConBase):
    """Gasfitería y Electricidad con las mismas dos personas: no están emparentadas."""

    def setUp(self):
        super().setUp()
        self.elec = Category.objects.get(slug='electricidad')
        for nombre in ('Maestro Uno', 'Maestro Dos'):
            self._perfil(nombre, self.gasfiter, self.maipu).otras_categorias.add(self.elec)
        self._perfil('Gasfitería Florida', self.gasfiter, self.florida)
        self._perfil('Electricidad Florida', self.elec, self.florida)

    def test_los_dos_servicios_siguen_indexables(self):
        for url in ('/servicios/gasfiteria/maipu/', '/servicios/electricidad/maipu/'):
            self.assertTrue(self._indexable(url), url)
            self.assertIn(url, self._locs())

    def test_el_padre_con_mas_perfiles_que_el_hijo_sigue_indexable(self):
        # gasfiteria/ = {Uno, Dos, Florida} y gasfiteria/maipu/ = {Uno, Dos}
        self.assertTrue(self._indexable('/servicios/gasfiteria/'))
        self.assertTrue(self._indexable('/servicios/gasfiteria/maipu/'))


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class LaComunaLeGanaAlGrupo(ConBase):
    """Lo que pasaba en San Miguel el 16-11: la comuna y "Servicios profesionales
    en San Miguel" mostraban a las mismas dos personas (contador y abogada, cada
    rubro con 1 perfil). Se indexa la comuna, no la etiqueta del grupo."""

    def setUp(self):
        super().setUp()
        self._perfil('Contador Maipú', Category.objects.get(slug='contabilidad'), self.maipu)
        self._perfil('Abogada Maipú', Category.objects.get(slug='asesoria-legal'), self.maipu)

    def test_se_indexa_la_comuna_y_el_grupo_cede(self):
        self.assertTrue(self._indexable('/servicios/en/maipu/'))
        self.assertFalse(self._indexable('/servicios/servicios-profesionales/maipu/'))
        self.assertFalse(self._indexable('/servicios/servicios-profesionales/'))
        locs = self._locs()
        self.assertIn('/servicios/en/maipu/', locs)
        self.assertNotIn('/servicios/servicios-profesionales/maipu/', locs)
        self.assertNotIn('/servicios/servicios-profesionales/', locs)


@override_settings(MIN_PERFILES_INDEXAR=2)
class ExcepcionElige(ConBase):
    """Si Diego deja una URL en LISTADOS_INDEXAR_SIEMPRE (porque Search Console
    dice que trae búsquedas), esa es la que se indexa y las emparentadas con el
    mismo conjunto salen."""

    def setUp(self):
        super().setUp()
        self._perfil('Gasfitería Uno', self.gasfiter, self.maipu)
        self._perfil('Gasfitería Dos', self.gasfiter, self.maipu)

    def test_la_excepcion_gana_y_el_especifico_sale(self):
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=frozenset({'/servicios/gasfiteria/'})):
            self.assertTrue(self._indexable('/servicios/gasfiteria/'))
            self.assertFalse(self._indexable('/servicios/gasfiteria/maipu/'))
            self.assertFalse(self._indexable('/servicios/hogar-y-oficios/maipu/'))
            locs = self._locs()
            self.assertIn('/servicios/gasfiteria/', locs)
            self.assertNotIn('/servicios/gasfiteria/maipu/', locs)


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class VistaYSitemapCuentanIgual(ConBase):
    """La vista cuenta base + cobertura + toda la región; el sitemap contaba solo la base."""

    def setUp(self):
        super().setUp()
        self.kine2 = Category.objects.get(slug='kinesiologia')
        # Kinesiología en La Florida: 1 de base y 1 que la atiende desde Maipú.
        self._perfil('Kine Florida', self.kine, self.florida)
        self._perfil('Kine Maipú que va a La Florida', self.kine, self.maipu).comunas_atendidas.add(self.florida)
        # Otro rubro en La Florida para que en/la-florida/ no sea igual a kinesiologia/la-florida/
        self._perfil('Gasfitería Florida', self.gasfiter, self.florida)

    def test_rubro_comuna_con_cobertura_entra_al_sitemap(self):
        self.assertTrue(self._indexable('/servicios/kinesiologia/la-florida/'))
        self.assertIn('/servicios/kinesiologia/la-florida/', self._locs())

    def test_grupo_por_comuna_que_pasa_la_regla_entra_al_sitemap(self):
        # salud-y-bienestar/la-florida/ = {Kine Florida, Kine Maipú} = kinesiologia/la-florida/ -> repetido
        # hogar-y-oficios/la-florida/ = {Gasfitería Florida}: 1 perfil -> umbral
        # Un grupo×comuna DISTINTO de sus rubros: dos rubros de salud en La Florida.
        psico = Category.objects.filter(group=Category.SALUD).exclude(pk=self.kine.pk).first()
        self._perfil('Psico Florida', psico, self.florida)
        url = '/servicios/salud-y-bienestar/la-florida/'
        self.assertTrue(self._indexable(url))
        self.assertIn(url, self._locs())

    def test_cada_listado_con_perfiles_dice_lo_mismo_en_la_pagina_y_en_el_sitemap(self):
        """Propiedad: noindex en la página <=> fuera del sitemap, para todo listado con perfiles."""
        psico = Category.objects.filter(group=Category.SALUD).exclude(pk=self.kine.pk).first()
        self._perfil('Psico Florida', psico, self.florida)
        toda_rm = self._perfil('Gasfitería toda la RM', self.gasfiter, self.maipu, atiende_toda_la_region=True)
        self.assertTrue(toda_rm.atiende_toda_la_region)
        locs = self._locs()
        urls = set()
        for cat in Category.objects.filter(slug__in=['gasfiteria', 'kinesiologia', psico.slug]):
            grupo = Category.GROUP_SLUGS[cat.group]
            urls |= {f'/servicios/{cat.slug}/', f'/servicios/{grupo}/'}
            for com in Commune.objects.all():
                urls |= {f'/servicios/{cat.slug}/{com.slug}/', f'/servicios/{grupo}/{com.slug}/',
                         f'/servicios/en/{com.slug}/'}
        revisadas = 0
        for url in sorted(urls):
            r = self.client.get(url)
            if r.status_code == 404:
                self.assertNotIn(url, locs)
                continue
            revisadas += 1
            indexable = NOINDEX not in _head(r.content.decode())
            self.assertEqual(indexable, url in locs, f'{url}: página indexable={indexable}, sitemap={url in locs}')
        self.assertGreater(revisadas, 8)
