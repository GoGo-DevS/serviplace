"""Tanda SEO de demanda del 01-01-2027: las guías llevan a la oferta.

Search Console, 30-11 a 27-12-2026: la guía de salud tuvo 2.996 impresiones y 12
clics, y Copilot la citó 32 veces entre el 21 y el 26-12. Quien la lee está
revisando a un profesional de la salud: es el cliente de los kinesiólogos,
fonoaudiólogos y enfermeras de ServiPlace. La guía de inicio de actividades (17
citas en Copilot) la lee un independiente que empieza: es oferta.

- La guía de salud tiene, en el cuerpo (no solo en la barra lateral, que en el
  teléfono queda al final de una página larga), un bloque con las especialidades
  de salud que tienen perfiles publicados, calculado desde la base.
- Un enlace nunca apunta a un listado con noindex (la regla del 01-12-2026): si el
  rubro no tiene ningún listado indexable, el bloque enlaza la ficha.
- El texto dice lo que ServiPlace comprueba de verdad: el sello "Registro de salud
  comprobado", que no tienen todos los perfiles.
- La guía de inicio de actividades lleva a publicar la ficha antes de las fuentes
  y del pie, justo después del paso a paso.
"""
import re
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.guias import POR_SLUG
from directory.models import Category, Commune, Provider, Region

User = get_user_model()
SALUD = 'verificar-registro-profesional-de-salud'
SII = 'inicio-de-actividades-sii'


def _robots(texto):
    m = re.search(r'<meta name="robots" content="([^"]*)">', texto.split('</head>')[0])
    return m.group(1) if m else ''


class Base(TestCase):
    def setUp(self):
        region = Region.objects.create(name='Región Metropolitana de Santiago', slug='rm', is_active=True)
        self.maipu = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        self.pudahuel = Commune.objects.create(region=region, name='Pudahuel', slug='pudahuel', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.dueno = User.objects.create_user('dueno', password='clave-larga-de-verdad-99')

    def _perfil(self, nombre, rubro, comuna=None, **extra):
        datos = dict(business_name=nombre, contact_name='Ana', category=Category.objects.get(slug=rubro),
                     commune=comuna or self.maipu, sector='Centro', description='Descripción del servicio.',
                     short_description='Resumen corto.', phone='+56 9 1111 2222', whatsapp_number='56911112222',
                     is_active=True, owner=self.dueno)
        datos.update(extra)
        return Provider.objects.create(**datos)

    def _html(self, slug=SALUD):
        r = self.client.get(reverse('core:guia', args=[slug]))
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def _cuerpo(self, h):
        return h.split('<div class="col-lg-8 guia-cuerpo">', 1)[1].split('<aside', 1)[0]

    def _bloque(self, h=None):
        h = h or self._html()
        cuerpo = self._cuerpo(h)
        self.assertIn('<section class="guia-oferta"', cuerpo, 'el bloque tiene que estar en el cuerpo de la guía')
        return cuerpo.split('<section class="guia-oferta"', 1)[1].split('</section>', 1)[0]

    def _lista(self, h=None):
        bloque = self._bloque(h)
        if '<ul class="guia-oferta-lista">' not in bloque:
            return ''
        return bloque.split('<ul class="guia-oferta-lista">', 1)[1].split('</ul>', 1)[0]


@override_settings(MIN_PERFILES_INDEXAR=2, LISTADOS_INDEXAR_SIEMPRE=frozenset())
class BloqueDeOferta(Base):
    """Dos kinesiólogos (uno en Maipú y uno en Pudahuel: /servicios/kinesiologia/ es
    indexable), dos fonoaudiólogas en Pudahuel (el listado del rubro muestra lo mismo
    que el de Pudahuel: SP-20 indexa el de la comuna), una terapeuta ocupacional sola
    (bajo el umbral: ningún listado indexable) y una cuidadora sola."""

    def setUp(self):
        super().setUp()
        self.kine1 = self._perfil('Kine Maipú', 'kinesiologia', health_registry='123456',
                                  registro_salud_comprobado_en=timezone.now())
        self._perfil('Kine Pudahuel', 'kinesiologia', self.pudahuel, health_registry='654321')
        self._perfil('Fono Uno', 'fonoaudiologia', self.pudahuel)
        self._perfil('Fono Dos', 'fonoaudiologia', self.pudahuel)
        self.to = self._perfil('Terapia Ocupacional Ana', 'terapia-ocupacional')
        self.cuidadora = self._perfil('Cuidados Rosa', 'cuidado-de-personas')

    def test_la_guia_declara_los_ocho_rubros_de_salud(self):
        self.assertEqual(POR_SLUG[SALUD]['rubros_oferta'], [
            'kinesiologia', 'enfermeria', 'psicologia', 'nutricion', 'fonoaudiologia', 'podologia',
            'terapia-ocupacional', 'cuidado-de-personas'])
        for slug in POR_SLUG[SALUD]['rubros_oferta']:
            self.assertTrue(Category.objects.filter(slug=slug, is_active=True).exists(), slug)

    def test_solo_aparecen_los_rubros_con_perfiles_publicos(self):
        lista = self._lista()
        rubros = re.findall(r'<li data-rubro="([^"]+)">', lista)
        self.assertEqual(rubros, ['kinesiologia', 'fonoaudiologia', 'terapia-ocupacional', 'cuidado-de-personas'])

    def test_un_perfil_sin_dueno_no_cuenta_como_oferta(self):
        self._perfil('Enfermera importada', 'enfermeria', owner=None)
        self.assertNotIn('data-rubro="enfermeria"', self._lista())

    def test_el_rubro_indexable_enlaza_su_listado_y_el_repetido_el_de_la_comuna(self):
        lista = self._lista()
        self.assertIn('<a href="/servicios/kinesiologia/">Kinesiólogo</a>', lista)
        self.assertIn('<a href="/servicios/fonoaudiologia/pudahuel/">Fonoaudiólogo en Pudahuel</a>', lista)
        self.assertNotIn('href="/servicios/fonoaudiologia/"', lista)

    def test_sin_listado_indexable_enlaza_la_ficha(self):
        lista = self._lista()
        self.assertNotIn('href="/servicios/terapia-ocupacional/"', lista)
        self.assertIn(f'<a href="{self.to.get_absolute_url()}">Terapia Ocupacional Ana</a>', lista)

    def test_ningun_enlace_del_bloque_lleva_noindex_ni_da_error(self):
        hrefs = re.findall(r'href="(/[^"]+)"', self._bloque())
        self.assertTrue(hrefs)
        for href in hrefs:
            r = self.client.get(href)
            self.assertEqual(r.status_code, 200, href)
            self.assertNotIn('noindex', _robots(r.content.decode()), href)

    def test_los_numeros_salen_de_la_base(self):
        lista = self._lista()
        kine = lista.split('data-rubro="kinesiologia"', 1)[1].split('</li>', 1)[0]
        self.assertIn('<span>2 perfiles, 1 con el registro comprobado</span>', kine)
        fono = lista.split('data-rubro="fonoaudiologia"', 1)[1].split('</li>', 1)[0]
        self.assertIn('<span>2 perfiles</span>', fono)
        to = lista.split('data-rubro="terapia-ocupacional"', 1)[1].split('</li>', 1)[0]
        self.assertIn('<span>1 perfil</span>', to)

    def test_la_cuidadora_no_se_presenta_como_profesion_del_registro(self):
        lista = self._lista()
        cuidado = lista.split('data-rubro="cuidado-de-personas"', 1)[1].split('</li>', 1)[0]
        self.assertIn('No es una profesión del registro', cuidado)
        self.assertNotIn('con el registro comprobado', cuidado)
        kine = lista.split('data-rubro="kinesiologia"', 1)[1].split('</li>', 1)[0]
        self.assertNotIn('No es una profesión del registro', kine)

    def test_dice_lo_que_serviplace_comprueba_de_verdad(self):
        bloque = self._bloque()
        self.assertIn('<strong>Registro de salud comprobado</strong>', bloque)
        self.assertIn('Superintendencia de Salud', bloque)
        # No todos lo tienen: el texto no puede prometer que todo perfil está revisado.
        self.assertIn('Si un perfil no tiene el sello', bloque)

    def test_va_despues_del_paso_a_paso_y_antes_de_la_lista_de_profesiones(self):
        h = self._html()
        inicio = h.index('<section class="guia-oferta"')
        self.assertLess(h.index('<h2>Cómo buscar en el registro, paso a paso</h2>'), inicio)
        self.assertLess(inicio, h.index('<h2>Qué profesiones aparecen en el registro</h2>'))

    def test_sin_signo_de_apertura_ni_rayas(self):
        bloque = self._bloque()
        for prohibido in ('¿', '¡', '—', '–'):
            self.assertNotIn(prohibido, bloque)

    def test_las_consultas_no_crecen_con_los_perfiles(self):
        """G-04: el bloque no hace una consulta por rubro ni por perfil."""
        self._html()  # la primera visita calienta lo que se cachea por proceso
        with CaptureQueriesContext(connection) as antes:
            self._html()
        for i in range(3):
            self._perfil(f'Psicóloga {i}', 'psicologia', self.pudahuel)
            self._perfil(f'Nutri {i}', 'nutricion')
            self._perfil(f'TO extra {i}', 'terapia-ocupacional', self.pudahuel)
        with CaptureQueriesContext(connection) as despues:
            h = self._html()
        self.assertIn('data-rubro="psicologia"', self._lista(h))
        self.assertEqual(len(despues), len(antes))


class SinOferta(Base):

    def test_sin_perfiles_de_salud_queda_el_texto_sin_lista_vacia(self):
        self._perfil('Gásfiter', 'gasfiteria')
        bloque = self._bloque()
        self.assertNotIn('<ul class="guia-oferta-lista">', bloque)
        self.assertIn('buscador de servicios', bloque)

    def test_las_otras_guias_no_llevan_el_bloque(self):
        self._perfil('Kine', 'kinesiologia')
        for slug in POR_SLUG:
            if slug == SALUD:
                continue
            self.assertNotIn('class="guia-oferta"', self._html(slug), slug)


class InicioDeActividadesLlevaAPublicar(Base):

    def test_enlace_a_publicar_la_ficha_despues_del_paso_a_paso(self):
        h = self._html(SII)
        cuerpo = self._cuerpo(h)
        url = reverse('core:para_profesionales')
        m = re.search(rf'<a href="{re.escape(url)}">([^<]+)</a>', cuerpo)
        self.assertTrue(m, 'falta el enlace a /profesionales/ en el cuerpo')
        self.assertIn('publicar tu ficha gratis', m.group(1).lower())
        posicion = m.start()
        self.assertLess(cuerpo.index('<h2>Cómo hacerlo en línea</h2>'), posicion)
        self.assertLess(posicion, cuerpo.index('<h2>Si te paga una empresa y aún no tienes inicio de actividades</h2>'))
