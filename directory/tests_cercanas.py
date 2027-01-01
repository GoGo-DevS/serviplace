"""Tanda SEO de demanda del 01-01-2027: los listados por comuna de Pudahuel y Maipú.

Search Console, 30-11 a 27-12-2026: 38 páginas /servicios/<rubro>/<comuna>/ con
impresiones (246) y 2 clics. Pudahuel (7 fichas, 12 listados) y Maipú (6 fichas,
12 listados) son las comunas con más oferta. Lo que cambia:

- Cada listado por comuna enlaza el mismo servicio en las comunas cercanas que
  tengan un listado indexable (directory/cercanas.py), con la búsqueda exacta
  como texto del enlace ("Gásfiter en Maipú"). La página de la comuna enlaza las
  páginas de sus comunas cercanas.
- Los otros servicios de la misma comuna se enlazan todos (antes, los 12 primeros).
- El texto de arriba cuenta lo que hay de verdad en ESA página: cuántos tienen ahí
  su base, cuántos van a domicilio, cuántos tienen el WhatsApp confirmado. Dos
  páginas con otra oferta dicen cosas distintas, y ningún número está escrito a mano.
- El criterio de indexación no cambia (directory/indexables.py).
"""
import re
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.text import slugify

from directory import cercanas
from directory.models import Category, Commune, Provider, Region

User = get_user_model()


def _robots(texto):
    m = re.search(r'<meta name="robots" content="([^"]*)">', texto.split('</head>')[0])
    return m.group(1) if m else ''


def _bloque(html, nombre):
    marca = f'data-bloque="{nombre}"'
    if marca not in html:
        return ''
    return html.split(marca, 1)[1].split('</div>', 1)[0]


def _intro(html):
    m = re.search(r'<p class="text-muted mb-0 listado-intro">(.*?)</p>', html, re.S)
    return m.group(1) if m else ''


class TablaDeCercanas(TestCase):

    def test_pudahuel_y_maipu_con_las_comunas_de_la_tanda(self):
        self.assertEqual(cercanas.CERCANAS['pudahuel'], (
            'maipu', 'cerrillos', 'lo-prado', 'cerro-navia', 'quinta-normal', 'renca', 'estacion-central'))
        self.assertEqual(cercanas.CERCANAS['maipu'], (
            'pudahuel', 'cerrillos', 'estacion-central', 'padre-hurtado', 'san-bernardo'))

    def test_es_simetrica(self):
        self.assertIn('maipu', cercanas.de('padre-hurtado'))
        self.assertIn('pudahuel', cercanas.de('renca'))
        self.assertEqual(cercanas.de('estacion-central'), ('pudahuel', 'maipu', 'santiago'))
        for origen, destinos in cercanas.CERCANAS.items():
            for destino in destinos:
                self.assertIn(origen, cercanas.de(destino), f'{destino} no nombra a {origen}')
                self.assertNotIn(destino, (origen,))

    def test_una_comuna_que_no_esta_no_tiene_cercanas(self):
        self.assertEqual(cercanas.de('la-serena'), ())

    def test_cada_slug_es_una_comuna_de_la_region_metropolitana(self):
        """Un slug mal escrito no revienta: solo deja de enlazar. Por eso se compara
        contra los nombres de seed_regiones_chile, pasados por el mismo slugify."""
        fuente = (Path(__file__).resolve().parent / 'management' / 'commands' / 'seed_regiones_chile.py').read_text(
            encoding='utf-8')
        bloque = fuente.split("'Región Metropolitana de Santiago'", 1)[1].split('],', 1)[0]
        de_la_rm = {slugify(n) for n in re.findall(r"'([^']+)'", bloque)}
        self.assertIn('estacion-central', de_la_rm)
        self.assertIn('nunoa', de_la_rm)
        for origen, destinos in cercanas.CERCANAS.items():
            self.assertIn(origen, de_la_rm, origen)
            for destino in destinos:
                self.assertIn(destino, de_la_rm, f'{origen} -> {destino}')


class Base(TestCase):
    def setUp(self):
        self.rm = Region.objects.create(name='Región Metropolitana de Santiago', slug='rm', is_active=True)
        self.comunas = {}
        for nombre in ('Pudahuel', 'Maipú', 'Lo Prado', 'Cerrillos', 'La Florida'):
            self.comunas[slugify(nombre)] = Commune.objects.create(
                region=self.rm, name=nombre, slug=slugify(nombre), is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.dueno = User.objects.create_user('dueno', password='clave-larga-de-verdad-99')

    def _perfil(self, nombre, rubro, comuna, **extra):
        datos = dict(business_name=nombre, contact_name='Ana', category=Category.objects.get(slug=rubro),
                     commune=self.comunas[comuna], sector='Centro', description='Descripción del servicio.',
                     short_description='Resumen corto.', phone='+56 9 1111 2222', whatsapp_number='56911112222',
                     is_active=True, owner=self.dueno)
        datos.update(extra)
        return Provider.objects.create(**datos)

    def _get(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return r.content.decode()


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class EnlacesALasCercanas(Base):
    """Gásfiter: 2 en Pudahuel, 2 en Maipú (indexables), 1 en Lo Prado (bajo el
    umbral) y 2 en La Florida (indexable, pero no es cercana). Electricistas en
    Pudahuel y Maipú para que la comuna y el rubro no repitan el mismo conjunto."""

    def setUp(self):
        super().setUp()
        self._perfil('Gas Pudahuel Uno', 'gasfiteria', 'pudahuel', attends_home=True)
        self._perfil('Gas Pudahuel Dos', 'gasfiteria', 'pudahuel', attends_home=True,
                     whatsapp_confirmado_en=timezone.now())
        self._perfil('Gas Maipú Uno', 'gasfiteria', 'maipu')
        self._perfil('Gas Maipú Dos', 'gasfiteria', 'maipu')
        self._perfil('Gas Lo Prado', 'gasfiteria', 'lo-prado')
        self._perfil('Gas Florida Uno', 'gasfiteria', 'la-florida')
        self._perfil('Gas Florida Dos', 'gasfiteria', 'la-florida')
        for comuna in ('pudahuel', 'maipu'):
            self._perfil(f'Elec {comuna} Uno', 'electricidad', comuna)
            self._perfil(f'Elec {comuna} Dos', 'electricidad', comuna)

    def test_el_listado_enlaza_el_mismo_servicio_en_la_cercana_indexable(self):
        bloque = _bloque(self._get('/servicios/gasfiteria/pudahuel/'), 'cercanas')
        self.assertIn('Gásfiter en comunas cercanas', self._get('/servicios/gasfiteria/pudahuel/'))
        self.assertIn('<a href="/servicios/gasfiteria/maipu/">Gásfiter en Maipú</a>', bloque)

    def test_no_enlaza_una_cercana_con_noindex_ni_una_comuna_lejana(self):
        bloque = _bloque(self._get('/servicios/gasfiteria/pudahuel/'), 'cercanas')
        self.assertNotIn('/servicios/gasfiteria/lo-prado/', bloque)
        self.assertNotIn('/servicios/gasfiteria/la-florida/', bloque)
        self.assertNotIn('/servicios/gasfiteria/cerrillos/', bloque)

    def test_cada_enlace_del_bloque_responde_200_e_indexable(self):
        for url in ('/servicios/gasfiteria/pudahuel/', '/servicios/gasfiteria/maipu/', '/servicios/en/pudahuel/',
                    '/servicios/en/maipu/'):
            hrefs = re.findall(r'href="([^"]+)"', _bloque(self._get(url), 'cercanas'))
            self.assertTrue(hrefs, url)
            for href in hrefs:
                r = self.client.get(href)
                self.assertEqual(r.status_code, 200, f'{url} -> {href}')
                self.assertNotIn('noindex', _robots(r.content.decode()), f'{url} -> {href}')

    def test_maipu_enlaza_de_vuelta_a_pudahuel(self):
        bloque = _bloque(self._get('/servicios/gasfiteria/maipu/'), 'cercanas')
        self.assertIn('<a href="/servicios/gasfiteria/pudahuel/">Gásfiter en Pudahuel</a>', bloque)

    def test_la_pagina_de_la_comuna_enlaza_las_comunas_cercanas(self):
        html = self._get('/servicios/en/pudahuel/')
        bloque = _bloque(html, 'cercanas')
        self.assertIn('Comunas cercanas a Pudahuel', html)
        self.assertIn('<a href="/servicios/en/maipu/">Maestros y profesionales en Maipú</a>', bloque)
        self.assertNotIn('/servicios/en/la-florida/', bloque)

    def test_otras_comunas_no_repite_lo_que_ya_esta_en_cercanas(self):
        html = self._get('/servicios/gasfiteria/pudahuel/')
        otras = _bloque(html, 'otras-comunas')
        self.assertIn('/servicios/gasfiteria/la-florida/', otras)
        self.assertNotIn('/servicios/gasfiteria/maipu/', otras)

    def test_sin_cercanas_con_oferta_no_queda_un_bloque_vacio(self):
        html = self._get('/servicios/gasfiteria/la-florida/')
        self.assertNotIn('data-bloque="cercanas"', html)

    def test_una_busqueda_no_lleva_el_bloque(self):
        self.assertNotIn('data-bloque="cercanas"', self._get('/servicios/?q=gasfiter'))


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class OtrosServiciosDeLaComuna(Base):

    def test_enlaza_todos_los_servicios_con_oferta_no_solo_doce(self):
        rubros = list(Category.objects.filter(is_active=True).exclude(group=Category.TIENDAS)
                      .order_by('display_order').values_list('slug', flat=True)[:15])
        for slug in rubros:
            self._perfil(f'Perfil {slug}', slug, 'pudahuel')
        html = self._get('/servicios/en/pudahuel/')
        self.assertIn('Servicios en Pudahuel', html)
        bloque = _bloque(html, 'servicios-comuna')
        for slug in rubros:
            self.assertIn(f'href="/servicios/{slug}/pudahuel/"', bloque, slug)

    def test_un_rubro_apagado_no_se_enlaza(self):
        self._perfil('Gas', 'gasfiteria', 'pudahuel')
        p = self._perfil('Cerrajero', 'cerrajeria', 'pudahuel')
        p.otras_categorias.add(Category.objects.get(slug='jardineria'))
        Category.objects.filter(slug='jardineria').update(is_active=False)
        bloque = _bloque(self._get('/servicios/en/pudahuel/'), 'servicios-comuna')
        self.assertIn('/servicios/cerrajeria/pudahuel/', bloque)
        self.assertNotIn('/servicios/jardineria/pudahuel/', bloque)


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class TextoDeArribaConDatosReales(Base):

    def setUp(self):
        super().setUp()
        self._perfil('Gas Pudahuel Uno', 'gasfiteria', 'pudahuel', attends_home=True,
                     licencia_sec='ABC123', licencia_sec_comprobada_en=timezone.now())
        self._perfil('Gas Pudahuel Dos', 'gasfiteria', 'pudahuel', attends_home=True,
                     whatsapp_confirmado_en=timezone.now())
        desde_maipu = self._perfil('Gas Maipú', 'gasfiteria', 'maipu', attends_office=True)
        desde_maipu.comunas_atendidas.add(self.comunas['pudahuel'])
        self._perfil('Kine Pudahuel', 'kinesiologia', 'pudahuel', attends_online=True,
                     health_registry='123456', registro_salud_comprobado_en=timezone.now())
        self._perfil('Kine Pudahuel Dos', 'kinesiologia', 'pudahuel', attends_home=True)

    def test_el_listado_por_comuna_cuenta_base_modalidad_y_sellos(self):
        intro = _intro(self._get('/servicios/gasfiteria/pudahuel/'))
        self.assertIn('3 perfiles de gasfitería que atienden en Pudahuel: 2 tienen ahí su base y 1 llega desde otra comuna.',
                      intro)
        self.assertIn('2 van a domicilio, 1 atiende en consulta o local, 1 tiene el WhatsApp confirmado y '
                      '1 tiene la licencia SEC comprobada.', intro)

    def test_el_sello_de_salud_solo_en_rubros_de_salud(self):
        kine = _intro(self._get('/servicios/kinesiologia/pudahuel/'))
        self.assertIn('2 perfiles de kinesiología que atienden en Pudahuel: todos tienen ahí su base.', kine)
        self.assertIn('1 tiene el registro de salud comprobado', kine)
        self.assertNotIn('licencia SEC', kine)
        self.assertNotIn('registro de salud', _intro(self._get('/servicios/gasfiteria/pudahuel/')))

    def test_dos_listados_de_la_misma_comuna_no_dicen_lo_mismo(self):
        self.assertNotEqual(_intro(self._get('/servicios/gasfiteria/pudahuel/')),
                            _intro(self._get('/servicios/kinesiologia/pudahuel/')))

    def test_un_solo_perfil_en_singular(self):
        self._perfil('Cerrajero Maipú', 'cerrajeria', 'maipu', attends_home=True)
        intro = _intro(self._get('/servicios/cerrajeria/maipu/'))
        self.assertIn('1 perfil de cerrajería que atiende en Maipú: tiene ahí su base. Va a domicilio.', intro)
        self.assertIn('Revisa qué hace y su formación', intro)

    def test_la_pagina_de_la_comuna_resume_sus_servicios(self):
        intro = _intro(self._get('/servicios/en/pudahuel/'))
        self.assertIn('5 perfiles atienden en Pudahuel, en 2 servicios: 4 tienen ahí su base y 1 llega desde otra comuna.',
                      intro)
        self.assertIn('Por servicio: Gásfiter (3) y Kinesiólogo (2).', intro)

    def test_con_mas_de_tres_servicios_nombra_los_tres_con_mas_perfiles(self):
        self._perfil('Pintor Uno', 'pintura', 'pudahuel')
        self._perfil('Pintor Dos', 'pintura', 'pudahuel')
        self._perfil('Cerrajero', 'cerrajeria', 'pudahuel')
        intro = _intro(self._get('/servicios/en/pudahuel/'))
        self.assertIn('en 4 servicios', intro)
        self.assertIn('Los que más tienen: Gásfiter (3), Kinesiólogo (2) y Pintor (2).', intro)
        self.assertNotIn('Cerrajero', intro)

    def test_la_description_de_la_comuna_nombra_sus_servicios_reales(self):
        html = self._get('/servicios/en/pudahuel/')
        meta = re.search(r'<meta name="description" content="([^"]*)"', html).group(1)
        self.assertEqual(meta, '5 perfiles en Pudahuel: gásfiter y kinesiólogo. Contacto directo por WhatsApp, sin comisión.')
        maipu = re.search(r'<meta name="description" content="([^"]*)"', self._get('/servicios/en/maipu/')).group(1)
        self.assertNotIn('kinesiólogo', maipu)
        self.assertNotIn('profe particular', maipu)

    def test_sin_signo_de_apertura_ni_rayas_ni_numeros_inventados(self):
        for url in ('/servicios/gasfiteria/pudahuel/', '/servicios/en/pudahuel/', '/servicios/kinesiologia/pudahuel/'):
            intro = _intro(self._get(url))
            self.assertTrue(intro, url)
            for prohibido in ('¿', '¡', '—', '–', '%'):
                self.assertNotIn(prohibido, intro, url)


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class ConsultasFijas(Base):
    """G-04: ni las cercanas ni el texto de arriba hacen una consulta por perfil."""

    def setUp(self):
        super().setUp()
        for comuna in ('pudahuel', 'maipu'):
            self._perfil(f'Gas {comuna} Uno', 'gasfiteria', comuna)
            self._perfil(f'Gas {comuna} Dos', 'gasfiteria', comuna)
            self._perfil(f'Elec {comuna}', 'electricidad', comuna)

    def _contar(self, url):
        self.client.get(url)
        with CaptureQueriesContext(connection) as q:
            self.client.get(url)
        return len(q)

    def test_no_crecen_con_los_perfiles(self):
        urls = ('/servicios/gasfiteria/pudahuel/', '/servicios/en/pudahuel/')
        antes = {u: self._contar(u) for u in urls}
        for i in range(4):
            self._perfil(f'Gas extra {i}', 'gasfiteria', 'pudahuel', attends_home=True)
            self._perfil(f'Gas cercano {i}', 'gasfiteria', 'lo-prado')
            self._perfil(f'Pintor {i}', 'pintura', 'pudahuel')
        self.assertEqual({u: self._contar(u) for u in urls}, antes)
