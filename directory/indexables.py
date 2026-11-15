"""Qué listados se ofrecen a Google (15-11-2026).

Una sola fuente para el sitemap (core/sitemaps.ListadosSitemap) y para los
enlaces del hub (/servicios/ y los grupos, SP-09). Si cada uno contara por su
lado, tarde o temprano el hub enlazaría algo que el sitemap no tiene, o al revés.

Cuenta como la vista: cada perfil público una vez por rubro (principal u otro),
grupo, comuna base y rubro×comuna. Entra lo que llega a MIN_PERFILES_INDEXAR,
o lo que está en LISTADOS_INDEXAR_SIEMPRE (excepción documentada en
docs/seo/backlog.md) siempre que tenga al menos un perfil.

La comuna se cuenta por la BASE del perfil, no por su cobertura: una comuna con
solo perfiles de cobertura lleva noindex (directory/views._listado), y así nunca
entra aquí una página con noindex.
"""
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.urls import reverse

from .models import Category, Provider


@dataclass
class Listado:
    url: str
    tipo: str            # 'rubro' | 'grupo' | 'comuna' | 'rubro_comuna'
    nombre: str          # texto del enlace
    prioridad: float
    grupo: str = ''      # clave del grupo (para filtrar los rubros de un grupo)
    n: int = 0
    lastmod: datetime | None = None


def minimo():
    return max(1, int(getattr(settings, 'MIN_PERFILES_INDEXAR', 1)))


def excepciones():
    return set(getattr(settings, 'LISTADOS_INDEXAR_SIEMPRE', ()) or ())


def es_excepcion(path):
    return path in excepciones()


def listados_indexables():
    """Lista de Listado que pasan el umbral (o son excepción), ordenada por URL."""
    datos = {}

    def sumar(url, fecha, **kw):
        fila = datos.get(url)
        if fila is None:
            fila = datos[url] = Listado(url=url, **kw)
        fila.n += 1
        fila.lastmod = fecha if fila.lastmod is None else max(fila.lastmod, fecha)

    publicos = (Provider.objects.publicos().select_related('category', 'commune')
                .prefetch_related('otras_categorias'))
    for p in publicos:
        categorias = {p.category, *p.otras_categorias.all()}
        for c in categorias:
            sumar(reverse('directory:listado_rubro', kwargs={'rubro': c.slug}), p.updated_at,
                  tipo='rubro', nombre=c.nombre_busqueda, prioridad=0.7, grupo=c.group)
            sumar(reverse('directory:listado_rubro_comuna', kwargs={'rubro': c.slug, 'comuna': p.commune.slug}),
                  p.updated_at, tipo='rubro_comuna', nombre=f'{c.nombre_busqueda} en {p.commune.name}',
                  prioridad=0.9, grupo=c.group)
        for grupo in {c.group for c in categorias}:
            slug = Category.GROUP_SLUGS.get(grupo)
            if slug:
                sumar(reverse('directory:listado_rubro', kwargs={'rubro': slug}), p.updated_at,
                      tipo='grupo', nombre=dict(Category.GROUP_CHOICES).get(grupo, slug), prioridad=0.6, grupo=grupo)
        sumar(reverse('directory:listado_comuna', kwargs={'comuna': p.commune.slug}), p.updated_at,
              tipo='comuna', nombre=p.commune.name, prioridad=0.7)

    umbral, extra = minimo(), excepciones()
    return sorted((f for f in datos.values() if f.n >= umbral or f.url in extra), key=lambda f: f.url)


def enlaces_del_hub(grupo=None, limite=24):
    """Enlaces <a> para /servicios/ (grupo=None) o para la página de un grupo.

    /servicios/: especialidades y comunas indexables.
    Grupo: las especialidades indexables de ese grupo.
    Más perfiles primero; a igual cantidad, por nombre.
    """
    todos = listados_indexables()
    orden = lambda f: (-f.n, f.nombre.lower())
    rubros = sorted((f for f in todos if f.tipo == 'rubro' and (grupo is None or f.grupo == grupo)), key=orden)
    comunas = sorted((f for f in todos if f.tipo == 'comuna'), key=orden) if grupo is None else []
    return {'rubros': rubros[:limite], 'comunas': comunas[:limite]}
