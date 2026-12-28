"""La búsqueda entiende oficios (20-10-2026).

La gente escribe "fotógrafo", "diseñador", "gasfiter" o "abogado"; los rubros
se llaman "Fotografía y video", "Diseño gráfico", "Gasfitería", "Asesoría
legal". La búsqueda comparaba la palabra con el NOMBRE del rubro y con tildes
exactas: "fotógrafo" daba cero aunque hubiera fotógrafos publicados. Acá cada
rubro tiene su nombre, su nombre de búsqueda (seo_nombre) y sinónimos, y se
compara todo sin tildes, en minúsculas y aceptando plurales.
"""
import re
import unicodedata

from .models import Category

SINONIMOS = {
    'gasfiteria': ['gasfiter', 'plomero', 'destape', 'calefont'],
    'electricidad': ['electricista', 'electrico'],
    'cerrajeria': ['cerrajero', 'llaves'],
    'climatizacion': ['aire acondicionado', 'refrigeracion', 'calefaccion'],
    'construccion': ['constructor', 'albanil', 'maestro', 'remodelacion', 'ampliacion'],
    'soldadura': ['soldador', 'reja', 'porton'],
    'carpinteria': ['carpintero', 'mueblista', 'mueble'],
    'pintura': ['pintor'],
    'jardineria': ['jardinero', 'paisajista'],
    'limpieza': ['aseo'],
    'seguridad-hogar': ['alarma', 'camaras'],
    'mecanica-automotriz': ['mecanico', 'auto', 'taller mecanico'],
    'vulcanizacion': ['vulcanizador', 'vulca', 'neumatico', 'pinchazo'],
    'kinesiologia': ['kinesiologo', 'kine'],
    'psicologia': ['psicologo', 'terapia'],
    'nutricion': ['nutricionista'],
    'fonoaudiologia': ['fonoaudiologo', 'fono'],
    'podologia': ['podologo'],
    'enfermeria': ['enfermera', 'enfermero', 'tens', 'paliativos', 'cuidados paliativos'],
    'cuidado-de-personas': ['cuidadora', 'adulto mayor', 'paliativos', 'cuidados paliativos'],
    'entrenamiento-personal': ['entrenador', 'personal trainer', 'preparador fisico'],
    'clases-particulares': ['profesor', 'profe', 'clases', 'reforzamiento'],
    'idiomas': ['ingles', 'idioma'],
    'clases-de-musica': ['guitarra', 'piano', 'musica'],
    'peluqueria': ['peluquero', 'peluquera', 'barbero'],
    'manicure-y-estetica': ['manicurista', 'unas'],
    'belleza-integral': ['belleza', 'salon de belleza', 'centro de belleza', 'estetica', 'pestanas', 'cejas'],
    'maquillaje-profesional': ['maquilladora', 'maquillador', 'maquillaje de novia', 'asesora de imagen'],
    'masajes-y-spa': ['masaje', 'masajista', 'spa', 'drenaje linfatico', 'descontracturante'],
    'tatuajes': ['tatuador', 'tattoo'],
    'contabilidad': ['contador', 'contadora', 'impuestos'],
    'diseno-grafico': ['disenador', 'disenadora', 'logo'],
    'estampado-y-ropa-personalizada': ['estampado', 'estampar', 'polera', 'poleron', 'camiseta', 'sublimacion',
                                       'serigrafia', 'bordado', 'textil'],
    'fotografia-y-video': ['fotografo', 'fotografa', 'camarografo', 'videografo'],
    'soporte-computacional': ['informatico', 'informatica', 'computador', 'notebook', 'tecnologia'],
    'desarrollo-web': ['informatico', 'informatica', 'tecnologia', 'programador', 'pagina web', 'sitio web', 'software'],
    'edicion-de-video': ['editor', 'editora', 'edicion'],
    'marketing-y-rrpp': ['marketing', 'community manager', 'redes sociales', 'relaciones publicas', 'rrpp', 'publicidad'],
    'produccion-de-eventos': ['eventos', 'matrimonio', 'cumpleanos', 'wedding planner'],
    'asesoria-legal': ['abogado', 'abogada', 'legal', 'juridico'],
    'arquitectura': ['arquitecto', 'arquitecta', 'planos', 'regularizacion'],
    'traduccion': ['traductor', 'traductora'],
    'fletes-y-logistica': ['flete', 'mudanza'],
    'gruas-y-auxilio': ['grua', 'remolque', 'auxilio en ruta'],
    'encomiendas-y-mensajeria': ['encomienda', 'mensajeria', 'courier', 'motoboy'],
    'traslados-y-turismo': ['traslado', 'transfer', 'aeropuerto'],
    'reposteria-y-dulces': ['torta', 'pasteleria'],
    'juguetes': ['juguete', 'jugueteria', 'peluche', 'didactico', 'montessori', 'juguetes educativos'],
    'maquillaje-y-cosmetica': ['maquillaje', 'cosmetica', 'cosmeticos', 'skincare', 'labial', 'sombras', 'rubor', 'delineador'],
}

# Lo que escribe quien no sabe cómo se llama el oficio (27-12-2026): "filtración"
# daba cero aunque hubiera gásfiter publicados. UNA palabra por término: _calza
# compara cada palabra de la clave por prefijo, y con frases salían cruces falsos
# ("corte de luz" calzaba con "corte de pelo"). Las palabras de tres letras o
# menos solo calzan enteras. Esta lista crece mirando la tabla "Búsquedas sin
# resultados" de /cuenta/metricas/.
NECESIDADES = {
    'gasfiteria': ['filtracion', 'fuga', 'caneria', 'destapar', 'desague', 'inodoro', 'lavaplatos', 'calefon'],
    'electricidad': ['enchufe', 'cortocircuito', 'luz', 'automatico', 'lampara', 'iluminacion'],
    'pintura': ['pintar', 'barniz'],
    'soporte-computacional': ['virus', 'formatear', 'impresora', 'wifi', 'pc'],
    'cerrajeria': ['chapa', 'cerradura'],
    'construccion': ['gotera', 'techo', 'radier', 'ceramica', 'tabique', 'humedad'],
    'soldadura': ['soldar', 'protecciones'],
    'carpinteria': ['closet', 'puerta', 'repisa'],
    'jardineria': ['pasto', 'poda', 'cesped', 'riego'],
    'limpieza': ['limpiar', 'alfombra', 'tapiz', 'sillon', 'vidrios'],
    'mecanica-automotriz': ['frenos', 'motor', 'aceite', 'embrague'],
    'fletes-y-logistica': ['trasladar', 'mudar'],
    'clases-particulares': ['matematica', 'lenguaje', 'paes', 'tareas'],
    'kinesiologia': ['esguince', 'rehabilitacion', 'lumbago'],
    'psicologia': ['ansiedad', 'depresion', 'estres'],
    'nutricion': ['dieta'],
    'podologia': ['encarnada', 'callos'],
    'peluqueria': ['pelo', 'tintura', 'alisado'],
    'fotografia-y-video': ['fotos'],
    'desarrollo-web': ['ecommerce'],
    'contabilidad': ['iva', 'sii', 'renta'],
    'asesoria-legal': ['divorcio', 'herencia', 'pension', 'demanda'],
}


def normalizar(texto):
    """Minúsculas, sin tildes ni signos: "Fotógrafa!" -> "fotografa"."""
    plano = unicodedata.normalize('NFKD', (texto or '').lower())
    plano = ''.join(c for c in plano if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', plano))


def _calza(busqueda, palabras, clave):
    # La clave entera dentro de la búsqueda: "busco editor de video".
    if re.search(rf'\b{re.escape(clave)}\b', busqueda):
        return True
    for p in palabras:
        if len(p) < 4:
            continue
        for w in clave.split():
            # "diseno" -> "diseno grafico"; "fotografos" -> "fotografo".
            if w.startswith(p) or (len(w) >= 5 and p.startswith(w)):
                return True
    return False


def rubros_de_la_busqueda(texto):
    """Los ids de los rubros que nombra la búsqueda (una consulta: son ~45)."""
    busqueda = normalizar(texto)
    if len(busqueda) < 3:
        return []
    palabras = busqueda.split()
    ids = []
    for c in Category.objects.filter(is_active=True).only('pk', 'slug', 'name', 'seo_nombre'):
        claves = [normalizar(c.name), normalizar(c.seo_nombre)] + [
            normalizar(s) for s in (*SINONIMOS.get(c.slug, ()), *NECESIDADES.get(c.slug, ()))]
        if any(clave and _calza(busqueda, palabras, clave) for clave in claves):
            ids.append(c.pk)
    return ids


def rubros_relacionados(texto, ids):
    """Los nombres de los rubros que la búsqueda trajo sin nombrarlos: "filtración"
    trae Gasfitería y el listado lo explica. Si se escribió el rubro ("gasfitería",
    "gásfiter"), no hace falta explicar nada."""
    busqueda = normalizar(texto)
    nombres = []
    for c in Category.objects.filter(pk__in=ids).only('name', 'seo_nombre').order_by('name'):
        nombre, seo = normalizar(c.name), normalizar(c.seo_nombre)
        if not any(busqueda in n or (n and n in busqueda) for n in (nombre, seo) if n) and not any(
                w.startswith(p) or p.startswith(w) for p in busqueda.split() if len(p) >= 4
                for w in f'{nombre} {seo}'.split() if len(w) >= 4):
            nombres.append(c.name)
    return nombres
