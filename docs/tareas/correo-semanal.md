# Tarea: correo semanal "tu semana en ServiPlace"

**Estado:** CONSTRUIDA y APAGADA (16-12-2026, rama
`feat/metricas-y-correo-1612`). Diego: "has la tarea ahora nomas, dale con
todo". No sale ningún correo hasta que esté lo de "Lo que pone Diego" y él
prenda `CORREO_SEMANAL=1` después de revisar el ensayo.

## Lo que quedó (16-12-2026)

- `accounts/correo_semanal.py`: arma, manda y dispara. Middleware
  `CorreoSemanalMiddleware` (el sitio es su propio reloj): lunes desde las
  09:00, o martes y miércoles hasta las 21:00 si el lunes no hubo visitas; de
  a 40 correos por pasada, en otro hilo.
- `ResumenSemanal` (fila única por persona y semana, con intento reservado
  antes de llamar al servicio de correo, máximo 3 intentos) y
  `UserProfile.correo_semanal` (migración aditiva `accounts/0005`).
- Ensayo sin mandar ni escribir nada: `/cuenta/correo-semanal/` (solo
  equipo; tocar un nombre muestra su correo tal cual) y
  `python manage.py correo_semanal`.
- Baja con un clic sin sesión: link firmado y cabeceras `List-Unsubscribe`
  (Gmail muestra "Anular suscripción"). Abrir el link no da de baja: lo hace
  el botón (un antivirus que revisa links no la dispara). También desde el
  panel.
- Cuadro "Tu semana" en `/cuenta/dashboard/`, con los mismos números.
- Pruebas: `accounts/tests_correo_semanal.py` (C1-C7, ensayo, disparador,
  acción sugerida, texto).

## Para prenderlo (Render > serviplace > Environment)

1. `EMAIL_HOST=smtp-relay.brevo.com`, `EMAIL_PORT=2525` (Render gratis
   bloquea 25, 465 y 587), `EMAIL_HOST_USER` y `EMAIL_HOST_PASSWORD` (la
   clave SMTP de Brevo, no la de la cuenta). Puestas todas el 16-12.
2. `DEFAULT_FROM_EMAIL=ServiPlace <hola@serviplace.cl>` o la dirección que
   se autentique en Brevo (tiene que ser del dominio `serviplace.cl`).
3. Abrir `/cuenta/correo-semanal/`, revisar a quién le llega y abrir dos o
   tres correos de muestra.
4. Con el OK de Diego: `CORREO_SEMANAL=1`. El lunes siguiente sale solo.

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
  Desde el 16-12 tampoco suman los clics de quien toca WhatsApp en 6 fichas o
  más el mismo día (en vivo eran 179 de 372 clics del mes, de 14 visitantes).
  Se filtra en `leads/numeros.py`, así que vale igual para el panel del
  equipo, "Tu semana" y el correo.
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
