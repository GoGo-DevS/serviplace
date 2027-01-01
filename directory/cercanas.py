"""Comunas cercanas, para enlazar entre listados (tanda SEO del 01-01-2027).

Quien busca "gásfiter en Pudahuel" y ve pocos perfiles suele aceptar a alguien de
Maipú o de Lo Prado. Cada listado por comuna enlaza el mismo servicio en las
comunas cercanas que tengan oferta, y la página de la comuna enlaza las páginas de
sus cercanas. Es el enlace interno de hermanas del método de Jorge: el texto del
enlace es la búsqueda exacta ("Gásfiter en Maipú").

La tabla parte por el foco de la tanda: Pudahuel y Maipú, que son las comunas con
más fichas. Santiago se suma porque es la comuna con más listados. "Cercana" no
siempre es limítrofe: Quinta Normal y Cerrillos no tocan Pudahuel, pero quedan a
un paso y la gente las considera del mismo sector. Por eso el bloque dice
"comunas cercanas", no "limítrofes".

Es simétrica: si Maipú nombra a Padre Hurtado, Padre Hurtado nombra a Maipú, sin
escribirlo dos veces. Los slugs son los de seed_regiones_chile (slugify del
nombre); una prueba lo comprueba, porque un slug mal escrito no falla: solo deja
de enlazar.

Una comuna se agrega a mano y con cuidado: las listas de la competencia fallaron
por comunas equivocadas. Ante la duda, no se agrega.
"""

CERCANAS = {
    'pudahuel': ('maipu', 'cerrillos', 'lo-prado', 'cerro-navia', 'quinta-normal', 'renca', 'estacion-central'),
    'maipu': ('pudahuel', 'cerrillos', 'estacion-central', 'padre-hurtado', 'san-bernardo'),
    'santiago': ('estacion-central', 'quinta-normal', 'independencia', 'recoleta', 'providencia', 'nunoa',
                 'san-joaquin', 'san-miguel', 'pedro-aguirre-cerda'),
}


def _simetrica(tabla):
    salida = {origen: list(destinos) for origen, destinos in tabla.items()}
    for origen, destinos in tabla.items():
        for destino in destinos:
            lista = salida.setdefault(destino, [])
            if origen not in lista:
                lista.append(origen)
    return {origen: tuple(d for d in destinos if d != origen) for origen, destinos in salida.items()}


_TABLA = _simetrica(CERCANAS)


def de(slug):
    """Slugs de las comunas cercanas a `slug`, en el orden de la tabla (vacío si no está)."""
    return _TABLA.get(slug, ())
