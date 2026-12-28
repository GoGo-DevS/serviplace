"""Contenido informativo de @serviplace.cl (27-12-2026).

Diego: "que subamos más historias automáticas de la ficha, unas cinco al día,
y además hacer contenido, con la misma estética de ServiPlace, carruseles o
stories informativas".

Dos bancos, escritos a mano y aprobados por Diego antes de salir:

- TIPS: historias de 1080x1920. Llenan los turnos de la historia del día
  cuando no hay una ficha con la casilla marcada que pueda salir
  (instagram.publicar_historia_del_dia).
- CARRUSELES: publicaciones del feed, láminas de 1080x1350 (4:5). Salen los
  lunes, miércoles y viernes, en el orden del banco, y ninguna se repite
  (instagram.publicar_carrusel). Cuando se acaban, no sale nada más hasta
  que se agreguen otros.

Reglas del texto (voz de marca de ServiPlace y de Diego): sin emojis ni
flechas, sin signo de apertura de pregunta, sin rayas, frases cortas, y nada
que ServiPlace no haga de verdad. Un sello dice qué se comprobó, no que
alguien sea bueno. Ningún número inventado.

Se dibuja con Pillow y las fuentes del sitio, igual que la historia de la
ficha (directory/historia.py), así todo lo que sale en la cuenta se ve de la
misma familia.
"""
import io

from PIL import Image, ImageDraw

from directory.historia import (ACENTO, ALTO, ANCHO, CUADRICULA, DESC, ETIQUETA, FONDO, MARCA, NEGRITA, TEXTO,
                                TINTA, TITULO, _forma, _fuente, _limpio, _logo)

# Subirlo cuando cambie el dibujo o un texto: cambia la ?v= de las URL y nadie
# recibe la imagen vieja guardada.
DISENO = 1

LAMINA_ALTO = 1350
CLARO, CUADRICULA_CLARA = '#f1f5f9', '#e2e8f0'
GRIS_CLARO, GRIS_PIE = '#cbd5e1', '#94a3b8'

TIPS = [
    {'slug': 'sello-whatsapp', 'etiqueta': 'Los sellos de ServiPlace', 'titulo': 'WhatsApp confirmado',
     'texto': 'Quien publicó la ficha nos escribió desde ese número con un código. '
              'Cuando tocas el botón, le escribes directo a esa persona.'},
    {'slug': 'publica-gratis', 'etiqueta': 'Si ofreces un servicio', 'titulo': 'Publica tu ficha gratis',
     'texto': 'Sin comisión por trabajo. El cliente te escribe directo a tu WhatsApp. '
              'Puedes subir fotos de tus trabajos y elegir más de un rubro.'},
    {'slug': 'presupuesto-un-mensaje', 'etiqueta': 'Antes de escribir', 'titulo': 'Pide presupuesto en un solo mensaje',
     'texto': 'Cuenta qué pasa, manda dos o tres fotos, di en qué comuna estás y qué días te acomodan. '
              'Así el precio que te den se parece más al real.'},
    {'slug': 'confirma-whatsapp', 'etiqueta': 'Si ya publicaste', 'titulo': 'Confirma tu WhatsApp',
     'texto': 'Toma un minuto. Tu ficha gana el sello y sale antes en los listados de tu rubro.'},
    {'slug': 'electricista-licencia', 'etiqueta': 'Antes de contratar', 'titulo': 'Electricista con licencia SEC',
     'texto': 'Pídele su número de licencia y búscalo en el buscador de instaladores autorizados por la SEC, '
              'en ChileAtiende. Toma un par de minutos.'},
    {'slug': 'fotos-de-trabajos', 'etiqueta': 'Si ofreces un servicio', 'titulo': 'Las fotos convencen más que el texto',
     'texto': 'Sube trabajos terminados, con buena luz y sin filtros. '
              'Un antes y después de un baño muestra lo que haces mejor que tres párrafos.'},
    {'slug': 'filtracion', 'etiqueta': 'En la casa', 'titulo': 'Si gotea bajo el lavaplatos',
     'texto': 'Cierra la llave de paso de ese mueble mientras llega el gásfiter. '
              'Y si no sabes dónde está la llave general, búscala hoy, antes de necesitarla.'},
    {'slug': 'sello-sec', 'etiqueta': 'Los sellos de ServiPlace', 'titulo': 'Licencia SEC',
     'texto': 'Para electricistas e instaladores de gas. '
              'Buscamos su licencia en el buscador oficial de la SEC antes de poner el sello.'},
    {'slug': 'busca-por-comuna', 'etiqueta': 'Cómo buscar', 'titulo': 'Busca por tu comuna',
     'texto': 'Elige el servicio y la comuna, y ves quién atiende cerca. '
              'Cada ficha dice si va a domicilio, atiende en su local o trabaja online.'},
    {'slug': 'comparte-tu-ficha', 'etiqueta': 'Si ya publicaste', 'titulo': 'Sube tu ficha a tus historias',
     'texto': 'En tu ficha hay un botón para bajar una historia con tus datos. '
              'Súbela a tu Instagram y etiqueta a @serviplace.cl.'},
    {'slug': 'precio-por-escrito', 'etiqueta': 'Antes de pagar', 'titulo': 'Acuerda el precio por escrito',
     'texto': 'Pide el presupuesto por WhatsApp, con lo que incluye. '
              'Si el trabajo es grande, acuerden un abono y el resto al terminar.'},
    {'slug': 'sello-salud', 'etiqueta': 'Los sellos de ServiPlace', 'titulo': 'Registro de salud',
     'texto': 'Para kinesiólogos, psicólogos, nutricionistas y otros. '
              'Lo buscamos en el Registro de Prestadores de la Superintendencia de Salud.'},
    {'slug': 'deja-tu-resena', 'etiqueta': 'Después del trabajo', 'titulo': 'Deja tu reseña',
     'texto': 'Si te atendió bien, pídele el link para dejar una reseña. '
              'Cada link sirve una vez y la revisamos antes de publicarla.'},
    {'slug': 'gas-autorizado', 'etiqueta': 'Antes de contratar', 'titulo': 'El gas lo instala alguien autorizado',
     'texto': 'Una conexión de gas mal hecha es un riesgo para toda la casa. '
              'Pide la autorización SEC del instalador antes de que empiece.'},
]

CARRUSELES = [
    {'slug': 'elegir-maestro', 'titulo': 'Cómo elegir un maestro sin conocer a nadie',
     'bajada': 'Lo que puedes revisar antes de escribirle.',
     'puntos': [('Mira las fotos de sus trabajos', 'Trabajos terminados, ojalá parecidos al tuyo. '
                                                   'Si no tiene fotos, pídeselas por WhatsApp.'),
                ('Revisa los sellos', 'WhatsApp confirmado, licencia SEC o registro de salud. '
                                      'Cada sello dice qué comprobamos.'),
                ('Pide el presupuesto por escrito', 'Que diga qué incluye, cuánto cuesta y cuánto demora.'),
                ('Pregunta por la garantía', 'Un buen maestro te dice qué hace si algo falla después.')],
     'cierre': 'Busca maestros por comuna en',
     'texto': 'Contratar a alguien que no conoces da nervio. Esto es lo que puedes revisar antes de escribirle. '
              'Guárdalo para la próxima vez que se eche a perder algo en la casa.\n\n'
              '#maestros #hogar #serviplace'},
    {'slug': 'que-dicen-los-sellos', 'titulo': 'Qué significa cada sello en ServiPlace',
     'bajada': 'Cada sello dice qué comprobamos. Nada más.',
     'puntos': [('WhatsApp confirmado', 'Quien publicó la ficha nos escribió desde ese número con un código. '
                                        'Le escribes directo a esa persona.'),
                ('Licencia SEC', 'Para electricistas e instaladores de gas. '
                                 'Buscamos su licencia en el buscador oficial de la SEC.'),
                ('Registro de salud', 'Para kinesiólogos, psicólogos, nutricionistas y otros. Aparece en el '
                                      'Registro de Prestadores de la Superintendencia de Salud.')],
     'cierre': 'Los sellos se ven en cada ficha de',
     'texto': 'Un sello no te promete un buen trabajo. Te dice qué revisamos nosotros, '
              'para que tú decidas con más datos.\n\n#serviplace #independientes #chile'},
    {'slug': 'presupuesto-por-whatsapp', 'titulo': 'Cómo pedir un presupuesto por WhatsApp',
     'bajada': 'Un mensaje bien armado te ahorra tres idas y vueltas.',
     'puntos': [('Qué pasa', 'Cuéntalo simple: el calefont no prende, el enchufe echa chispas, '
                             'la pared tiene humedad.'),
                ('Fotos o video', 'Dos o tres fotos del problema y una de lejos para ver el lugar.'),
                ('Dónde y cuándo', 'Tu comuna y los días u horarios en que pueden ir.'),
                ('Qué incluye', 'Materiales, visita y garantía. Así comparas presupuestos parejos.')],
     'cierre': 'Encuentra a quién escribirle en',
     'texto': 'Mientras mejor el primer mensaje, más rápido te responden con un precio que se parece al real. '
              'Copia el orden y úsalo con cualquier maestro.\n\n#presupuesto #maestros #serviplace'},
    {'slug': 'publica-tu-ficha', 'titulo': 'Publica tu ficha gratis en ServiPlace',
     'bajada': 'Para maestros y profesionales independientes.',
     'puntos': [('Gratis y sin comisión', 'No cobramos por publicar ni por los trabajos que consigas.'),
                ('Te escriben a tu WhatsApp', 'El cliente toca el botón y te llega el mensaje directo.'),
                ('Más de un rubro', 'Si eres gásfiter y también haces electricidad, '
                                    'lo pones en la misma ficha.'),
                ('Fotos de tus trabajos', 'Muestra lo que haces. Es lo primero que mira un cliente.')],
     'cierre': 'Publica tu ficha en', 'enlace': 'serviplace.cl/profesionales',
     'texto': 'Si trabajas por tu cuenta, tu ficha en ServiPlace es gratis y los clientes te escriben '
              'directo. Mándale este post a ese maestro que conoces y que no tiene dónde mostrar su trabajo.'
              '\n\n#independientes #emprendedores #serviplace'},
    {'slug': 'electricista-autorizado', 'titulo': 'Antes de contratar un electricista',
     'bajada': 'Un par de minutos que te pueden ahorrar un problema grande.',
     'puntos': [('Pide su licencia SEC', 'Los instaladores eléctricos autorizados tienen una licencia '
                                         'de la SEC, con su clase.'),
                ('Búscala', 'En ChileAtiende está el buscador de instaladores eléctricos y de gas '
                            'autorizados por la SEC.'),
                ('Pide el trabajo detallado', 'Qué va a cambiar, qué materiales usa y cuánto demora.')],
     'cierre': 'Las fichas con licencia comprobada llevan el sello SEC en',
     'texto': 'Con la electricidad no se improvisa. Pide la licencia y revísala antes de que empiece el '
              'trabajo.\n\n#electricista #hogar #serviplace'},
    {'slug': 'ficha-que-consigue-clientes', 'titulo': 'Cómo armar una ficha que consiga clientes',
     'bajada': 'Lo que mira alguien antes de escribirte.',
     'puntos': [('Una foto tuya o de tu logo', 'Una ficha con cara da más confianza que una sin foto.'),
                ('Trabajos terminados', 'Con buena luz. Si puedes, un antes y después.'),
                ('Una descripción concreta', 'Qué haces, en qué comunas y si vas a domicilio. '
                                             'Sin frases de relleno.'),
                ('Confirma tu WhatsApp', 'Ganas el sello y sales antes en los listados.')],
     'cierre': 'Edita tu ficha cuando quieras en',
     'texto': 'Tu ficha trabaja por ti mientras estás en otro trabajo. Estas cuatro cosas hacen la '
              'diferencia.\n\n#independientes #maestros #serviplace'},
    {'slug': 'antes-de-que-llegue', 'titulo': 'Antes de que llegue el maestro',
     'bajada': 'Para que la visita rinda.',
     'puntos': [('Despeja el lugar', 'Saca lo que estorba alrededor del problema.'),
                ('Cuenta lo que sabes', 'Desde cuándo pasa, si ya lo arreglaron antes y qué hicieron.'),
                ('Acuerden el precio antes', 'Si el presupuesto cambia al ver el problema, '
                                             'que te lo diga antes de empezar.'),
                ('Pide boleta o comprobante', 'Te sirve si después hay que revisar la garantía.')],
     'cierre': 'Encuentra maestros por comuna en',
     'texto': 'Cinco minutos de preparación y la visita sale más corta y más clara para los dos.'
              '\n\n#hogar #maestros #serviplace'},
    {'slug': 'como-funcionan-las-resenas', 'titulo': 'Cómo funcionan las reseñas en ServiPlace',
     'bajada': 'Pocas y de verdad.',
     'puntos': [('Las pide el profesional', 'Después del trabajo te manda un link para que dejes tu reseña.'),
                ('Un link, una reseña', 'Cada link sirve una sola vez.'),
                ('La revisamos antes', 'Ninguna reseña se publica sola.'),
                ('El profesional puede responder', 'Su respuesta queda debajo de tu reseña.')],
     'cierre': 'Busca profesionales en',
     'texto': 'Preferimos pocas reseñas reales a muchas inventadas. Si alguien te hizo un buen trabajo, '
              'pídele el link y déjale la suya.\n\n#reseñas #serviplace #independientes'},
    {'slug': 'domicilio-local-online', 'titulo': 'A domicilio, en su local u online',
     'bajada': 'Cada ficha dice cómo atiende.',
     'puntos': [('A domicilio', 'Va a tu casa. Revisa que tu comuna esté entre las que atiende.'),
                ('En su consulta o local', 'Vas tú. La ficha muestra la comuna.'),
                ('Online', 'Clases, asesorías o diseño por videollamada, desde cualquier comuna.')],
     'cierre': 'Busca por servicio y comuna en',
     'texto': 'Antes de escribir, fíjate cómo atiende cada profesional. Te ahorras preguntar lo que ya '
              'dice la ficha.\n\n#serviplace #servicios #chile'},
]


def tip(slug):
    return next((t for t in TIPS if t['slug'] == slug), None)


def carrusel(slug):
    return next((c for c in CARRUSELES if c['slug'] == slug), None)


def total_laminas(c):
    """Portada, un punto por lámina y el cierre (Instagram acepta hasta 10)."""
    return len(c['puntos']) + 2


# --- Dibujo ----------------------------------------------------------------------

def _lineas(texto, fuente, ancho):
    lineas, actual = [], ''
    for palabra in _limpio(texto).split():
        prueba = f'{actual} {palabra}'.strip()
        if actual and fuente.getlength(prueba) > ancho:
            lineas.append(actual)
            actual = palabra
        else:
            actual = prueba
    return [*lineas, actual] if actual else lineas


def _ajustar(texto, letra, tamanos, ancho, max_lineas):
    """El tamaño más grande en que el texto cabe en `max_lineas`."""
    for tamano in tamanos:
        fuente = _fuente(letra, tamano)
        lineas = _lineas(texto, fuente, ancho)
        if len(lineas) <= max_lineas:
            return fuente, lineas
    return fuente, lineas


def _cuadricula(img, color):
    lapiz = ImageDraw.Draw(img)
    for x in range(118, img.width, 128):
        lapiz.rectangle((x, 0, x + 9, img.height), fill=color)
    for y in range(92, img.height, 102):
        lapiz.rectangle((0, y, img.width, y + 9), fill=color)


def _marca(img, x, y, lado, color, centrada=False):
    fuente = _fuente(TITULO, int(lado * 0.93))
    ancho = lado + 14 + fuente.getlength('serviplace')
    if centrada:
        x = (img.width - ancho) / 2
    logo = _logo(lado)
    img.paste(logo, (int(x), int(y)), logo)
    ImageDraw.Draw(img).text((x + lado + 14, y + lado / 2), 'serviplace', font=fuente, fill=color, anchor='lm')


def _pildora(img, y, enlace):
    fuente = _fuente(TITULO, 56 if len(enlace) < 16 else 44)
    ancho = fuente.getlength(enlace) + 80
    _forma(img, (img.width - ancho) / 2, y, ancho, 92, MARCA, radio=22)
    ImageDraw.Draw(img).text((img.width / 2, y + 46), enlace, font=fuente, fill='#0b1216', anchor='mm')


def _jpeg(img):
    salida = io.BytesIO()
    img.save(salida, 'JPEG', quality=88, optimize=True, progressive=True)
    return salida.getvalue()


def dibujar_tip(t):
    """Historia informativa de 1080x1920, con la misma cuadrícula, marca y
    tarjeta blanca que la historia de una ficha. Lo importante queda entre
    y=250 y y=1700 (arriba Instagram pone la cuenta y abajo la respuesta)."""
    img = Image.new('RGB', (ANCHO, ALTO), FONDO)
    _cuadricula(img, CUADRICULA)
    _marca(img, 0, 262, 58, 'white', centrada=True)
    x, ancho, relleno = 58, 964, 76
    interior = ancho - 2 * relleno
    titulo, lineas_t = _ajustar(t['titulo'], TITULO, (104, 96, 88, 80, 72), interior, 4)
    texto, lineas_x = _ajustar(t['texto'], TEXTO, (56, 52, 48, 44, 40), interior, 9)
    paso_t, paso_x = int(titulo.size * 1.12), int(texto.size * 1.42)
    alto = relleno + 64 + 56 + len(lineas_t) * paso_t + 44 + len(lineas_x) * paso_x + relleno - 20
    # La tarjeta mide lo que su texto, centrada entre la marca y el pie.
    y = int(380 + (1500 - 380 - alto) / 2)
    _forma(img, x, y, ancho, alto, 'white', radio=36)
    lapiz = ImageDraw.Draw(img)
    xt, yt = x + relleno, y + relleno
    lapiz.rectangle((xt, yt, xt + 96, yt + 12), fill=MARCA)
    lapiz.text((xt, yt + 64), _limpio(t['etiqueta']).upper(), font=_fuente(ETIQUETA, 38), fill=ACENTO, anchor='ls')
    yt += 64 + 56
    for linea in lineas_t:
        lapiz.text((xt, yt), linea, font=titulo, fill=TINTA, anchor='lt')
        yt += paso_t
    yt += 44
    for linea in lineas_x:
        lapiz.text((xt, yt), linea, font=texto, fill=DESC, anchor='lt')
        yt += paso_x
    lapiz.text((ANCHO / 2, 1548), 'Más en', font=_fuente(TEXTO, 32), fill=GRIS_CLARO, anchor='mt')
    _pildora(img, 1598, 'serviplace.cl')
    return _jpeg(img)


def _pie_lamina(img, n, total, oscura):
    lapiz = ImageDraw.Draw(img)
    color = GRIS_PIE if oscura else '#64748b'
    _marca(img, 80, LAMINA_ALTO - 118, 44, 'white' if oscura else TINTA)
    lapiz.text((ANCHO - 80, LAMINA_ALTO - 96), f'{n}/{total}', font=_fuente(NEGRITA, 34), fill=color, anchor='rm')


def dibujar_lamina(c, n):
    """Lámina n (desde 1) de un carrusel, 1080x1350: portada oscura, un punto
    por lámina sobre fondo claro y el cierre oscuro con el enlace."""
    total = total_laminas(c)
    if not 1 <= n <= total:
        raise ValueError(f'El carrusel {c["slug"]} tiene {total} láminas')
    oscura = n in (1, total)
    img = Image.new('RGB', (ANCHO, LAMINA_ALTO), FONDO if oscura else CLARO)
    _cuadricula(img, CUADRICULA if oscura else CUADRICULA_CLARA)
    lapiz = ImageDraw.Draw(img)
    ancho = ANCHO - 2 * 88
    x = 88
    if n == 1:
        lapiz.rectangle((x, 300, x + 120, 314), fill=MARCA)
        fuente, lineas = _ajustar(c['titulo'], TITULO, (108, 98, 88, 80), ancho, 5)
        y = 370
        for linea in lineas:
            lapiz.text((x, y), linea, font=fuente, fill='white', anchor='lt')
            y += int(fuente.size * 1.12)
        y += 44
        fuente, lineas = _ajustar(c['bajada'], TEXTO, (48, 44, 40), ancho, 3)
        for linea in lineas:
            lapiz.text((x, y), linea, font=fuente, fill=GRIS_CLARO, anchor='lt')
            y += int(fuente.size * 1.4)
    elif n == total:
        fuente, lineas = _ajustar(c['cierre'], TITULO, (76, 68, 60), ancho, 4)
        alto = len(lineas) * int(fuente.size * 1.16)
        y = (LAMINA_ALTO - alto - 150) / 2 - 40
        for linea in lineas:
            lapiz.text((ANCHO / 2, y), linea, font=fuente, fill='white', anchor='mt')
            y += int(fuente.size * 1.16)
        _pildora(img, y + 56, c.get('enlace', 'serviplace.cl'))
    else:
        titulo, texto = c['puntos'][n - 2]
        arriba, abajo = 150, 1160
        _forma(img, 60, arriba, ANCHO - 120, abajo - arriba, 'white', radio=36)
        x, ancho = 128, ANCHO - 256
        numero = _fuente(TITULO, 160)
        fuente_t, lineas_t = _ajustar(titulo, TITULO, (92, 84, 76, 68), ancho, 3)
        fuente_x, lineas_x = _ajustar(texto, TEXTO, (60, 56, 52, 48, 44), ancho, 7)
        paso_t, paso_x = int(fuente_t.size * 1.12), int(fuente_x.size * 1.4)
        alto = 170 + 40 + len(lineas_t) * paso_t + 36 + len(lineas_x) * paso_x
        # El bloque va centrado en la tarjeta: con poco texto no queda un hueco abajo.
        y = int(arriba + (abajo - arriba - alto) / 2)
        lapiz.text((x, y), f'{n - 1:02d}', font=numero, fill=ACENTO, anchor='lt')
        y += 170 + 40
        for linea in lineas_t:
            lapiz.text((x, y), linea, font=fuente_t, fill=TINTA, anchor='lt')
            y += paso_t
        y += 36
        for linea in lineas_x:
            lapiz.text((x, y), linea, font=fuente_x, fill=DESC, anchor='lt')
            y += paso_x
    _pie_lamina(img, n, total, oscura)
    return _jpeg(img)
