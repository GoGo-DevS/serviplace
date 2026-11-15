# Mapa de palabras clave — serviplace.cl

**Fecha:** 13-11-2026, revisado el 15-11.

**Regla:** una intención, una URL. No hay volúmenes inventados: los números son impresiones reales de Search Console
desde la primera aparición (17-10) hasta el 12-11 (`sc-domain:serviplace.cl`, API, `dataState: all`). Lo supuesto
dice *(supuesto)*.

**Total del período:** 15 clics, 553 impresiones y posición media 25,7 por consulta; 9 de los 15 clics son de la
marca. Por página: 25 clics y 689 impresiones, porque la dimensión de consulta omite las anónimas.

## 1. Por intención

### Marca
- **Ejemplo real:** `serviplace` (29 impr., 9 clics, pos. 4,1).
- **URL dueña:** `/`.
- **Estado:** indexada.
- **Prioridad:** **A**. Con la propia marca debería estar 1.º; revisar si hay homónimos en la SERP (SP-04).

### Verificar a un profesional (confianza, informativa)
- **Ejemplos reales:**
  - `buscar médico por nombre` (pos. 30-66);
  - `cómo saber si una enfermera está habilitada` (pos. 10,5);
  - `buscador de instaladores sec` (pos. 33).
- **URL dueña:**
  - `/guias/verificar-registro-profesional-de-salud/` (**149 impr., pos. 18,9**);
  - `/guias/verificar-instalador-sec/` (56 impr., pos. 19,4).
- **Estado:** las guías son el motor de impresiones.
- **Prioridad:** **A** (SP-03).

### Trabajar por tu cuenta (oferta, informativa; alimenta la conversión B)
- **Ejemplos reales:**
  - `como hacer inicio de actividades para boletear` (pos. 79);
  - `arquitecto independiente` (pos. 8).
- **URL dueña:**
  - `/guias/inicio-de-actividades-sii/` (79 impr., pos. 53);
  - `/guias/primeros-clientes-independiente/` (17 impr., pos. 7,1);
  - `/profesionales/<profesión>/` (arquitectura: 2 clics, pos. 3,7).
- **Estado:** captan a quien se va a inscribir.
- **Prioridad:** **A** para las profesiones bien posicionadas; **B** para SII, que está muy competida.

### Contratar un servicio en una comuna (transaccional local; conversión A)
- **Ejemplos reales:**
  - `abogados gratis puente alto` (pos. 92);
  - `fotografo profesional santiago` (pos. 96);
  - `servicio transporte de pasajeros` (pos. 14-32).
- **URL dueña:** `/servicios/<rubro>/<comuna>/`.
- **Estado:**
  - 41 de 47 páginas tenían 1 ficha;
  - desde la rama, solo se indexan con 2 o más (SP-01);
  - los hubs no las enlazan (SP-09).
- **Prioridad:** **B**. Primero hace falta densidad real de prestadores.

### Marca del prestador
- **Ejemplos reales:** `popi uniformes clinicos` (36 impr. en la ficha), `ruta motors` (9).
- **URL dueña:** `/prestadores/<slug>/`.
- **Estado:** aparecen por la marca del negocio.
- **Prioridad:** no se persigue; sirve de prueba social.

## 2. Lo que NO se persigue

- **Páginas por comuna sin prestadores reales.** Un listado vacío da 404, y con 1 perfil queda `noindex`.
- **Búsquedas genéricas nacionales sin comuna** ("gásfiter", "abogado"): las tienen dominios con mucha más
  autoridad *(supuesto; verificar la SERP)*.
- **Médicos o enfermeras por nombre.** La intención es el registro oficial de la Superintendencia de Salud. La guía
  enlaza a ese registro; ServiPlace no es el registro.

## 3. Enlaces internos propuestos

- **Hubs** (`/servicios/` y grupos) → listados rubro, comuna y rubro×comuna que pasan el umbral (SP-09).
- **Guía de salud** → `/profesionales/` del grupo salud y las fichas de salud con el registro verificado.
- **Guía SEC** → listados de electricistas, solo donde haya densidad.
- **Guías para independientes** → `/profesionales/` y el registro (CTA de la conversión B).
- **Fichas** → su listado de rubro y de comuna, solo si ese listado se indexa.

## 4. Para observar a mano en Google.cl (incógnito, Chile)

- `serviplace`
- `electricista en maipú`
- `gásfiter en pudahuel`
- `verificar registro superintendencia de salud`
- `instalador sec autorizado`
- `cómo hacer inicio de actividades sii`
