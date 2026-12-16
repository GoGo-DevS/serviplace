# Tarea: correo semanal "tu semana en ServiPlace"

**Estado:** PENDIENTE. Aprobada por Diego el 16-12-2026 ("dale, pero déjalo
como tarea"). No se empieza hasta que esté lo de "Lo que pone Diego".

## Por qué

Diego: "funcionar parecido a LinkedIn, dando los datos: si lo han visitado,
si lo han clickeado, y que se manden correos automáticamente". El
profesional publica y se olvida; un correo con sus números le recuerda que
ServiPlace le trae gente, y lo empuja a completar y compartir su ficha.

## Fase 1 (lo que se construye)

1. **Correo semanal automático, lunes desde las 09:00 (Chile).** Visitas a
   su ficha y clics a su WhatsApp en la semana (lunes a domingo anterior),
   contra la semana previa, y UNA acción concreta para subirlos (la primera
   que le falte, en este orden): confirmar WhatsApp, subir fotos, marcar la
   casilla de Instagram, compartir su historia. Con el link directo.
2. **El mismo cuadro "Esta semana" en su panel** (`/cuenta/dashboard/`).
3. **Baja con un clic** en cada correo (link firmado, sin iniciar sesión).

### Reglas

- **No se mandan semanas en cero.** Solo si hubo al menos 1 visita o 1 clic.
  A quien lleve un mes en cero: un correo al mes con una mejora para su
  ficha, nada más.
- Uno por persona por semana, aunque el disparador corra varias veces
  (fila única por usuario y semana, como `HistoriaDiaria`).
- Sin correo en la cuenta = no se manda (hay cuentas "sin correo").
- No se dice "quién vio tu perfil": las visitas son anónimas y así quedan.
- Los números salen de `leads.LeadEvent` (`DETAIL_VIEW`, `WHATSAPP_CLICK`
  por `provider`), que ya descarta bots. Guarda cada evento, recargas
  incluidas, con un hash `visitor` que cambia cada día: se cuentan visitantes
  DISTINTOS por día (sumando los días), no filas, para no inflar.
- Disparador: el mismo patrón de `directory/middleware.py` (el sitio es su
  propio reloj), con interruptor por variable de entorno. Los envíos van en
  un hilo y de a pocos: no en la petición.

### Criterios falsables (cada uno con su prueba, y comprobada al revés)

- C1 Semana en cero → no sale correo.
- C2 Dos disparos el mismo lunes → un solo correo por persona.
- C3 El link de baja funciona sin sesión y, después, no sale más correo.
- C4 Los números del correo = los del panel = los de `LeadEvent` de esa semana.
- C5 Un bot no suma, y 5 recargas del mismo visitante el mismo día cuentan 1.
- C6 Un correo de un profesional nunca lleva datos de otro (G-02).
- C7 Si el servicio de correo falla, el sitio sigue y queda anotado; se reintenta.

### Verificación antes del primer envío real

Con `EMAIL_BACKEND` de prueba (locmem) en las pruebas, y un ensayo que solo
liste a quién le llegaría y con qué números, sin mandar. El primer envío
real, con OK de Diego para esa corrida.

## Lo que pone Diego (bloquea el inicio)

- Cuenta de **Brevo** (gratis hasta 300 correos al día) y su clave SMTP o API
  pegada por él en Render. Nunca en el repo ni en el chat.
- Autenticar el dominio `serviplace.cl` en Brevo (Senders & Domains): pegar
  en el DNS los registros que Brevo muestre ahí, para que no caiga en spam.

## Fase 2 (después, no ahora)

"Apareciste en N búsquedas": exige anotar cada vez que una ficha sale en un
listado. Son muchas escrituras en Neon, y ServiPlace ya se quedó sin cuota
de Neon (~18-11-2026). Primero medir el costo con un contador diario agregado.
