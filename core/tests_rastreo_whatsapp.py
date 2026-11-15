"""Rastreo de las redirecciones a WhatsApp (15-11-2026).

/prestadores/<slug>/whatsapp/ registra el clic y redirige a wa.me. Cada tarjeta
y cada ficha la enlazan (con ?desde=tarjeta y ?desde=ficha), y Google gastaba
rastreo en esas redirecciones mientras 81 páginas reales seguían "descubiertas
sin indexar" (inspección del 13-11). Ahora robots.txt las bloquea y los enlaces
van con rel="nofollow". El clic de una persona sigue igual.

Verificación al revés: sin la línea nueva de robots.txt o sin el nofollow,
las dos primeras pruebas fallan.
"""
import re

from directory.tests_seo import Base
from leads.models import LeadEvent


def _bloqueada_por_google(robots, ruta):
    """Lo que hace Googlebot: gana la regla que calza más larga; Allow gana empates.
    `*` es cualquier cosa y `$` es fin. (urllib.robotparser no entiende comodines.)"""
    mejor = None
    for linea in robots.splitlines():
        if ':' not in linea:
            continue
        clave, valor = (x.strip() for x in linea.split(':', 1))
        if clave.lower() not in ('allow', 'disallow') or not valor:
            continue
        patron = '^' + re.escape(valor).replace(r'\*', '.*').replace(r'\$', '$')
        if re.match(patron, ruta):
            largo = len(valor)
            if mejor is None or largo > mejor[0] or (largo == mejor[0] and clave.lower() == 'allow'):
                mejor = (largo, clave.lower())
    return bool(mejor and mejor[1] == 'disallow')


class RastreoWhatsapp(Base):
    def setUp(self):
        super().setUp()
        self.perfil = self._perfil('Gasfitería Uno', self.gasfiter, self.maipu)
        self._perfil('Gasfitería Dos', self.gasfiter, self.maipu)

    def test_robots_bloquea_la_redireccion_y_no_la_ficha(self):
        robots = self.client.get('/robots.txt').content.decode()
        ficha = f'/prestadores/{self.perfil.slug}/'
        self.assertTrue(_bloqueada_por_google(robots, f'{ficha}whatsapp/?desde=tarjeta'))
        self.assertTrue(_bloqueada_por_google(robots, f'{ficha}whatsapp/'))
        self.assertFalse(_bloqueada_por_google(robots, ficha), 'la ficha tiene que poder rastrearse')
        self.assertFalse(_bloqueada_por_google(robots, '/servicios/gasfiteria/maipu/'))
        self.assertFalse(_bloqueada_por_google(robots, f'{ficha}historia.jpg'))

    def test_los_enlaces_a_whatsapp_van_con_nofollow(self):
        for url in (f'/prestadores/{self.perfil.slug}/', '/servicios/gasfiteria/maipu/'):
            html = self.client.get(url).content.decode()
            enlaces = re.findall(r'<a[^>]+href="[^"]*/whatsapp/[^"]*"[^>]*>', html)
            self.assertTrue(enlaces, f'{url} no tiene botón de WhatsApp')
            for a in enlaces:
                self.assertRegex(a, r'rel="[^"]*\bnofollow\b', f'{url}: {a[:120]}')

    def test_el_clic_de_una_persona_sigue_abriendo_whatsapp_y_se_registra(self):
        antes = LeadEvent.objects.filter(event_type=LeadEvent.WHATSAPP_CLICK).count()
        r = self.client.get(f'/prestadores/{self.perfil.slug}/whatsapp/?desde=ficha',
                            HTTP_USER_AGENT='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('https://wa.me/56911112222'))
        self.assertEqual(LeadEvent.objects.filter(event_type=LeadEvent.WHATSAPP_CLICK).count(), antes + 1)
