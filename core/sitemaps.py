"""Sitemap de ServiPlace (18-10-2026).

Reglas de la auditoría de Jorge (memoria checklist-seo-tecnico):
  - solo URLs limpias: nada de ?categoria=&comuna= (eso eran URLs paramétricas
    que dispersaban la autoridad);
  - solo URLs que responden 200: ni redirecciones (/sumate/ era una) ni
    listados vacíos (responden 404 a propósito);
  - las pruebas piden cada <loc>; no basta con leer el generador.
"""
from collections import Counter

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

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
    cada perfil una vez por rubro, grupo, comuna y rubro×comuna.
    """
    changefreq = 'weekly'
    protocol = 'https'

    def items(self):
        minimo = max(1, int(getattr(settings, 'MIN_PERFILES_INDEXAR', 1)))
        conteo, ultima, prioridad = Counter(), {}, {}

        def sumar(url, fecha, prio):
            conteo[url] += 1
            ultima[url] = max(ultima[url], fecha) if url in ultima else fecha
            prioridad[url] = prio

        publicos = (Provider.objects.publicos().select_related('category', 'commune')
                    .prefetch_related('otras_categorias'))
        for p in publicos:
            categorias = {p.category, *p.otras_categorias.all()}
            for c in categorias:
                sumar(reverse('directory:listado_rubro', kwargs={'rubro': c.slug}), p.updated_at, 0.7)
                sumar(reverse('directory:listado_rubro_comuna', kwargs={'rubro': c.slug, 'comuna': p.commune.slug}),
                      p.updated_at, 0.9)
            for grupo in {c.group for c in categorias}:
                slug = Category.GROUP_SLUGS.get(grupo)
                if slug:
                    sumar(reverse('directory:listado_rubro', kwargs={'rubro': slug}), p.updated_at, 0.6)
            sumar(reverse('directory:listado_comuna', kwargs={'comuna': p.commune.slug}), p.updated_at, 0.7)
        return sorted((url, ultima[url], prioridad[url]) for url, n in conteo.items() if n >= minimo)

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
