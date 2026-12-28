"""Cinco historias al día y carruseles del feed (27-12-2026).

Diego: "que subamos más historias automáticas de la ficha, unas cinco al día,
y además hacer contenido, carruseles o stories informativas". Lo que se prueba
es lo que se nota afuera si falla:

- los textos del banco cumplen la voz de marca y caben en su lámina;
- salen cinco historias al día, ninguna ficha dos veces, y si no hay fichas, tips;
- si el sitio despierta tarde, los turnos atrasados salen de a uno, con espacio;
- un carrusel sale solo lunes, miércoles y viernes desde las 13:00, uno por
  día, en orden, y ninguno dos veces.

Nunca se llama a Instagram: se reemplaza _llamar por InstagramFalso.
"""
import io
import re
import time
from datetime import date, datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from directory import contenido, instagram
from directory.historia import TEXTO, TITULO
from directory.models import CarruselPublicado, HistoriaDiaria
from directory import tests_historia_del_dia as base
from directory.tests_historias_ig import CONECTADO, InstagramFalso

User = get_user_model()
HOY = date(2026, 12, 14)  # lunes


def _hora(h, m=0, dia=14):
    return timezone.make_aware(datetime(2026, 12, dia, h, m))


class BancoDeContenido(TestCase):
    """Los textos los lee gente: cualquier tropiezo queda publicado para siempre."""

    def _textos(self):
        for t in contenido.TIPS:
            yield t['slug'], ' '.join([t['etiqueta'], t['titulo'], t['texto']])
        for c in contenido.CARRUSELES:
            yield c['slug'], ' '.join([c['titulo'], c['bajada'], c['cierre'], c['texto'],
                                       *[f'{a} {b}' for a, b in c['puntos']]])

    def test_slugs_unicos(self):
        for banco in (contenido.TIPS, contenido.CARRUSELES):
            slugs = [x['slug'] for x in banco]
            self.assertEqual(len(slugs), len(set(slugs)))
            self.assertTrue(all(re.fullmatch(r'[a-z0-9-]{3,50}', s) for s in slugs), slugs)

    def test_voz_de_marca_sin_signo_de_apertura_rayas_ni_emojis(self):
        prohibido = re.compile('[¿¡—«»]|[\U0001F000-\U0001FAFF\u2600-\u27BF]')
        for slug, texto in self._textos():
            self.assertIsNone(prohibido.search(texto), slug)

    def test_cada_carrusel_cabe_en_instagram_y_lleva_tres_hashtags(self):
        for c in contenido.CARRUSELES:
            self.assertLessEqual(contenido.total_laminas(c), 10, c['slug'])
            self.assertGreaterEqual(len(c['puntos']), 2, c['slug'])
            self.assertEqual(len(re.findall(r'#\w+', c['texto'])), 3, c['slug'])
            self.assertLess(len(c['texto']), 2200, c['slug'])

    def test_los_textos_caben_sin_cortarse(self):
        """_ajustar devuelve más líneas que el máximo solo si ni el tamaño más
        chico alcanza: entonces el texto se saldría de la tarjeta."""
        for t in contenido.TIPS:
            self.assertLessEqual(len(contenido._ajustar(t['titulo'], TITULO, (72,), 964 - 152, 4)[1]), 4, t['slug'])
            self.assertLessEqual(len(contenido._ajustar(t['texto'], TEXTO, (40,), 964 - 152, 9)[1]), 9, t['slug'])
        for c in contenido.CARRUSELES:
            self.assertLessEqual(len(contenido._ajustar(c['titulo'], TITULO, (80,), 904, 5)[1]), 5, c['slug'])
            for titulo, texto in c['puntos']:
                self.assertLessEqual(len(contenido._ajustar(titulo, TITULO, (68,), 824, 3)[1]), 3, titulo)
                self.assertLessEqual(len(contenido._ajustar(texto, TEXTO, (44,), 824, 7)[1]), 7, titulo)

    def test_todo_se_dibuja_en_su_tamano(self):
        for t in contenido.TIPS:
            self.assertEqual(Image.open(io.BytesIO(contenido.dibujar_tip(t))).size, (1080, 1920))
        for c in contenido.CARRUSELES:
            for n in range(1, contenido.total_laminas(c) + 1):
                imagen = Image.open(io.BytesIO(contenido.dibujar_lamina(c, n)))
                self.assertEqual((imagen.format, imagen.size), ('JPEG', (1080, 1350)))
        with self.assertRaises(ValueError):
            contenido.dibujar_lamina(contenido.CARRUSELES[0], 0)

    def test_las_imagenes_se_sirven_para_que_instagram_las_baje(self):
        t, c = contenido.TIPS[0], contenido.CARRUSELES[0]
        r = self.client.get(reverse('directory:historia_tip', args=[t['slug']]), {'v': contenido.DISENO})
        self.assertEqual((r.status_code, r['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(r['X-Robots-Tag'], 'noindex')
        self.assertIn('max-age=86400', r['Cache-Control'])
        r = self.client.get(reverse('directory:carrusel_lamina', args=[c['slug'], contenido.total_laminas(c)]))
        self.assertEqual((r.status_code, r['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(self.client.get(reverse('directory:historia_tip', args=['no-existe'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('directory:carrusel_lamina', args=[c['slug'], 0])).status_code, 404)
        self.assertEqual(self.client.get(
            reverse('directory:carrusel_lamina', args=[c['slug'], contenido.total_laminas(c) + 1])).status_code, 404)


@override_settings(**CONECTADO)
class CincoAlDia(TestCase):
    setUp = base.HistoriaDelDia.setUp
    _ficha = base.HistoriaDelDia._ficha

    def _publicar(self, ahora, falso=None, **kw):
        falso = falso or InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=ahora):
            resultado = instagram.publicar_historia_del_dia(hoy=HOY, **kw)
        return resultado, falso

    def test_salen_cinco_ninguna_ficha_dos_veces_y_el_resto_son_tips_distintos(self):
        a, b = self._ficha('Gásfiter A'), self._ficha('Eléctrico B')
        for _ in range(len(instagram.TURNOS)):
            (dia, ahora), _ = self._publicar(_hora(20, 30), forzar=True)
            self.assertTrue(ahora)
        (dia, ahora), falso = self._publicar(_hora(20, 30), forzar=True)
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        filas = list(HistoriaDiaria.objects.filter(fecha=HOY).order_by('turno'))
        self.assertEqual([d.turno for d in filas], [0, 1, 2, 3, 4])
        self.assertEqual([d.provider for d in filas[:2]], [a, b])
        tips = [d.tip for d in filas[2:]]
        self.assertEqual(tips, [t['slug'] for t in contenido.TIPS[:3]])
        self.assertTrue(all(d.publicada and (d.provider is None) == bool(d.tip) for d in filas))

    def test_el_tip_se_publica_con_su_imagen_y_sin_mencion(self):
        (dia, ahora), falso = self._publicar(_hora(12))
        self.assertTrue(ahora)
        self.assertEqual((dia.tip, dia.con_mencion), (contenido.TIPS[0]['slug'], ''))
        contenedor = falso.contenedores()[0]
        self.assertEqual(contenedor['media_type'], 'STORIES')
        self.assertTrue(contenedor['image_url'].startswith(
            f'https://serviplace.cl/historias/tip/{contenido.TIPS[0]["slug"]}.jpg?v='))
        self.assertNotIn('user_tags', contenedor)

    def test_si_el_sitio_despierta_tarde_los_turnos_atrasados_salen_de_a_uno(self):
        self._ficha('Una')
        (dia, ahora), _ = self._publicar(_hora(17, 30))
        self.assertEqual((ahora, dia.turno), (True, 0))
        (dia, ahora), falso = self._publicar(_hora(17, 35))
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        (dia, ahora), _ = self._publicar(_hora(17, 30) + instagram.ESPACIO_ENTRE_HISTORIAS)
        self.assertEqual((ahora, dia.turno), (True, 1))

    def test_ningun_turno_antes_de_su_hora_ni_fuera_del_horario(self):
        self._ficha('Una')
        for ahora in (_hora(9, 59), _hora(21, 0), _hora(3)):
            self.assertIsNone(instagram.turno_pendiente(HOY, ahora))
        self.assertEqual(instagram.turnos_vencidos(_hora(10, 0)), [0])
        self.assertEqual(instagram.turnos_vencidos(_hora(14, 10)), [0, 1, 2])

    def test_el_tip_que_salio_hace_poco_espera_y_nunca_dos_veces_el_mismo_dia(self):
        primero, segundo = contenido.TIPS[0]['slug'], contenido.TIPS[1]['slug']
        HistoriaDiaria.objects.create(fecha=date(2026, 12, 13), tip=primero, media_id='x', publicada_en=_hora(12, dia=13))
        self.assertEqual(instagram.siguiente_tip(_hora(12))['slug'], segundo)
        # Si todos salieron hace poco, igual sale uno (el más antiguo), pero no uno ya usado hoy.
        HistoriaDiaria.objects.all().delete()
        for i, t in enumerate(contenido.TIPS):
            HistoriaDiaria.objects.create(fecha=date(2026, 12, 13 - i % 5), turno=i // 5, tip=t['slug'], media_id='x')
        HistoriaDiaria.objects.create(fecha=HOY, turno=0, tip=contenido.TIPS[4]['slug'], media_id='y')
        elegido = instagram.siguiente_tip(_hora(12))['slug']
        self.assertNotEqual(elegido, contenido.TIPS[4]['slug'])
        self.assertEqual(HistoriaDiaria.objects.filter(tip=elegido).order_by('fecha').first().fecha, date(2026, 12, 9))

    def test_a_los_que_no_marcaron_la_casilla_nunca_se_les_publica(self):
        self._ficha('Sin casilla', casilla=False)
        for _ in range(len(instagram.TURNOS)):
            self._publicar(_hora(20, 30), forzar=True)
        self.assertFalse(HistoriaDiaria.objects.filter(provider__isnull=False).exists())
        self.assertEqual(HistoriaDiaria.objects.exclude(tip='').count(), len(instagram.TURNOS))


@override_settings(**CONECTADO, IG_CARRUSELES=True)
class Carruseles(TestCase):

    def setUp(self):
        base.HistoriaDelDia.setUp(self)

    def _publicar(self, ahora, falso=None, **kw):
        falso = falso or InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'), \
                mock.patch.object(timezone, 'now', return_value=ahora):
            resultado = instagram.publicar_carrusel(**kw)
        return resultado, falso

    def test_publica_las_laminas_y_el_texto_en_un_carrusel(self):
        c = contenido.CARRUSELES[0]
        (fila, ahora), falso = self._publicar(_hora(13, 5))
        self.assertTrue(ahora)
        self.assertEqual((fila.slug, fila.media_id), (c['slug'], 'historia-99'))
        hijos = [d for d in falso.contenedores() if d.get('is_carousel_item') == 'true']
        self.assertEqual([d['image_url'] for d in hijos],
                         [f'https://serviplace.cl/contenido/{c["slug"]}/{n}.jpg?v={contenido.DISENO}'
                          for n in range(1, contenido.total_laminas(c) + 1)])
        padre = [d for d in falso.contenedores() if d.get('media_type') == 'CAROUSEL']
        self.assertEqual(len(padre), 1)
        self.assertEqual(padre[0]['caption'], c['texto'])
        self.assertEqual(len(padre[0]['children'].split(',')), contenido.total_laminas(c))
        self.assertEqual(len(falso.publicaciones()), 1)

    def test_solo_lunes_miercoles_y_viernes_desde_las_13(self):
        self.assertIsNone(instagram.carrusel_pendiente(_hora(12, 59)))           # lunes, antes de la hora
        self.assertIsNone(instagram.carrusel_pendiente(_hora(15, dia=15)))       # martes
        self.assertIsNone(instagram.carrusel_pendiente(_hora(21, dia=16)))       # miércoles, fuera de horario
        for dia in (14, 16, 18):
            self.assertIsNotNone(instagram.carrusel_pendiente(_hora(13, dia=dia)), dia)

    def test_uno_por_dia_en_orden_y_ninguno_dos_veces(self):
        self._publicar(_hora(13, 5))
        (fila, ahora), falso = self._publicar(_hora(18))
        self.assertFalse(ahora)
        self.assertEqual(falso.llamadas, [])
        (fila, ahora), _ = self._publicar(_hora(13, 5, dia=16))
        self.assertEqual(fila.slug, contenido.CARRUSELES[1]['slug'])
        self.assertEqual(CarruselPublicado.objects.filter(slug=contenido.CARRUSELES[0]['slug']).count(), 1)

    def test_cuando_se_acaban_no_sale_nada(self):
        for c in contenido.CARRUSELES:
            CarruselPublicado.objects.create(slug=c['slug'], media_id='x', publicada_en=_hora(13, dia=1))
        (fila, ahora), falso = self._publicar(_hora(13, 5))
        self.assertEqual((fila, ahora), (None, False))
        self.assertEqual(falso.llamadas, [])
        self.assertIsNone(instagram.carrusel_pendiente(forzar=True))

    def test_si_falla_reintenta_con_tope_y_el_boton_lo_fuerza(self):
        c = contenido.CARRUSELES[0]
        for _ in range(CarruselPublicado.MAX_INTENTOS):
            (fila, ahora), _ = self._publicar(_hora(13, 5), InstagramFalso(falla_publicar=True))
            self.assertEqual((fila.slug, ahora), (c['slug'], False))
        self.assertIn('HTTP 500', fila.error)
        # Gastado, lo automático pasa al siguiente; el botón vuelve sobre el que no salió.
        self.assertEqual(instagram.carrusel_pendiente(_hora(13, 10))['slug'], contenido.CARRUSELES[1]['slug'])
        (fila, ahora), _ = self._publicar(_hora(13, 10), forzar=True)
        self.assertEqual((fila.slug, ahora), (c['slug'], True))

    def test_si_no_se_sabe_si_salio_no_se_reintenta_solo(self):
        (fila, ahora), _ = self._publicar(_hora(13, 5), InstagramFalso(publicar_se_corta=True,
                                                                      estado_tras_publicar=None))
        self.assertFalse(ahora)
        self.assertEqual(fila.intentos, CarruselPublicado.MAX_INTENTOS)
        self.assertIn('No se pudo saber si salió', fila.error)

    def test_apagados_no_sale_ninguno_ni_con_el_boton(self):
        with override_settings(IG_CARRUSELES=False):
            self.assertIsNone(instagram.carrusel_pendiente(_hora(13, 5), forzar=True))

    def test_comprobaciones_muestra_el_siguiente_y_el_boton_lo_publica(self):
        c = contenido.CARRUSELES[0]
        jefe = User.objects.create_user('jefe', password='clave-larga-de-verdad-99', is_staff=True)
        self.client.force_login(jefe)
        r = self.client.get(reverse('accounts:comprobaciones'))
        self.assertContains(r, f'<b>Sigue:</b> {c["titulo"]}')
        self.assertContains(r, reverse('directory:carrusel_lamina', args=[c['slug'], 1]))
        self.assertContains(r, f'Quedan {len(contenido.CARRUSELES)} por publicar')
        falso = InstagramFalso()
        with mock.patch.object(instagram, '_llamar', falso), mock.patch.object(time, 'sleep'):
            r = self.client.post(reverse('accounts:comprobaciones'), {'accion': 'carrusel'}, follow=True)
        self.assertContains(r, f'Carrusel publicado: {c["titulo"]}')
        self.assertTrue(CarruselPublicado.objects.get(slug=c['slug']).publicada)

    def test_el_middleware_lanza_el_carrusel_el_dia_que_toca(self):
        from directory import middleware
        middleware._proxima_revision, middleware._hilo, middleware._hilo_carrusel = 0.0, None, None
        with override_settings(IG_HISTORIA_DEL_DIA_SOLA=True), \
                mock.patch.object(timezone, 'now', return_value=_hora(13, 5)), \
                mock.patch.object(instagram, 'publicar_del_dia_en_segundo_plano'), \
                mock.patch.object(instagram, 'publicar_carrusel_en_segundo_plano') as lanzar:
            self.client.get('/')
        lanzar.assert_called_once_with()
