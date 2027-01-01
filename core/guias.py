"""Guías de /guias/ (18-10-2026).

Contenido que posiciona HOY, sin depender de cuántos perfiles hay publicados:
preguntas literales que la gente le hace a Google (y a las IAs) antes de
contratar o al empezar a trabajar por su cuenta. Dos públicos:
  - vecinos: cómo verificar a quien van a contratar (confianza);
  - profesionales: boleta, inicio de actividades, primeros clientes.

El cuerpo de cada guía vive en templates/guias/<slug>.html. Los datos legales
están verificados contra fuentes oficiales (SII, ChileAtiende, Superintendencia
de Salud, SEC) el 18-10-2026; las fuentes van citadas al final de cada guía.
Al cambiar un dato, actualizar `actualizada`.

`preguntas` (opcional, 01-12-2026): pares (pregunta, respuesta) en texto plano.
Se muestran a la vista al final de la guía (guias/_preguntas.html) y son el
FAQPage del JSON-LD, con el mismo texto: lo que lee Google es lo que se ve.
"""
from datetime import date

GUIAS = [
    {
        # 01-12-2026 (tanda SEO): la guía con más impresiones del sitio (374 en 28 días,
        # posición 15,5). Suma la búsqueda "cómo saber si un médico está registrado" sin
        # sacar del title ni del H1 lo que ya le trae impresiones: "registro",
        # "profesional(es) de (la) salud" y "registrado". Línea base por consulta, tomada
        # antes del cambio, en GoGoCRM:
        # docs/seo-semanal/2026-12-01/datos/serviplace-linea-base-guia-salud.json
        'slug': 'verificar-registro-profesional-de-salud',
        'publico': 'vecinos',
        'titulo': 'Cómo saber si un médico o profesional de la salud está registrado',
        'title': 'Registro de médicos y profesionales de salud',
        'meta': ('Busca por nombre o RUT en el registro de la Superintendencia de Salud y verifica si un médico, '
                 'enfermera, psicólogo u otro profesional está registrado.'),
        'resumen': ('En Chile, médicos, enfermeras, psicólogos y los demás profesionales de la salud aparecen en '
                    'un registro público y gratuito de la Superintendencia de Salud. Se busca por nombre o por RUT '
                    'y toma un minuto.'),
        'rubros': ['kinesiologia', 'psicologia', 'nutricion', 'fonoaudiologia', 'terapia-ocupacional', 'enfermeria', 'podologia'],
        # 01-01-2027 (tanda SEO de demanda): 2.996 impresiones y 12 clics en 28 días, y 32
        # citas en Copilot en una semana. Quien la lee está revisando a alguien de la salud:
        # el bloque "Buscar a un profesional de la salud en tu comuna" (guias/_oferta_salud.html)
        # lo lleva a estos rubros, en este orden, solo si tienen perfiles públicos.
        # Cuidado de personas no es una profesión del registro y la guía lo dice.
        'rubros_oferta': ['kinesiologia', 'enfermeria', 'psicologia', 'nutricion', 'fonoaudiologia', 'podologia',
                          'terapia-ocupacional', 'cuidado-de-personas'],
        # Fuentes, revisadas el 01-12-2026: el buscador de rnpi.superdesalud.gob.cl (una sola
        # casilla "Buscar" y la lupa; con números busca RUT o número de registro, con letras el
        # nombre; el nombre abre la ficha) y "Conozca el Registro Nacional de Prestadores
        # Individuales de Salud" en superdesalud.gob.cl (la lista de profesiones).
        'preguntas': [
            ('¿Cómo busco a un médico por nombre?',
             'Entra a rnpi.superdesalud.gob.cl, el Registro Nacional de Prestadores Individuales de Salud, '
             'escribe su nombre y sus dos apellidos en la casilla Buscar y haz clic en la lupa. Si aparece, haz '
             'clic en su nombre para ver su título, sus especialidades y su número de registro. Con el RUT la '
             'búsqueda es más precisa.'),
            ('¿Qué hago si no aparece?',
             'Revisa cómo escribiste el nombre o el RUT: un dígito o un apellido distinto basta para no encontrar '
             'nada. Si sigue sin aparecer, pídele su nombre completo tal como figura en su título y su número de '
             'registro. Un profesional titulado puede explicarte por qué no lo encuentras; si la respuesta es '
             'vaga, busca a otra persona.'),
            ('¿El registro sirve para psicólogos y enfermeras?',
             'Sí. Además de médicos y dentistas, incluye a enfermeras, matronas, tecnólogos médicos, psicólogos, '
             'kinesiólogos, farmacéuticos y químicos farmacéuticos, bioquímicos, nutricionistas, fonoaudiólogos, '
             'terapeutas ocupacionales, técnicos en salud y auxiliares.'),
        ],
        'publicada': date(2026, 10, 18),
        'actualizada': date(2026, 12, 1),
    },
    {
        'slug': 'verificar-instalador-sec',
        'publico': 'vecinos',
        'titulo': 'Cómo saber si un electricista o un gásfiter está autorizado por la SEC',
        'title': 'Saber si un instalador está autorizado por la SEC',
        'meta': 'Qué es la licencia SEC, qué clases existen para electricidad y gas, y cómo usar el buscador oficial de instaladores autorizados antes de contratar.',
        'resumen': 'Los trabajos de gas y las instalaciones eléctricas los debe hacer un instalador autorizado por la Superintendencia de Electricidad y Combustibles (SEC). La SEC tiene un buscador público de instaladores vigentes.',
        'rubros': ['electricidad', 'gasfiteria', 'climatizacion'],
        'publicada': date(2026, 10, 18),
        'actualizada': date(2026, 10, 18),
    },
    {
        'slug': 'antes-de-contratar-un-maestro',
        'publico': 'vecinos',
        'titulo': 'Antes de contratar a un maestro: lo que conviene acordar',
        'title': 'Antes de contratar a un maestro: qué acordar',
        'meta': 'Checklist para contratar a un gásfiter, electricista, pintor o maestro constructor sin sorpresas: presupuesto por escrito, plazos, materiales, pagos y garantía.',
        'resumen': 'La mayoría de los problemas con un trabajo en la casa no vienen de un mal maestro, sino de algo que nadie dejó por escrito. Esta lista te ayuda a acordarlo antes de partir.',
        'rubros': ['gasfiteria', 'electricidad', 'construccion', 'soldadura', 'pintura', 'carpinteria', 'climatizacion'],
        'publicada': date(2026, 10, 18),
        'actualizada': date(2026, 10, 18),
    },
    {
        'slug': 'boleta-de-honorarios',
        'publico': 'profesionales',
        'titulo': 'Boleta de honorarios 2026: cómo emitirla y cuánto se retiene',
        'title': 'Boleta de honorarios 2026: emisión y retención',
        'meta': 'Cómo emitir una boleta de honorarios electrónica en el SII, por qué en 2026 se retiene el 15,25% y qué pasa cuando tu cliente es una persona y no una empresa.',
        'resumen': 'Si trabajas por tu cuenta, la boleta de honorarios se emite gratis en el sitio del SII. En 2026 la retención es de 15,25%, y quién la paga depende de si tu cliente es una empresa o una persona.',
        'rubros': [],
        'publicada': date(2026, 10, 18),
        'actualizada': date(2026, 10, 18),
    },
    {
        'slug': 'inicio-de-actividades-sii',
        'publico': 'profesionales',
        'titulo': 'Inicio de actividades en el SII para trabajar como independiente',
        'title': 'Inicio de actividades en el SII como independiente',
        'meta': 'Qué es el inicio de actividades, por qué lo necesitas para emitir boletas de honorarios y cómo hacerlo en línea en el SII con tu Clave Tributaria o ClaveÚnica.',
        'resumen': 'Para emitir boletas de honorarios electrónicas necesitas haber dado aviso de inicio de actividades en el SII, en segunda categoría. Es un trámite en línea.',
        'rubros': [],
        'publicada': date(2026, 10, 18),
        'actualizada': date(2026, 10, 18),
    },
    {
        'slug': 'primeros-clientes-independiente',
        'publico': 'profesionales',
        'titulo': 'Cómo conseguir tus primeros clientes como profesional independiente',
        'title': 'Primeros clientes como profesional independiente',
        'meta': 'Lo que funciona cuando recién empiezas por tu cuenta: tu red cercana, un link profesional para compartir, aparecer en tu comuna y pedir recomendaciones.',
        'resumen': 'Los primeros clientes casi nunca llegan por publicidad: llegan por gente que ya te conoce y por quien te encuentra cerca. Esta guía ordena lo que sirve en las primeras semanas.',
        'rubros': [],
        'publicada': date(2026, 10, 18),
        'actualizada': date(2026, 10, 18),
    },
]

POR_SLUG = {g['slug']: g for g in GUIAS}


def para_rubro(rubro):
    """Guías que conviene enlazar desde una especialidad."""
    return [g for g in GUIAS if rubro in g['rubros']]


def de_profesionales():
    return [g for g in GUIAS if g['publico'] == 'profesionales']
