"""SP-18 y /llms.txt alineado con la indexación (decisiones del 23-11-2026).

Decidido por GPT SEO y aprobado por Diego:

- SP-18: /servicios/traslados-y-turismo/santiago/ se indexa con un solo perfil.
  Es la única página que aparece por "transporte de pasajeros" (76 impresiones
  del 24-10 al 21-11). Va como excepción fija en
  settings.LISTADOS_INDEXAR_SIEMPRE_FIJOS. No cambia ninguna otra regla de SP-01
  (umbral) ni de SP-20 (conjunto repetido).
- /llms.txt: un enlace ahí es una recomendación, así que nunca apunta a un
  listado con noindex. Los rubros sin página indexable se nombran sin enlace
  (no se borran): que el servicio exista le sirve al asistente con IA.

Verificación al revés: con la vista llms_txt de 21f1191 (enlazaba cada rubro a
/servicios/<rubro>/) fallan las pruebas de enlaces, y sin la excepción fija en
settings falla la de SP-18.
"""
import re

from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from directory import indexables
from directory.models import Category, Commune
from directory.tests_seo import Base

SP18 = '/servicios/traslados-y-turismo/santiago/'
SP22 = '/servicios/psicologia/pudahuel/'
ENLACE = re.compile(r'\]\(([^)\s]+)\)')


def _head(html):
    return html.split('</head>')[0]


def _robots(respuesta):
    m = re.search(r'<meta name="robots" content="([^"]*)">', _head(respuesta.content.decode()))
    return ' '.join(filter(None, [m.group(1) if m else '', respuesta.get('X-Robots-Tag', '')]))


@override_settings(MIN_PERFILES_INDEXAR=2)
class Escenario(Base):
    """VOA en Santiago (único perfil de traslados), dos gásfiter en Maipú
    (gasfiteria/ = gasfiteria/maipu/, SP-20) y una kinesióloga sola en Maipú
    (kinesiologia/ bajo el umbral, sin ninguna página indexable)."""

    def setUp(self):
        super().setUp()
        self.santiago = Commune.objects.create(region=self.maipu.region, name='Santiago', slug='santiago',
                                               is_active=True)
        self.traslados = Category.objects.get(slug='traslados-y-turismo')
        self.voa = self._perfil('Traslados Uno', self.traslados, self.santiago)
        self._perfil('Gasfitería Uno', self.gasfiter, self.maipu)
        self._perfil('Gasfitería Dos', self.gasfiter, self.maipu)
        self._perfil('Kine Maipú', self.kine, self.maipu)

    def _llms(self):
        r = self.client.get('/llms.txt')
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def _locs(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        return {re.sub(r'^https?://[^/]+', '', loc) for loc in re.findall(r'<loc>([^<]+)</loc>', xml)}


class ExcepcionSP18(Escenario):

    def test_1_sp18_permanece_indexable_con_un_solo_perfil(self):
        self.assertIn(SP18, settings.LISTADOS_INDEXAR_SIEMPRE_FIJOS)
        r = self.client.get(SP18)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('noindex', _robots(r))
        self.assertIn(f'<link rel="canonical" href="{settings.SITE_URL}{SP18}">', _head(r.content.decode()))
        self.assertIn(SP18, self._locs())
        self.assertTrue(indexables.mapa()[SP18].indexable)

    def test_1b_sin_la_excepcion_sp18_quedaria_fuera(self):
        """Al revés: lo que la mantiene indexable es la excepción, no otra cosa."""
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=frozenset()):
            self.assertIn('noindex', _robots(self.client.get(SP18)))
            self.assertNotIn(SP18, self._locs())

    def test_1c_sp18_muestra_el_perfil_con_su_contacto(self):
        html = self.client.get(SP18).content.decode()
        self.assertIn('Traslados Uno', html)
        self.assertIn(f'href="/prestadores/{self.voa.slug}/whatsapp/?desde=tarjeta"', html)
        self.assertIn('<title>Transporte de pasajeros en Santiago | ServiPlace</title>', html)

    def test_1d_la_excepcion_no_toca_las_otras_reglas(self):
        # El rubro completo, con el mismo perfil, sigue fuera por el umbral.
        self.assertIn('noindex', _robots(self.client.get('/servicios/traslados-y-turismo/')))
        # Otra página con un perfil, sin excepción, sigue fuera.
        self.assertIn('noindex', _robots(self.client.get('/servicios/kinesiologia/maipu/')))

    def test_1e_la_excepcion_no_salva_una_comuna_de_solo_cobertura(self):
        """Si el único perfil atendiera Santiago desde otra comuna, la página se
        saldría del índice: SP-18 depende de que el perfil tenga ahí su base."""
        self.voa.commune = self.maipu
        self.voa.save()
        self.voa.comunas_atendidas.add(self.santiago)
        self.assertIn('noindex', _robots(self.client.get(SP18)))


class SP20SinCambios(Escenario):

    def test_2_un_listado_duplicado_sigue_excluido(self):
        fila = indexables.mapa()['/servicios/gasfiteria/']
        self.assertEqual((fila.motivo, fila.igual_a), (indexables.CONJUNTO_REPETIDO, '/servicios/gasfiteria/maipu/'))
        self.assertIn('noindex', _robots(self.client.get('/servicios/gasfiteria/')))
        self.assertNotIn('noindex', _robots(self.client.get('/servicios/gasfiteria/maipu/')))

    def test_3_una_pagina_util_con_un_perfil_no_se_desindexa_si_esta_declarada(self):
        """Tener un solo perfil no saca del índice a una página declarada útil.
        Las demás con un perfil siguen bajo el umbral de SP-01 (aprobado el 15-11)."""
        util = '/servicios/kinesiologia/maipu/'
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=settings.LISTADOS_INDEXAR_SIEMPRE | {util}):
            self.assertNotIn('noindex', _robots(self.client.get(util)))
            self.assertIn(util, self._locs())

    def test_3b_el_rubro_con_un_perfil_sigue_en_llms_txt(self):
        """La decisión de producto (mostrar el rubro) no depende de la de indexación."""
        self.assertIn(f'- {self.kine.nombre_busqueda}: 1 perfil', self._llms())


class LlmsAlineado(Escenario):

    def _enlaces(self):
        return ENLACE.findall(self._llms())

    def test_4_ningun_enlace_de_llms_txt_tiene_noindex(self):
        registro = settings.SITE_URL + reverse('accounts:register')
        revisados = 0
        for url in self._enlaces():
            if url == registro:
                # El formulario para crear cuenta es una acción, no una página para
                # posicionar: lleva noindex por ser un formulario. Ver docs/seo/backlog.md (SP-21).
                continue
            r = self.client.get(url.removeprefix(settings.SITE_URL))
            self.assertNotIn('noindex', _robots(r), url)
            revisados += 1
        self.assertGreater(revisados, 5)

    def test_5_cada_enlace_responde_200_y_es_su_propia_canonica(self):
        for url in self._enlaces():
            self.assertTrue(url.startswith(settings.SITE_URL + '/'), url)
            r = self.client.get(url.removeprefix(settings.SITE_URL))
            self.assertEqual(r.status_code, 200, url)
            self.assertIn(f'<link rel="canonical" href="{url}">', _head(r.content.decode()), url)

    def test_4b_el_rubro_repetido_enlaza_el_listado_que_se_indexa(self):
        texto = self._llms()
        self.assertIn(f'({settings.SITE_URL}/servicios/gasfiteria/maipu/): 2 perfiles', texto)
        self.assertNotIn(f'({settings.SITE_URL}/servicios/gasfiteria/)', texto)

    def test_4c_sp18_se_enlaza_aunque_su_rubro_este_bajo_el_umbral(self):
        texto = self._llms()
        self.assertIn(f'[Transporte de pasajeros en Santiago]({settings.SITE_URL}{SP18}): 1 perfil', texto)
        self.assertNotIn(f'({settings.SITE_URL}/servicios/traslados-y-turismo/)', texto)

    def test_4d_el_rubro_sin_pagina_indexable_va_sin_enlace(self):
        texto = self._llms()
        self.assertIn('## Otros servicios con perfiles publicados', texto)
        self.assertNotIn('/servicios/kinesiologia/', texto)
        self.assertNotIn('Kine Maipú', texto)  # ningún dato de personas

    def test_consultas_fijas_aunque_crezcan_los_perfiles(self):
        """G-04: /llms.txt cuenta todo en un número fijo de consultas."""
        with CaptureQueriesContext(connection) as antes:
            self._llms()
        for i in range(6):
            self._perfil(f'Gasfitería Extra {i}', self.gasfiter, self.florida)
        with CaptureQueriesContext(connection) as despues:
            self._llms()
        self.assertEqual(len(antes), len(despues))


class ExcepcionSP22(Escenario):
    """Un solo psicólogo con base en Pudahuel: bajo el umbral, pero la excepción lo indexa."""

    def setUp(self):
        super().setUp()
        self.pudahuel = Commune.objects.create(region=self.maipu.region, name='Pudahuel', slug='pudahuel',
                                               is_active=True)
        self._perfil('Psicología Uno', Category.objects.get(slug='psicologia'), self.pudahuel)

    def test_sp22_indexable_y_en_el_sitemap(self):
        self.assertIn(SP22, settings.LISTADOS_INDEXAR_SIEMPRE_FIJOS)
        r = self.client.get(SP22)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('noindex', _robots(r))
        self.assertIn(SP22, self._locs())

    def test_sp22_sin_la_excepcion_quedaria_fuera(self):
        with self.settings(LISTADOS_INDEXAR_SIEMPRE=frozenset()):
            self.assertIn('noindex', _robots(self.client.get(SP22)))
            self.assertNotIn(SP22, self._locs())
