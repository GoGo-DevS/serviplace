"""Reseñas de clientes y destacado pagado (21-12-2026).

Reseñas: solo con el link del profesional, cada link sirve una vez, nada se
publica sin aprobación, el promedio vive en la ficha (sin consulta por tarjeta)
y el marcado AggregateRating sale solo con reseñas visibles.
Destacado: elegir no destaca, confirmar el pago sí, una sola vez, con lo
cobrado copiado, y al vencer deja de subir en los listados sin tarea diaria.
"""
import json
import re
from datetime import timedelta
from io import StringIO
from urllib.parse import urlparse

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Category, Commune, CompraDestacado, PlanDestacado, Provider, Region, Resena
from .resenas import link_para


class Base(TestCase):
    def setUp(self):
        region = Region.objects.create(name='RM', slug='rm', is_active=True)
        self.comuna = Commune.objects.create(region=region, name='Maipú', slug='maipu', is_active=True)
        call_command('seed_categorias', stdout=StringIO())
        self.categoria = Category.objects.get(slug='gasfiteria')
        self.n = 0
        self.duenio = get_user_model().objects.create_user('suegro', 'suegro@example.com', 'clave-segura-123')
        self.staff = get_user_model().objects.create_user('diego', 'd@example.com', 'clave-segura-123', is_staff=True)
        self.p = self.ficha('ServiRL', owner=self.duenio)

    def ficha(self, nombre, owner=None, **kw):
        self.n += 1
        owner = owner or get_user_model().objects.create_user(f'u{self.n}', f'u{self.n}@example.com', 'x-123-segura')
        return Provider.objects.create(
            owner=owner, business_name=nombre, contact_name='Contacto', category=self.categoria,
            commune=self.comuna, sector='Centro', description='Trabajo bien hecho.',
            short_description='Gasfitería a domicilio.', phone=f'+56 9 7186 00{self.n:02d}',
            whatsapp_number=f'5697186{self.n:04d}', **kw)

    def ruta(self, url):
        return urlparse(url).path

    def resenar(self, url=None, **datos):
        url = url or self.ruta(link_para(self.p))
        datos = {'autor': 'Juan Pérez', 'estrellas': 5, 'texto': 'Llegó a la hora y dejó todo funcionando.',
                 'contrato': 'on', **datos}
        return self.client.post(url, datos)


class Resenas(Base):
    def test_el_link_del_profesional_deja_una_resena_que_no_se_publica_sola(self):
        r = self.resenar()
        self.assertContains(r, 'Gracias por tu reseña')
        resena = Resena.objects.get()
        self.assertEqual((resena.estado, resena.provider), (Resena.PENDIENTE, self.p))
        self.p.refresh_from_db()
        self.assertEqual(self.p.resenas_count, 0)
        self.assertNotContains(self.client.get(self.p.get_absolute_url()), 'Llegó a la hora')

    def test_cada_link_sirve_una_sola_vez(self):
        url = self.ruta(link_para(self.p))
        self.resenar(url)
        r = self.resenar(url, autor='Otro')
        self.assertContains(r, 'Este link ya se usó')
        self.assertEqual(Resena.objects.count(), 1)

    def test_un_link_alterado_no_sirve(self):
        url = self.ruta(link_para(self.p))
        otro = self.ficha('Competencia')
        falso = url.replace(f'/{self.p.pk}.', f'/{otro.pk}.', 1)
        self.assertEqual(self.client.get(falso).status_code, 404)
        self.assertEqual(self.resenar(falso).status_code, 404)
        self.assertFalse(Resena.objects.exists())

    def test_el_duenio_no_puede_resenarse(self):
        self.client.force_login(self.duenio)
        self.assertContains(self.resenar(), 'No puedes reseñar tu propia ficha')
        self.assertFalse(Resena.objects.exists())

    def test_sin_marcar_que_contrato_no_se_guarda(self):
        r = self.resenar(contrato='')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Resena.objects.exists())

    def test_aprobar_publica_y_guarda_el_promedio_en_la_ficha(self):
        self.resenar(estrellas=5)
        self.resenar(estrellas=4, autor='Ana Soto')
        self.client.force_login(self.staff)
        for r in Resena.objects.all():
            self.client.post(reverse('accounts:comprobaciones'), {'accion': 'resena_publicar', 'resena': r.pk})
        self.p.refresh_from_db()
        self.assertEqual((self.p.resenas_count, str(self.p.resenas_promedio)), (2, '4.50'))
        html = self.client.get(self.p.get_absolute_url()).content.decode()
        self.assertIn('Juan P.', html)
        self.assertNotIn('Juan Pérez', html)  # el apellido no se publica
        datos = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        perfil = next(d for d in datos if d.get('@id', '').endswith('#perfil'))
        self.assertEqual(perfil['aggregateRating']['reviewCount'], 2)
        self.assertEqual(perfil['aggregateRating']['ratingValue'], '4.50')

    def test_rechazar_no_publica_ni_cuenta(self):
        self.resenar(estrellas=1)
        self.client.force_login(self.staff)
        self.client.post(reverse('accounts:comprobaciones'),
                         {'accion': 'resena_rechazar', 'resena': Resena.objects.get().pk})
        self.p.refresh_from_db()
        self.assertEqual(self.p.resenas_count, 0)
        self.assertNotIn('aggregateRating', self.client.get(self.p.get_absolute_url()).content.decode())

    def test_solo_el_staff_modera(self):
        self.resenar()
        self.client.force_login(self.duenio)
        r = self.client.post(reverse('accounts:comprobaciones'),
                             {'accion': 'resena_publicar', 'resena': Resena.objects.get().pk})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(Resena.objects.get().estado, Resena.PENDIENTE)

    def test_el_duenio_responde_y_otro_no_puede(self):
        self.resenar()
        resena = Resena.objects.get()
        resena.estado = Resena.PUBLICADA
        resena.save()
        intruso = get_user_model().objects.create_user('otro', 'o@example.com', 'x-123-segura')
        self.client.force_login(intruso)
        r = self.client.post(reverse('accounts:mis_resenas', args=[self.p.slug]),
                             {'resena': resena.pk, 'respuesta': 'Spam'})
        self.assertEqual(r.status_code, 404)
        self.client.force_login(self.duenio)
        self.client.post(reverse('accounts:mis_resenas', args=[self.p.slug]),
                         {'resena': resena.pk, 'respuesta': 'Gracias, Juan.'})
        self.assertContains(self.client.get(self.p.get_absolute_url()), 'Gracias, Juan.')

    def test_el_listado_no_hace_una_consulta_por_tarjeta(self):
        for i in range(4):
            f = self.ficha(f'Gásfiter {i}')
            Resena.objects.create(provider=f, nonce=f'n{i}', autor='A', estrellas=5, texto='Muy bueno el trabajo.',
                                  estado=Resena.PUBLICADA)
        url = reverse('directory:listado_rubro', args=['gasfiteria'])
        self.client.get(url)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as con:
            html = self.client.get(url).content.decode()
        self.assertIn('★ 5,0', html)
        self.assertFalse([q for q in con.captured_queries if 'directory_resena' in q['sql']])


class Destacado(Base):
    def setUp(self):
        super().setUp()
        self.plan = PlanDestacado.objects.create(nombre='Destacado 7 días', dias=7, precio=4990, activo=True)
        self.otro = self.ficha('AAA Gasfitería')  # sale antes por orden alfabético

    def orden(self):
        return list(Provider.objects.publicos().por_confianza().values_list('business_name', flat=True))

    def test_la_migracion_deja_dos_planes_apagados_y_sin_precio(self):
        self.assertEqual(PlanDestacado.objects.filter(nombre__in=['Destacado 7 días', 'Destacado 30 días'],
                                                      precio__isnull=True, activo=False).count(), 2)

    def test_un_plan_sin_precio_no_se_activa(self):
        plan = PlanDestacado(nombre='x', dias=7, activo=True)
        with self.assertRaises(ValidationError):
            plan.full_clean()

    def test_elegir_no_destaca_y_confirmar_si(self):
        compra = CompraDestacado.elegir(self.p, self.plan)
        self.assertEqual(self.orden()[0], 'AAA Gasfitería')
        self.assertTrue(compra.confirmar_pago(CompraDestacado.MANUAL))
        self.assertEqual(self.orden()[0], 'ServiRL')
        self.p.refresh_from_db()
        self.assertTrue(self.p.destacado_vigente)

    def test_confirmar_dos_veces_no_suma_dias(self):
        compra = CompraDestacado.elegir(self.p, self.plan)
        compra.confirmar_pago(CompraDestacado.MANUAL)
        hasta = Provider.objects.get(pk=self.p.pk).destacado_hasta
        self.assertFalse(compra.confirmar_pago(CompraDestacado.MANUAL))
        self.assertEqual(Provider.objects.get(pk=self.p.pk).destacado_hasta, hasta)

    def test_otro_plan_suma_los_dias_al_final(self):
        CompraDestacado.elegir(self.p, self.plan).confirmar_pago(CompraDestacado.MANUAL)
        hasta = Provider.objects.get(pk=self.p.pk).destacado_hasta
        CompraDestacado.elegir(Provider.objects.get(pk=self.p.pk), self.plan).confirmar_pago(CompraDestacado.MANUAL)
        self.assertEqual(Provider.objects.get(pk=self.p.pk).destacado_hasta, hasta + timedelta(days=7))

    def test_lo_cobrado_no_cambia_si_cambia_el_precio(self):
        compra = CompraDestacado.elegir(self.p, self.plan)
        self.plan.precio = 9990
        self.plan.save()
        compra.refresh_from_db()
        self.assertEqual(compra.monto, 4990)

    def test_vencido_deja_de_subir_sin_tarea_diaria(self):
        Provider.objects.filter(pk=self.p.pk).update(is_featured=True,
                                                    destacado_hasta=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.orden()[0], 'AAA Gasfitería')
        self.assertNotIn('ficha-destacada', self.client.get(
            reverse('directory:listado_rubro', args=['gasfiteria'])).content.decode())

    def test_una_cortesia_sin_fecha_no_se_vende(self):
        Provider.objects.filter(pk=self.p.pk).update(is_featured=True)
        with self.assertRaises(ValidationError):
            CompraDestacado.elegir(Provider.objects.get(pk=self.p.pk), self.plan)

    def test_plan_apagado_o_sin_precio_no_se_elige(self):
        self.plan.activo = False
        self.plan.save()
        with self.assertRaises(ValidationError):
            CompraDestacado.elegir(self.p, self.plan)

    def test_una_cancelada_no_se_confirma(self):
        compra = CompraDestacado.elegir(self.p, self.plan)
        CompraDestacado.elegir(self.p, self.plan)  # cancela la anterior
        compra.refresh_from_db()
        self.assertEqual(compra.estado, CompraDestacado.CANCELADA)
        with self.assertRaises(ValidationError):
            compra.confirmar_pago(CompraDestacado.MANUAL)
        self.assertFalse(Provider.objects.get(pk=self.p.pk).is_featured)

    @override_settings(DEFAULT_CONTACT_WHATSAPP='+56 9 1111 2222')
    def test_flujo_del_panel_y_comprobaciones(self):
        self.client.force_login(self.duenio)
        url = reverse('accounts:destacar', args=[self.p.slug])
        self.assertContains(self.client.get(url), '$4.990')
        r = self.client.post(url, {'plan': self.plan.pk}, follow=True)
        self.assertContains(r, 'wa.me/56911112222')
        self.assertFalse(Provider.objects.get(pk=self.p.pk).is_featured)
        # El dueño no puede confirmarse el pago.
        compra = CompraDestacado.objects.get()
        self.assertEqual(self.client.post(reverse('accounts:comprobaciones'),
                                          {'accion': 'destacado_pagado', 'compra': compra.pk}).status_code, 404)
        self.client.force_login(self.staff)
        self.client.post(reverse('accounts:comprobaciones'), {'accion': 'destacado_pagado', 'compra': compra.pk})
        self.assertTrue(Provider.objects.get(pk=self.p.pk).destacado_vigente)
        compra.refresh_from_db()
        self.assertEqual((compra.estado, compra.confirmada_por), (CompraDestacado.PAGADA, self.staff))

    def test_la_pagina_de_otro_da_404(self):
        intruso = get_user_model().objects.create_user('otro', 'o@example.com', 'x-123-segura')
        self.client.force_login(intruso)
        self.assertEqual(self.client.get(reverse('accounts:destacar', args=[self.p.slug])).status_code, 404)
