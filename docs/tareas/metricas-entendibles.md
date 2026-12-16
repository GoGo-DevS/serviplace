# Tarea: que /cuenta/metricas/ se entienda sola

**Estado:** HECHA el 16-12-2026 (rama `feat/metricas-y-correo-1612`). Diego,
16-12-2026, con la captura del panel: "no entiendo estas métricas. tb queda
como tarea", y el mismo día: "has la tarea ahora nomas".

## Lo que quedó (16-12-2026)

- Un solo conteo para todo: `leads/numeros.py`. Visitas y clics en
  **personas por día** de cada ficha (el hash `visitor` cambia a medianoche:
  hashes distintos = personas distintas de cada día). El panel del equipo, el
  cuadro "Tu semana" del profesional y el correo semanal usan esa función.
- Cada número del panel trae debajo qué cuenta; la conclusión ("Qué hacer
  esta semana") va arriba; cada número trae ▲ ▼ contra el período anterior
  (los dos períodos salen en la misma consulta).
- "Registros iniciados" pasó a "Abrieron el registro", contado en personas.
- `{consulta}` ya no se guarda y las filas viejas se descartan al contar.
- El equipo navegando y el dueño mirando su ficha o probando su botón de
  WhatsApp ya no suman (ni al panel ni al contador de su ficha). Es desde
  ahora: las filas viejas no dicen quién era.
- Lo de los clics inflados (punto 4): los clics de la **tarjeta del listado**
  van directo a WhatsApp sin abrir la ficha, y la tasa los dividía por las
  fichas abiertas. Ahora el panel separa "desde la ficha / desde la tarjeta /
  link directo" y la tasa usa solo los de la ficha.
- Pruebas: `leads/tests_metricas_entendibles.py` (M1-M4 y lo de arriba). El
  panel bajó de 19 a 15 consultas fijas.

## El problema

El panel (`core/metricas.py`, `templates/core/metricas.html`) muestra números
correctos con nombres que no dicen qué cuentan, y mezcla ruido con datos.

## Qué cambiar

1. **Cada número con una línea de "qué es" en castellano**, bajo el número.
   - "Visitantes (únicos por día)": personas distintas de cada día, sumadas.
     Quien vuelve 3 días cuenta 3. No son personas distintas del mes.
   - "Fichas abiertas" y "Clics en WhatsApp": cuentan veces, no personas
     (recargar suma). Decirlo, o contar visitantes distintos como en
     `visitantes`.
   - "Registros iniciados" NO es gente que empezó a llenar el formulario: es
     cada vez que se ABRIÓ `/cuenta/registro/` (`accounts/views.py`,
     `SIGNUP_STARTED` en el GET). Renombrar a "Abrieron el registro".
2. **Arriba, la conclusión en una frase** (ya existe `diagnostico()`): que se
   vea primero y diga qué hacer esta semana.
3. **Sacar el ruido de "Búsquedas sin resultados"**:
   - `{consulta}`: no es una persona, es el molde del buscador que declaramos
     a Google (`directory/seo.py`, SearchAction `?q={consulta}`) y algún
     rastreador lo pide tal cual. Descartar búsquedas con `{` o `}`.
   - `test` y las búsquedas del staff (Diego probando): no registrarlas, o
     marcarlas.
4. **Revisar si los clics a WhatsApp están inflados.** 42 % de fichas abiertas
   termina en clic, y fichas como la de Brandon Alexander tienen 25 clics con
   35 vistas. Puede ser real (el link de WhatsApp compartido directo, sin pasar
   por la ficha) o el propio profesional probando su botón. Medir: clics sin
   vista previa del mismo visitante ese día.
5. **Comparar con el período anterior** (flecha arriba/abajo), como en el
   correo semanal (`docs/tareas/correo-semanal.md`): los mismos cálculos para
   los dos.

## Criterios falsables

- M1 Una búsqueda `{consulta}` no aparece en "sin resultados".
- M2 Cinco recargas de la misma ficha por el mismo visitante el mismo día no
  cuentan cinco (si se elige contar personas).
- M3 Cada tarjeta del panel tiene su línea de explicación (prueba de plantilla).
- M4 El panel sigue sin una consulta por fila (G-04): `assertNumQueries` fijo
  con 1 y con 50 fichas.

## Lo que ya dice la captura del 16-12 (30 días)

- El registro es donde se cae la gente: el formulario se abrió 388 veces y
  salieron 40 cuentas (10 %); de esas, 26 publicaron (65 %).
- Climatización en Maipú se buscó al menos 8 veces sin resultados ("climatizacion",
  "climatizada", "tecnicos clima"). FCO Climatización es cliente de GoGoDevS:
  revisar si su ficha cubre Maipú.
- Lo más buscado: Construcción (110), Electricidad (96), Desarrollo web (96),
  Gasfitería (95).
