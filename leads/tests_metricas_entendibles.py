"""Que el panel de métricas se entienda solo (16-12-2026).

Diego, con la captura del panel: "no entiendo estas métricas". Criterios de
docs/tareas/metricas-entendibles.md:

  M1 Una búsqueda `{consulta}` no aparece en "sin resultados".
  M2 Cinco recargas de la misma ficha por la misma persona el mismo día
     cuentan una.
  M3 Cada número del panel trae su línea de "qué es".
  M4 El panel no hace una consulta por fila (G-04): las mismas consultas con
     1 ficha que con 50.

Y lo que inflaba los números: el equipo navegando y el dueño probando su
propio botón de WhatsApp ya no cuentan como visita.
"""
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from directory.models import Provider

from .models import LeadEvent
from .numeros import por_ficha, sumar
from .tests import HUMANO, Base

User = get_user_model()
OTRO_HUMANO = {'HTTP_USER_AGENT': 'Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120.0 Mobile'}
CLAVE = 'clave-larga-de-verdad-99'


class PanelBase(Base):

    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user('staff', password=CLAVE, is_staff=True)

    def panel(self, dias=30):
        self.client.force_login(self.staff)
        r = self.client.get(reverse('core:metricas') + f'?dias={dias}')
        self.client.logout()
        self.assertEqual(r.status_code, 200)
        return r

    def fila(self, r, nombre):
        for bloque in r.context['bloques']:
            for fila in bloque['filas']:
                if fila['nombre'] == nombre:
                    return fila
        self.fail(f'El panel no tiene la fila {nombre!r}')


class ElMoldeDelBuscadorNoEsUnaBusqueda(PanelBase):
    """M1."""

    def test_consulta_entre_llaves_no_se_registra(self):
        self.client.get(reverse('directory:provider_list') + '?q={consulta}', follow=True, **HUMANO)
        self.assertFalse(LeadEvent.objects.filter(event_type=LeadEvent.SEARCH).exists())

    def test_las_filas_viejas_con_llaves_no_salen_en_el_panel(self):
        LeadEvent.objects.create(event_type=LeadEvent.SEARCH, source_page='provider_list',
                                 query='{consulta}', results_count=0, visitor='a' * 16)
        LeadEvent.objects.create(event_type=LeadEvent.SEARCH, source_page='provider_list',
                                 query='climatizacion', results_count=0, visitor='b' * 16)
        r = self.panel()
        consultas = [f['query'] for f in r.context['sin_resultado_top']]
        self.assertEqual(consultas, ['climatizacion'])
        self.assertEqual(r.context['busquedas'], 1)
        self.assertEqual(r.context['sin_resultados'], 1)
        self.assertNotIn('{consulta}', r.content.decode())


class CincoRecargasSonUnaPersona(PanelBase):
    """M2: se guardan todas las filas, pero se cuentan personas por día."""

    def test_cinco_recargas_de_la_misma_persona_cuentan_una(self):
        for _ in range(5):
            self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.assertEqual(LeadEvent.objects.filter(event_type=LeadEvent.DETAIL_VIEW).count(), 5)
        r = self.panel()
        self.assertEqual(r.context['vistas'], 1)
        self.assertEqual(r.context['perfiles_top'][0]['visitas'], 1)

    def test_dos_personas_distintas_cuentan_dos(self):
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.client.get(self.perfil.get_absolute_url(), **OTRO_HUMANO)
        self.assertEqual(self.panel().context['vistas'], 2)

    def test_la_misma_persona_en_dos_fichas_son_dos_fichas_abiertas(self):
        otro = Provider.objects.create(
            owner=self.perfil.owner, business_name='Gásfiter Dos', contact_name='Ana', category=self.gasfiter,
            commune=self.maipu, description='Descripción.', short_description='Corta.',
            phone='+56 9 3333 4444', whatsapp_number='56933334444', is_active=True)
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.client.get(otro.get_absolute_url(), **HUMANO)
        r = self.panel()
        self.assertEqual(r.context['vistas'], 2)
        self.assertEqual(r.context['serie_dias'][0]['fichas'], 2)

    def test_las_filas_sin_hash_cuentan_una_cada_una(self):
        """Las anteriores al 18-10-2026 no tienen hash: no se pueden juntar."""
        for _ in range(3):
            LeadEvent.objects.create(event_type=LeadEvent.DETAIL_VIEW, source_page='provider_detail',
                                     provider=self.perfil)
        self.assertEqual(self.panel().context['vistas'], 3)


class LaCasaNoCuenta(PanelBase):

    def test_el_dueno_abriendo_su_ficha_y_su_whatsapp_no_suma(self):
        self.client.force_login(self.perfil.owner)
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.client.get(reverse('directory:whatsapp_redirect', args=[self.perfil.slug]), **HUMANO)
        self.perfil.refresh_from_db()
        self.assertEqual((self.perfil.views_count, self.perfil.whatsapp_clicks_count), (0, 0))
        self.assertFalse(LeadEvent.objects.exists())

    def test_el_dueno_de_otra_ficha_si_es_una_visita(self):
        vecino = User.objects.create_user('vecino', password=CLAVE)
        self.client.force_login(vecino)
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.views_count, 1)

    def test_el_equipo_buscando_y_mirando_no_suma(self):
        self.client.force_login(self.staff)
        self.client.get(reverse('directory:provider_list') + '?q=test', follow=True, **HUMANO)
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.client.get(reverse('core:home'), **HUMANO)
        self.assertFalse(LeadEvent.objects.exists())

    def test_un_perfil_publicado_por_el_equipo_igual_es_un_hecho(self):
        """Lo que no se descarta: crear cuenta y publicar son hechos, no visitas."""
        from .registro import registrar
        peticion = self.client.get(reverse('core:home'), **HUMANO).wsgi_request
        peticion.user = self.staff
        self.assertIsNotNone(registrar(peticion, LeadEvent.PROFILE_PUBLISHED, origen='prueba'))
        self.assertIsNone(registrar(peticion, LeadEvent.PAGE_VIEW, origen='prueba'))


class CadaNumeroDiceQueEs(PanelBase):
    """M3."""

    def test_cada_numero_tiene_su_explicacion(self):
        html = self.panel().content.decode()
        bloques = html[html.index('class="metricas-bloques"'):html.index('class="metricas-tablas"')]
        numeros = len(re.findall(r'<dt>', bloques))
        self.assertGreaterEqual(numeros, 15)
        self.assertEqual(len(re.findall(r'class="metricas-que"', bloques)), numeros)

    def test_abrir_el_registro_no_se_llama_registro_iniciado(self):
        html = self.panel().content.decode()
        self.assertIn('Abrieron el registro', html)
        self.assertNotIn('Registros iniciados', html)

    def test_la_conclusion_va_primero(self):
        html = self.panel().content.decode()
        self.assertIn('Qué hacer esta semana', html)
        self.assertLess(html.index('Qué hacer esta semana'), html.index('class="metricas-bloques"'))


class ComparaConElPeriodoAnterior(PanelBase):

    def test_el_periodo_anterior_sale_aparte(self):
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.client.get(self.perfil.get_absolute_url(), **OTRO_HUMANO)
        self.client.get(self.perfil.get_absolute_url(), **{'HTTP_USER_AGENT': 'Mozilla/5.0 Firefox/121.0'})
        # Una de las tres pasa a hace 10 días: con 7 días cae en el período anterior.
        LeadEvent.objects.filter(pk=LeadEvent.objects.order_by('id').first().pk).update(
            created_at=timezone.now() - timedelta(days=10))
        r = self.panel(dias=7)
        fila = self.fila(r, 'Fichas abiertas')
        self.assertEqual((fila['valor'], fila['antes'], fila['cambio']), (2, 1, 1))
        fila = self.fila(r, 'Visitantes')
        self.assertEqual((fila['valor'], fila['antes']), (2, 1))
        self.assertIn('▲ 1', self.panel(dias=7).content.decode())


class LosClicsDicenDeDondeVienen(PanelBase):
    """El 42 % de clics por ficha abierta mezclaba los clics de la tarjeta del
    listado, que no abren la ficha. La tasa ahora usa solo los de la ficha."""

    def test_clics_por_origen_y_tasa_solo_con_los_de_la_ficha(self):
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        self.client.get(reverse('directory:whatsapp_redirect', args=[self.perfil.slug]) + '?desde=ficha', **HUMANO)
        self.client.get(reverse('directory:whatsapp_redirect', args=[self.perfil.slug]) + '?desde=tarjeta',
                        **OTRO_HUMANO)
        r = self.panel()
        self.assertEqual((r.context['clics'], r.context['clics_ficha'], r.context['clics_tarjeta']), (2, 1, 1))
        self.assertEqual(r.context['tasa_clic'], 100.0)
        self.assertIn('1 desde la ficha · 1 desde la tarjeta del listado', r.content.decode())


    def test_el_desglose_nunca_da_negativo(self):
        """En vivo salió "-29 con el link directo" (16-12-2026): se restaba, y
        quien toca en la ficha y en la tarjeta contaba en las dos."""
        url = reverse('directory:whatsapp_redirect', args=[self.perfil.slug])
        self.client.get(url + '?desde=ficha', **HUMANO)
        self.client.get(url + '?desde=tarjeta', **HUMANO)
        r = self.panel()
        self.assertEqual((r.context['clics'], r.context['clics_ficha'], r.context['clics_tarjeta'],
                          r.context['clics_otros']), (1, 1, 1, 0))
        self.assertNotIn('con el link directo', r.content.decode())
        self.client.get(url, **OTRO_HUMANO)  # link directo, sin ?desde
        self.assertEqual(self.panel().context['clics_otros'], 1)


class WhatsAppEnSerie(PanelBase):
    """Un cliente no le escribe a 6 fichas el mismo día; un robot que recorre el
    listado, sí. En vivo eran 179 de los 372 clics del mes (16-12-2026). Sus
    clics no cuentan en ninguna parte (leads/numeros.py); sus visitas, sí."""

    def _fichas(self, n):
        return [Provider.objects.create(
            owner=self.perfil.owner, business_name=f'Ficha {i}', contact_name='Ana', category=self.gasfiter,
            commune=self.maipu, description='Descripción.', short_description='Corta.',
            phone='+56 9 3333 4444', whatsapp_number='56933334444', is_active=True) for i in range(n)]

    def _clic(self, ficha, cabeceras=HUMANO):
        self.client.get(reverse('directory:whatsapp_redirect', args=[ficha.slug]) + '?desde=tarjeta', **cabeceras)

    def test_seis_fichas_el_mismo_dia_es_en_serie_y_no_cuenta(self):
        for f in self._fichas(6):
            self._clic(f)
        self._clic(self.perfil, OTRO_HUMANO)  # una persona de verdad
        r = self.panel()
        self.assertEqual(r.context['en_serie'], {'personas': 1, 'clics': 6})
        self.assertEqual(self.fila(r, 'WhatsApp en serie')['valor'], 1)
        self.assertEqual((r.context['clics'], r.context['clics_tarjeta']), (1, 1))
        self.assertEqual(r.context['serie_dias'][0]['whatsapp'], 1)
        self.assertEqual([x['clics'] for x in r.context['perfiles_top']], [1])

    def test_cinco_fichas_todavia_es_una_persona(self):
        for f in self._fichas(5):
            self._clic(f)
        r = self.panel()
        self.assertEqual(r.context['en_serie'], {'personas': 0, 'clics': 0})
        self.assertEqual(r.context['clics'], 5)
        self.assertEqual(r.context['serie_dias'][0]['whatsapp'], 5)

    def test_sus_visitas_si_cuentan(self):
        for f in self._fichas(6):
            self.client.get(f.get_absolute_url(), **HUMANO)
            self._clic(f)
        r = self.panel()
        self.assertEqual((r.context['vistas'], r.context['clics']), (6, 0))

    def test_el_periodo_anterior_tampoco_los_cuenta(self):
        for f in self._fichas(6):
            self._clic(f)
        self._clic(self.perfil, OTRO_HUMANO)
        LeadEvent.objects.update(created_at=F('created_at') - timedelta(days=40))
        self.assertEqual(self.fila(self.panel(), 'Clics en WhatsApp')['antes'], 1)

    def test_el_dia_que_cruza_el_borde_del_periodo_se_mira_entero(self):
        """El hash es de un día: 3 clics antes de `desde` y 3 después son la misma serie."""
        ahora = timezone.now()
        for i, f in enumerate(self._fichas(6)):
            e = LeadEvent.objects.create(event_type=LeadEvent.WHATSAPP_CLICK, source_page='tarjeta',
                                         provider=f, visitor='robot-de-prueba1')
            LeadEvent.objects.filter(pk=e.pk).update(created_at=ahora - timedelta(hours=10 - i))
        filas = por_ficha(ahora - timedelta(hours=7), ahora)
        self.assertEqual(sumar(filas.values(), 'clics')['clics'], 0)


class ElDiagnosticoCompara(PanelBase):

    def test_fichas_abiertas_se_comparan_con_personas_que_buscaron(self):
        from core.metricas import diagnostico
        # 100 búsquedas de 40 personas, 20 fichas abiertas: 20/40 no es "pocos abren".
        self.assertEqual(diagnostico(100, 100, 0, 20, 5, 0, 0)[0], 'B')
        self.assertNotEqual(diagnostico(100, 100, 0, 20, 5, 0, 0, buscaron=40)[0], 'B')


class SinUnaConsultaPorFila(PanelBase):
    """M4 (G-04)."""

    def _consultas(self):
        self.client.force_login(self.staff)
        self.client.get(reverse('core:metricas'))
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as c:
            self.client.get(reverse('core:metricas'))
        return len(c.captured_queries)

    def test_las_mismas_consultas_con_1_y_con_50_fichas(self):
        self.client.get(self.perfil.get_absolute_url(), **HUMANO)
        con_una = self._consultas()
        dueno = self.perfil.owner
        for i in range(49):
            p = Provider.objects.create(
                owner=dueno, business_name=f'Ficha {i}', contact_name='Ana', category=self.gasfiter,
                commune=self.maipu, description='Descripción.', short_description='Corta.',
                phone='+56 9 3333 4444', whatsapp_number='56933334444', is_active=True)
            LeadEvent.objects.create(event_type=LeadEvent.DETAIL_VIEW, source_page='provider_detail',
                                     provider=p, visitor=f'{i:016d}')
            LeadEvent.objects.create(event_type=LeadEvent.WHATSAPP_CLICK, source_page='tarjeta',
                                     provider=p, visitor=f'{i:016d}')
        self.assertEqual(self._consultas(), con_una)
