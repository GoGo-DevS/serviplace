"""Preguntas frecuentes de ServiPlace (/preguntas-frecuentes/), 27-11-2026.

Por qué existe: desde el 15-11 ChatGPT es la principal fuente de profesionales
nuevos (GA4: 17 sesiones, 6 registros) y entra por /terminos-de-uso buscando si
ServiPlace es gratis o cobra comisión. Los términos no lo dicen en una frase.
Esta página lo responde directo, para personas y para asistentes con IA.

REGLA: cada respuesta repite algo que YA está publicado en el sitio. Fuente al
lado de cada una. Si cambia el modelo (por ejemplo, el sello Verificado pasa a
ser pagado), se cambia la fuente y esta página en el mismo commit.

Cada pregunta es (pregunta, respuesta, enlaces). La respuesta es texto plano:
es la misma que va al JSON-LD (FAQPage), así que lo que lee Google es lo que se ve.
Los enlaces van aparte, debajo de la respuesta: (texto, nombre de la URL).
"""

ACTUALIZADO = '27 de noviembre de 2026'

PREGUNTAS = [
    (
        '¿ServiPlace es gratis?',
        # llms.txt: "Directorio chileno gratuito" y "Publicar es gratis".
        'Sí. Buscar un profesional es gratis y publicar tu ficha también es gratis.',
        [('Publicar gratis', 'accounts:register')],
    ),
    (
        '¿ServiPlace cobra comisión?',
        # seguridad-y-confianza: "No cobramos comisión por trabajo ni intervenimos en la
        # contratación final". terminos-de-uso §5: el precio y las condiciones se acuerdan
        # directamente entre las partes.
        'No. ServiPlace no cobra comisión por trabajo ni intermedia el pago. El precio, los plazos '
        'y la garantía se acuerdan directo entre el cliente y el profesional.',
        [('Seguridad y confianza', 'core:trust_and_safety')],
    ),
    (
        '¿Cómo contacto a un profesional?',
        # seguridad-y-confianza: "contactan directamente a cada prestador por WhatsApp para
        # coordinar precio, disponibilidad y alcance del trabajo".
        'Entras a su ficha y le escribes directo a su WhatsApp. Ahí coordinan el precio, la '
        'disponibilidad y el alcance del trabajo.',
        [('Buscar servicios', 'directory:provider_list')],
    ),
    (
        '¿Qué comprueba ServiPlace de cada profesional?',
        # seguridad-y-confianza: "Qué significa cada sello".
        'Lo que dice cada sello de su ficha. WhatsApp confirmado: la persona nos escribió desde ese '
        'número. Registro de salud comprobado: su número aparece en el registro público de la '
        'Superintendencia de Salud y calza con su profesión. Licencia SEC comprobada: aparece como '
        'instalador autorizado en el buscador público de la SEC. Verificado: además revisamos sus '
        'datos uno por uno con la persona. Ningún sello garantiza la calidad de un trabajo.',
        [('Qué significa cada sello', 'core:trust_and_safety')],
    ),
    (
        '¿ServiPlace revisa las fichas antes de publicarlas?',
        # terminos-de-uso §2: no verifica ni modera los perfiles antes de publicarlos,
        # excepto los que tienen el badge "Verificado"; cada usuario responde por lo que publica.
        'No. Cada persona publica su ficha y responde por lo que dice. Solo las fichas con el sello '
        'Verificado tienen sus datos revisados uno por uno.',
        [('Términos de uso', 'core:terms')],
    ),
    (
        '¿Cómo publico mis servicios?',
        # llms.txt: la ficha muestra rubro, comunas, si atiende a domicilio, en local u online y
        # su formación. terminos-de-uso §4: el CV llena la ficha y nada se publica sin revisarlo.
        'Creas una cuenta gratis y completas tu ficha: tu rubro, las comunas que atiendes, si '
        'atiendes a domicilio, en un local u online, y tu WhatsApp. Si tienes tu CV, puedes subirlo '
        'para que llenemos la ficha; nada se publica sin que lo revises.',
        [('Publicar gratis', 'accounts:register'), ('Cómo funciona para profesionales', 'core:para_profesionales')],
    ),
    (
        '¿Cuánto cuesta el sello Verificado?',
        # hazte-verificado: "Por ahora el proceso es manual y gratuito durante el período de
        # lanzamiento".
        'Durante el período de lanzamiento la verificación es gratis. El proceso es manual: la pides '
        'y revisamos tus datos contigo.',
        [('Hazte Verificado', 'accounts:hazte_verificado')],
    ),
    (
        '¿ServiPlace responde por el trabajo del profesional?',
        # terminos-de-uso §5 y las recomendaciones de seguridad-y-confianza.
        'No. ServiPlace no es parte del acuerdo entre el cliente y el profesional, y no responde por '
        'la calidad ni el resultado del servicio. Antes de contratar, pide una cotización clara y no '
        'adelantes pagos grandes sin un acuerdo claro.',
        [('Recomendaciones antes de contratar', 'core:trust_and_safety')],
    ),
    (
        'Aparezco en ServiPlace y no publiqué nada: ¿cómo lo reclamo o lo borro?',
        # terminos-de-uso §3: perfiles con información pública; "Reclamar perfil" o escribirnos.
        'ServiPlace puede incluir negocios con información pública, como la de Google Maps o redes '
        'sociales. Si eres el dueño, puedes reclamar, editar o eliminar el perfil con la opción '
        '"Reclamar perfil" de su página, o escribiéndonos.',
        [('Contacto', 'core:contact')],
    ),
]


def pares():
    """(pregunta, respuesta) para el FAQPage del JSON-LD."""
    return [(p, r) for p, r, _ in PREGUNTAS]
