"""Sitemap de ServiPlace (18-10-2026).

Reglas de la auditoría de Jorge (memoria checklist-seo-tecnico):
  - solo URLs limpias: nada de ?categoria=&comuna= (eso eran URLs paramétricas
    que dispersaban la autoridad);
  - solo URLs que responden 200: ni redirecciones (/sumate/ era una) ni
    listados vacíos (responden 404 a propósito);
  - las pruebas piden cada <loc>; no basta con leer el generador.
"""
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from directory.indexables import listados_indexables
from directory.models import Category, Provider


class StaticViewSitemap(Sitemap):
    priority = 0.8
    changefreq = 'weekly'
    protocol = 'https'

    def items(self):
        return ['core:home', 'directory:provider_list', 'core:para_profesionales', 'core:about',
                'core:trust_and_safety', 'core:preguntas_frecuentes', 'core:contact', 'core:terms',
                'core:privacy']

    def location(self, item):
        return reverse(item)


class ListadosSitemap(Sitemap):
    """Especialidad, grupo, comuna y especialidad×comuna con perfiles públicos.
    "Gásfiter en Maipú" es la página de más valor del sitio.

    15-11-2026 — Solo entran los listados con al menos MIN_PERFILES_INDEXAR
    perfiles (settings). Medido el 13-11: 60 de 80 listados tenían UN solo
    perfil, la misma ficha repetida bajo otro título, y Google dejó 81 URLs
    "descubiertas sin indexar" y rechazó los tres hubs. Debajo del umbral el
    listado sigue abierto para la gente (200, con noindex, follow; ver
    directory/views._listado), pero no se le ofrece a Google.

    Se cuenta como la vista: rubro principal U otro rubro del perfil (del_rubro),
    cada perfil una vez por rubro, grupo, comuna y rubro×comuna
    (directory/indexables.py, con las excepciones LISTADOS_INDEXAR_SIEMPRE).
    """
    changefreq = 'weekly'
    protocol = 'https'

    def items(self):
        # La cuenta vive en directory/indexables.py: la misma lista alimenta los
        # enlaces del hub (SP-09), así el hub nunca enlaza algo que no esté aquí.
        return [(f.url, f.lastmod, f.prioridad) for f in listados_indexables()]

    def location(self, item):
        return item[0]

    def lastmod(self, item):
        return item[1]

    def priority(self, item):
        return item[2]


class ProviderSitemap(Sitemap):
    priority = 0.6
    changefreq = 'monthly'
    protocol = 'https'

    def items(self):
        return Provider.objects.publicos().only('slug', 'updated_at').order_by('slug')

    def lastmod(self, obj):
        return obj.updated_at


class GuiasSitemap(Sitemap):
    """/guias/ y cada guía, con su fecha real de actualización (core/guias.py)."""
    changefreq = 'monthly'
    protocol = 'https'

    def items(self):
        from core.guias import GUIAS
        return [None] + [g['slug'] for g in GUIAS]

    def location(self, item):
        return reverse('core:guias') if item is None else reverse('core:guia', args=[item])

    def lastmod(self, item):
        from core.guias import GUIAS, POR_SLUG
        return max(g['actualizada'] for g in GUIAS) if item is None else POR_SLUG[item]['actualizada']

    def priority(self, item):
        return 0.6 if item is None else 0.7


class ProfesionesSitemap(Sitemap):
    """/profesionales/<rubro>/: solo especialidades activas CON contenido (las
    demás responden 404 y un sitemap no publica URLs muertas)."""
    changefreq = 'monthly'
    priority = 0.7
    protocol = 'https'

    def items(self):
        from core.profesiones import PROFESIONES
        return list(Category.objects.filter(is_active=True, slug__in=list(PROFESIONES))
                    .order_by('slug').values_list('slug', flat=True))

    def location(self, item):
        return reverse('core:profesion', args=[item])
