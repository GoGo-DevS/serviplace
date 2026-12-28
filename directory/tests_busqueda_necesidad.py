"""La búsqueda entiende necesidades y filtra por cómo atiende (27-12-2026).

Revisión externa de ServiPlace: "filtración" daba cero aunque hubiera gásfiter
publicados, el buscador no filtraba por modalidad y el perfil de ejemplo de
/profesionales/ mostraba "N° 000000", que se podía leer como un registro real.
Lo que se prueba es lo que nota quien busca:

- lo que escribe la gente ("filtración", "enchufe", "computador lento") trae el
  rubro, sin tildes ni mayúsculas, y el listado explica por qué;
- no se cruzan oficios ("corte de pelo" no trae electricistas);
- una búsqueda sin resultados queda en la tabla de métricas, sin datos personales;
- ?modalidad= filtra, admite varias, se conserva al paginar y al redirigir, y
  nunca deja una página de SEO local fuera de servicio ni indexada dos veces.
"""
from io import StringIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from directory.busqueda import NECESIDADES, rubros_de_la_busqueda
from directory.models import Category, Commune, Provider, Region
from directory.views import PROVEEDORES_POR_PAGINA
from leads.models import LeadEvent

User = get_user_model()
# Sin navegador, el registro de búsquedas lo trata como bot y no guarda nada.
HUMANO = {'HTTP_USER_AGENT': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1'}


class Base(TestCase):

    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.maipu = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.cat = {c.slug: c for c in Category.objects.all()}
        self.n = 0

    def _perfil(self, nombre, slug, **kw):
        self.n += 1
        duenio = User.objects.create_user(f'duenio{self.n}', password='clave-larga-de-verdad-99')
        return Provider.objects.create(
            owner=duenio, business_name=nombre, category=self.cat[slug], commune=self.maipu,
            short_description='Trabajo en Maipú.', description='Trabajo en Maipú.',
            whatsapp_number=f'+5698765{self.n:04d}', is_active=True, **kw)

    def _buscar(self, **params):
        return self.client.get(reverse('directory:provider_list'), params, **HUMANO)

    def _nombres(self, r):
        return {p.business_name for p in r.context['providers']}


class BusquedaPorNecesidad(Base):

    def setUp(self):
        super().setUp()
        self._perfil('Juan Gas', 'gasfiteria')
        self._perfil('Pedro Luz', 'electricidad')
        self._perfil('Rosa Pinta', 'pintura')
        self._perfil('Luis PC', 'soporte-computacional')
        self._perfil('Carla Pelo', 'peluqueria')

    def test_lo_que_escribe_la_gente_trae_el_rubro(self):
        casos = {
            'filtración': 'Juan Gas', 'FILTRACION': 'Juan Gas', 'fuga de agua': 'Juan Gas',
            'destapar cañería': 'Juan Gas', 'Enchufe': 'Pedro Luz', 'cortocircuito en la cocina': 'Pedro Luz',
            'pintar una pieza': 'Rosa Pinta', 'computador lento': 'Luis PC', 'corte de pelo': 'Carla Pelo',
        }
        for q, esperado in casos.items():
            self.assertIn(esperado, self._nombres(self._buscar(q=q)), q)

    def test_no_se_cruzan_oficios(self):
        self.assertEqual(self._nombres(self._buscar(q='corte de pelo')), {'Carla Pelo'})
        self.assertEqual(self._nombres(self._buscar(q='filtración')), {'Juan Gas'})
        self.assertEqual(rubros_de_la_busqueda('automatización'), [])
        self.assertEqual(rubros_de_la_busqueda('zzzzqq'), [])

    def test_el_listado_explica_por_que_muestra_ese_rubro(self):
        r = self._buscar(q='filtración')
        self.assertContains(r, 'Buscaste <b>filtración</b>: también te mostramos perfiles de Gasfitería.')
        self.assertContains(r, 'value="filtración"')  # la búsqueda original sigue a la vista
        # Si escribió el oficio, no hay nada que explicar.
        for q in ('gásfiter', 'gasfiteria', 'pintor', 'Juan Gas'):
            self.assertNotContains(self._buscar(q=q), 'también te mostramos', msg_prefix=q)

    def test_el_diccionario_usa_rubros_que_existen_y_terminos_de_una_palabra(self):
        for slug, terminos in NECESIDADES.items():
            self.assertIn(slug, self.cat, slug)
            for t in terminos:
                self.assertRegex(t, r'^[a-z]+$', f'{slug}: "{t}" debe ser una palabra sin tildes')


class BusquedasSinResultados(Base):

    def test_quedan_registradas_sin_datos_personales_y_se_ven_en_metricas(self):
        self._buscar(q='Instalar paneles solares', comuna='maipu')
        self._buscar(q='busco a juan@correo.cl o al +56 9 8765 4321')
        eventos = list(LeadEvent.objects.filter(event_type=LeadEvent.SEARCH).order_by('created_at'))
        self.assertEqual([(e.query, e.commune_slug, e.results_count) for e in eventos],
                         [('instalar paneles solares', 'maipu', 0), ('busco a # o al +#', '', 0)])
        self.assertFalse(any('@' in e.query or '8765' in e.query for e in eventos))
        self.assertTrue(all(len(e.visitor) <= 16 and '127.0.0.1' not in e.visitor for e in eventos))
        jefe = User.objects.create_user('jefe', password='clave-larga-de-verdad-99', is_staff=True)
        self.client.force_login(jefe)
        r = self.client.get(reverse('core:metricas'))
        self.assertContains(r, 'Búsquedas sin resultados')
        self.assertContains(r, 'instalar paneles solares')

    def test_la_modalidad_queda_en_el_registro(self):
        self._perfil('Juan Gas', 'gasfiteria', attends_home=True)
        self._buscar(q='gasfiter', modalidad=['online', 'domicilio'])
        e = LeadEvent.objects.get(event_type=LeadEvent.SEARCH)
        self.assertEqual(e.source_page, 'provider_list:domicilio,online')


class FiltroPorModalidad(Base):

    def setUp(self):
        super().setUp()
        self._perfil('Solo casa', 'gasfiteria', attends_home=True)
        self._perfil('Solo local', 'gasfiteria', attends_office=True)
        self._perfil('Casa y online', 'gasfiteria', attends_home=True, attends_online=True)
        self.limpia = reverse('directory:listado_rubro_comuna', kwargs={'rubro': 'gasfiteria', 'comuna': 'maipu'})

    def test_filtra_y_admite_varias_modalidades(self):
        self.assertEqual(self._nombres(self._buscar(q='gas', modalidad='domicilio')), {'Solo casa', 'Casa y online'})
        self.assertEqual(self._nombres(self._buscar(q='gas', modalidad='online')), {'Casa y online'})
        self.assertEqual(self._nombres(self._buscar(q='gas', modalidad=['domicilio', 'local'])),
                         {'Solo casa', 'Solo local', 'Casa y online'})
        self.assertEqual(self._nombres(self._buscar(q='gas', modalidad='cualquier-cosa')),
                         {'Solo casa', 'Solo local', 'Casa y online'})

    def test_las_casillas_quedan_marcadas(self):
        r = self._buscar(q='gas', modalidad='online')
        self.assertContains(r, 'name="modalidad" value="online" checked')
        self.assertContains(r, 'name="modalidad" value="domicilio">')
        self.assertContains(r, 'Limpiar filtros')

    def test_en_la_pagina_de_seo_local_filtra_pero_no_se_indexa_ni_da_404(self):
        r = self.client.get(self.limpia, {'modalidad': 'online'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._nombres(r), {'Casa y online'})
        self.assertEqual(r.context['robots'], 'noindex, follow')
        self.assertEqual(r.context['canonical'], settings.SITE_URL + self.limpia)
        # Sin nadie con esa modalidad: la página existe igual (no es una categoría vacía).
        Provider.objects.filter(attends_online=True).update(attends_online=False)
        r = self.client.get(self.limpia, {'modalidad': 'online'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'sin marcar cómo atiende')
        self.assertNotContains(r, 'Todavía no hay perfiles')

    def test_sin_modalidad_la_pagina_de_seo_local_no_cambia(self):
        r = self.client.get(self.limpia)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._nombres(r), {'Solo casa', 'Solo local', 'Casa y online'})
        self.assertEqual(r.context['canonical'], settings.SITE_URL + self.limpia)
        self.assertNotIn('modalidad', r.context['canonical'])

    def test_el_formulario_redirige_a_la_url_limpia_sin_perder_la_modalidad(self):
        r = self._buscar(categoria='gasfiteria', comuna='maipu', modalidad=['domicilio', 'online'])
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r['Location'], f'{self.limpia}?modalidad=domicilio&modalidad=online')
        r = self._buscar(categoria='gasfiteria', comuna='maipu', modalidad='domicilio', page='2')
        self.assertEqual(r['Location'], f'{self.limpia}?modalidad=domicilio&page=2')
        r = self._buscar(categoria='gasfiteria', comuna='maipu')
        self.assertEqual(r['Location'], self.limpia)

    def test_la_paginacion_conserva_la_modalidad(self):
        for i in range(PROVEEDORES_POR_PAGINA):
            self._perfil(f'Gásfiter {i:02d}', 'gasfiteria', attends_home=True)
        r = self.client.get(self.limpia, {'modalidad': 'domicilio'})
        self.assertTrue(r.context['pagina'].has_next())
        self.assertContains(r, '?modalidad=domicilio&amp;page=2')
        r = self.client.get(self.limpia, {'modalidad': 'domicilio', 'page': 2})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(all(p.attends_home for p in r.context['providers']))


class PerfilDeEjemplo(TestCase):

    def test_el_ejemplo_no_muestra_un_registro_que_parezca_real(self):
        r = self.client.get(reverse('core:para_profesionales'))
        self.assertNotContains(r, '000000')
        self.assertContains(r, 'N° de ejemplo')
