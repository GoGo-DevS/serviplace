"""Qué listados se ofrecen a Google (15-11-2026; SP-20 y SP-17 ampliado el 16-11).

Una sola fuente para el sitemap (core/sitemaps.ListadosSitemap), para los
enlaces del hub (/servicios/ y los grupos, SP-09) y para el noindex de la vista
(directory/views._listado). Si cada uno contara por su lado, tarde o temprano el
hub enlazaría algo que el sitemap no tiene, o la página diría "indexable" sin
estar en el sitemap. Eso pasó: el sitemap contaba solo la comuna BASE del perfil
y la vista también la cobertura, así que un rubro×comuna con 1 perfil de base y
1 de cobertura salía indexable en la página pero no estaba en el sitemap.

Cuenta exactamente como la vista: cada perfil público una vez por rubro
(principal u otro), grupo, comuna, rubro×comuna y grupo×comuna, y en los
listados por comuna entran la base, las comunas que atiende y toda la región si
la marcó (Provider.objects.que_atienden).

Un listado queda fuera del índice (200 con "noindex, follow", fuera del sitemap
y sin enlace del hub) por una de tres razones, en `motivo`:

- 'solo_cobertura': en esa comuna ningún perfil del listado tiene su base.
- 'umbral': menos de MIN_PERFILES_INDEXAR perfiles (SP-01), salvo que la ruta
  esté en LISTADOS_INDEXAR_SIEMPRE (excepción documentada en docs/seo/backlog.md).
- 'conjunto_repetido' (SP-20): muestra EXACTAMENTE los mismos perfiles que un
  listado emparentado (grupo ⊇ rubro ⊇ rubro×comuna, grupo ⊇ grupo×comuna ⊇
  rubro×comuna, comuna ⊇ grupo×comuna y rubro×comuna). Entre los emparentados
  con el mismo conjunto se indexa el que esté en LISTADOS_INDEXAR_SIEMPRE, o si
  no hay ninguno, el de mejor PREFERENCIA (servicio en comuna, servicio, comuna,
  grupo en comuna, grupo). Dos servicios distintos con las mismas
  personas (diseño gráfico y edición de video) no están emparentados: responden
  búsquedas distintas y los dos siguen indexables.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from django.conf import settings
from django.urls import reverse

from .models import Category, Commune, Provider

UMBRAL = 'umbral'
SOLO_COBERTURA = 'solo_cobertura'
CONJUNTO_REPETIDO = 'conjunto_repetido'

# SP-20: entre listados emparentados con el mismo conjunto, cuál se indexa.
# Primero lo que la gente escribe en Google: "gásfiter en Maipú", después
# "gásfiter", después "profesionales en Maipú". Los grupos ("Hogar y oficios")
# son etiquetas del directorio que nadie busca: ceden siempre. Medido el 16-11:
# /servicios/en/san-miguel/ y /servicios/servicios-profesionales/san-miguel/
# mostraban lo mismo; "el más específico" habría dejado la del grupo.
PREFERENCIA = {'rubro_comuna': 0, 'rubro': 1, 'comuna': 2, 'grupo_comuna': 3, 'grupo': 4}


@dataclass
class Listado:
    url: str
    tipo: str            # 'rubro' | 'grupo' | 'comuna' | 'rubro_comuna' | 'grupo_comuna'
    nombre: str          # texto del enlace
    prioridad: float
    grupo: str = ''      # clave del grupo (para filtrar los rubros de un grupo)
    n: int = 0
    lastmod: datetime | None = None
    padres: tuple = ()   # URLs de los listados que lo contienen
    ids: set = field(default_factory=set)
    con_base: bool = False   # en listados por comuna: ¿algún perfil tiene ahí su base?
    motivo: str = ''         # '' = indexable
    igual_a: str = ''        # SP-20: el listado que se indexa en su lugar

    @property
    def indexable(self):
        return not self.motivo


def minimo():
    return max(1, int(getattr(settings, 'MIN_PERFILES_INDEXAR', 1)))


def excepciones():
    return set(getattr(settings, 'LISTADOS_INDEXAR_SIEMPRE', ()) or ())


def es_excepcion(path):
    return path in excepciones()


def _url_rubro(slug):
    return reverse('directory:listado_rubro', kwargs={'rubro': slug})


def _url_rubro_comuna(slug, comuna):
    return reverse('directory:listado_rubro_comuna', kwargs={'rubro': slug, 'comuna': comuna.slug})


def _url_comuna(comuna):
    return reverse('directory:listado_comuna', kwargs={'comuna': comuna.slug})


def mapa():
    """{url: Listado} de todo listado limpio con al menos un perfil público.

    Consultas fijas (perfiles, sus otros rubros, sus comunas atendidas y las
    comunas activas), sin importar cuántos perfiles haya (G-04).
    """
    comunas_por_region = defaultdict(list)
    for c in Commune.objects.filter(is_active=True).only('id', 'slug', 'name', 'region_id'):
        comunas_por_region[c.region_id].append(c)
    nombres_grupo = dict(Category.GROUP_CHOICES)
    datos = {}

    def sumar(url, p, *, base=True, **kw):
        fila = datos.get(url)
        if fila is None:
            fila = datos[url] = Listado(url=url, **kw)
        if p.pk not in fila.ids:
            fila.ids.add(p.pk)
            fila.lastmod = p.updated_at if fila.lastmod is None else max(fila.lastmod, p.updated_at)
        fila.con_base = fila.con_base or base

    publicos = (Provider.objects.publicos().select_related('category', 'commune')
                .prefetch_related('otras_categorias', 'comunas_atendidas'))
    for p in publicos:
        categorias = {p.category, *p.otras_categorias.all()} - {None}
        grupos = {c.group for c in categorias if Category.GROUP_SLUGS.get(c.group)}
        activas = [c for c in categorias if c.is_active]

        # Dónde aparece: base, comunas que marcó y toda la región (que_atienden).
        atiende = {}
        if p.commune_id and p.commune.is_active:
            atiende[p.commune_id] = p.commune
        for c in p.comunas_atendidas.all():
            if c.is_active:
                atiende.setdefault(c.pk, c)
        if p.atiende_toda_la_region and p.commune_id and p.commune.region_id:
            for c in comunas_por_region.get(p.commune.region_id, ()):
                atiende.setdefault(c.pk, c)

        for c in activas:
            g_slug = Category.GROUP_SLUGS.get(c.group)
            sumar(_url_rubro(c.slug), p, tipo='rubro', nombre=c.nombre_busqueda, prioridad=0.7, grupo=c.group,
                  padres=(_url_rubro(g_slug),) if g_slug else ())
        for g in grupos:
            sumar(_url_rubro(Category.GROUP_SLUGS[g]), p, tipo='grupo', nombre=nombres_grupo.get(g, g),
                  prioridad=0.6, grupo=g)
        for comuna in atiende.values():
            es_base = comuna.pk == p.commune_id
            sumar(_url_comuna(comuna), p, base=es_base, tipo='comuna', nombre=comuna.name, prioridad=0.7)
            for g in grupos:
                g_slug = Category.GROUP_SLUGS[g]
                sumar(_url_rubro_comuna(g_slug, comuna), p, base=es_base, tipo='grupo_comuna',
                      nombre=f'{nombres_grupo.get(g, g)} en {comuna.name}', prioridad=0.7, grupo=g,
                      padres=(_url_rubro(g_slug), _url_comuna(comuna)))
            for c in activas:
                g_slug = Category.GROUP_SLUGS.get(c.group)
                padres = [_url_rubro(c.slug), _url_comuna(comuna)]
                if g_slug:
                    padres.append(_url_rubro_comuna(g_slug, comuna))
                sumar(_url_rubro_comuna(c.slug, comuna), p, base=es_base, tipo='rubro_comuna',
                      nombre=f'{c.nombre_busqueda} en {comuna.name}', prioridad=0.9, grupo=c.group,
                      padres=tuple(padres))

    _decidir(datos)
    return datos


def _decidir(datos):
    umbral, extra = minimo(), excepciones()
    for f in datos.values():
        f.n = len(f.ids)
        if not f.con_base:
            f.motivo = SOLO_COBERTURA
        elif f.n < umbral and f.url not in extra:
            f.motivo = UMBRAL

    # SP-20: componentes de listados emparentados con el mismo conjunto. Basta
    # mirar el padre directo: el hijo está contenido en el padre, así que si el
    # hijo es igual al abuelo, el padre también es igual.
    candidatos = {u for u, f in datos.items() if f.indexable}
    raiz = {u: u for u in candidatos}

    def buscar(u):
        while raiz[u] != u:
            raiz[u] = raiz[raiz[u]]
            u = raiz[u]
        return u

    for u in candidatos:
        for padre in datos[u].padres:
            if padre in candidatos and datos[padre].ids == datos[u].ids:
                raiz[buscar(u)] = buscar(padre)

    componentes = defaultdict(list)
    for u in candidatos:
        componentes[buscar(u)].append(u)
    for miembros in componentes.values():
        if len(miembros) == 1:
            continue
        elegidas = [u for u in miembros if u in extra]
        if not elegidas:
            mejor = min(PREFERENCIA[datos[u].tipo] for u in miembros)
            elegidas = [u for u in miembros if PREFERENCIA[datos[u].tipo] == mejor]
        elegidas.sort()
        for u in miembros:
            if u not in elegidas:
                datos[u].motivo = CONJUNTO_REPETIDO
                datos[u].igual_a = elegidas[0]


def listados_indexables(datos=None):
    """Lista de Listado indexables, ordenada por URL (lo que va al sitemap)."""
    datos = mapa() if datos is None else datos
    return sorted((f for f in datos.values() if f.indexable), key=lambda f: f.url)


def enlaces_del_hub(grupo=None, limite=24, datos=None):
    """Enlaces <a> para /servicios/ (grupo=None) o para la página de un grupo.

    /servicios/: especialidades y comunas indexables.
    Grupo: las especialidades indexables de ese grupo.
    Si una especialidad salió por SP-20 (mismos perfiles que, por ejemplo, su
    página en Santiago), se enlaza la que se indexa en su lugar: así el hub no
    pierde el camino a esos perfiles y nunca enlaza algo con noindex.
    Más perfiles primero; a igual cantidad, por nombre.
    """
    datos = mapa() if datos is None else datos
    orden = lambda f: (-f.n, f.nombre.lower())
    rubros, vistos = [], set()
    for f in datos.values():
        if f.tipo != 'rubro' or (grupo is not None and f.grupo != grupo):
            continue
        destino = f if f.indexable else (datos.get(f.igual_a) if f.motivo == CONJUNTO_REPETIDO else None)
        if (destino is not None and destino.indexable and destino.tipo in ('rubro', 'rubro_comuna')
                and destino.url not in vistos):
            vistos.add(destino.url)
            rubros.append(destino)
    rubros.sort(key=orden)
    comunas = sorted((f for f in datos.values() if f.tipo == 'comuna' and f.indexable),
                     key=orden) if grupo is None else []
    return {'rubros': rubros[:limite], 'comunas': comunas[:limite]}


def rubros_para_asistentes(datos=None):
    """Qué se lista por rubro en /llms.txt (decisión del 23-11-2026).

    Lo que se le cuenta a un asistente con IA y lo que se posiciona en Google
    son decisiones distintas: un rubro con un solo perfil existe en ServiPlace y
    al asistente le sirve saberlo, aunque su listado no esté en el índice. Pero
    un ENLACE en /llms.txt es una recomendación, así que nunca apunta a un
    listado con noindex. Por cada rubro con perfiles públicos:

    - su listado, si es indexable;
    - si salió por SP-20, el listado que se indexa en su lugar (igual que el hub);
    - si no, sus listados por comuna que sí son indexables (las excepciones,
      como SP-18 con /servicios/traslados-y-turismo/santiago/);
    - si no tiene ninguna página indexable, el rubro va sin enlace.

    Devuelve (enlaces, sin_pagina): dos listas de Listado. Los rubros con más
    perfiles primero; a igual cantidad, por nombre.
    """
    datos = mapa() if datos is None else datos
    orden = lambda f: (-f.n, f.nombre.lower())
    por_rubro = destinos_indexables_por_rubro(datos)
    enlaces, sin_pagina, vistos = [], [], set()
    for f in sorted((f for f in datos.values() if f.tipo == 'rubro'), key=orden):
        destinos = por_rubro[f.url]
        if not destinos:
            sin_pagina.append(f)
        for d in destinos:
            if d.url not in vistos:
                vistos.add(d.url)
                enlaces.append(d)
    return enlaces, sin_pagina


def destinos_indexables_por_rubro(datos=None):
    """{URL del listado de un rubro: [Listado indexables que lo representan]}.

    La regla de /llms.txt (SP-21), en un solo lugar para que la usen también las
    guías (01-12-2026): un enlace nunca apunta a un listado con noindex.

    - su listado, si es indexable;
    - si no, sus propios listados por comuna que sean indexables (el que SP-20
      indexa en su lugar, o las excepciones como SP-18), con más perfiles primero;
    - si no tiene ninguno, el listado que SP-20 indexa en su lugar;
    - si no tiene ninguna página indexable, lista vacía.

    01-12-2026: los hijos van antes que `igual_a`. Cuando un mismo perfil ofrece
    varios rubros (el suegro de Diego: construcción, gasfitería, electricidad y
    soldadura en Maipú), SP-20 deja indexables los cuatro listados por comuna y
    marca `igual_a` con el primero por orden alfabético para todo el grupo: el
    rubro Gasfitería terminaba enlazando «Maestro constructor en Maipú».

    Solo trae los rubros con al menos un perfil público (los que están en el mapa).
    """
    datos = mapa() if datos is None else datos
    orden = lambda f: (-f.n, f.nombre.lower())
    hijos = defaultdict(list)
    for f in datos.values():
        if f.tipo == 'rubro_comuna' and f.indexable:
            for padre in f.padres:
                hijos[padre].append(f)
    salida = {}
    for f in datos.values():
        if f.tipo != 'rubro':
            continue
        reemplazo = datos.get(f.igual_a) if f.motivo == CONJUNTO_REPETIDO else None
        propios = sorted(hijos.get(f.url, ()), key=orden)
        if f.indexable:
            salida[f.url] = [f]
        elif propios:
            salida[f.url] = propios
        elif reemplazo is not None and reemplazo.indexable and reemplazo.tipo in ('rubro', 'rubro_comuna'):
            salida[f.url] = [reemplazo]
        else:
            salida[f.url] = []
    return salida
