# Backlog SEO — serviplace.cl

Actualizado el 15-11-2026. Los IDs son `SP-xx`.

- **Estados:**
  - **hecho en rama**: commiteado en `seo/sprint-15-11`, sin push;
  - **propuesto**;
  - **decisión de Diego**.
- **Prioridades:** P0 bloquea calidad o conversión; P1 tiene alto impacto; P2 es mejora; P3 es detalle.

## P0 — Calidad y conversión

### SP-01 — Umbral de densidad para indexar listados (`MIN_PERFILES_INDEXAR=2`)
- **Estado:** **hecho en rama** (1908f74).
- **Evidencia:** 60 de 80 listados tienen 1 perfil; 81 URLs están descubiertas sin indexar; los hubs fueron
  rechazados.
- **Falta:** decidir el umbral en producción. El costo medido es 1 clic y 106 impresiones en 4 semanas
  (implementation-log).

### SP-10 — Conversión B: ningún CTA de publicar lleva al login a quien no tiene cuenta
- **Estado:** **hecho en rama** (f46b8ff, 667a357).
- **Evidencia:** `/sumate/` y el botón del pie caían en "Iniciar sesión".

### SP-11 — Consentimiento para GA4 antes del 01-12 (Ley 21.719)
- **Estado:** **hecho en rama `privacidad/consentimiento-ga4`** (8b83bfd) · falta aprobar los textos (aviso y política)
- **Evidencia:** `gtag('config')` corre sin aviso (`templates/base.html`).
- **Detalle:**
  - se propone hacerlo igual que en gogodevs.cl (opt-in, 01-11);
  - GA4 va a medir menos; LeadEvent sigue midiendo en el servidor.
- **Detalle:** borrador de la política en `propuesta-politica-privacidad.md`. En navegador: 14 de 14.

### SP-20 — Listados con el mismo conjunto de perfiles que uno emparentado
- **Estado:** hecho en la rama `seo/sp20-conjuntos` (sobre la publicación 1), **sin publicar**. Aprobado por GPT SEO
  TRYHARD el 16-11 solo para preparación local.
- **Evidencia:** jev-seo del 16-11 en producción. 92 de 113 listados indexables se repartían en 31 grupos con el mismo
  conjunto, y con SP-01 igual sobrevivían 7 (un grupo y su rubro, o un rubro y su comuna, con las mismas personas).
- **Regla:** entre listados emparentados con el mismo conjunto se indexa uno: el que esté en
  `LISTADOS_INDEXAR_SIEMPRE` o, si no hay, el de mejor preferencia (servicio en comuna > servicio > comuna > grupo en
  comuna > grupo). Los demás: 200, `noindex, follow`, fuera del sitemap. Servicios distintos con las mismas personas
  (diseño gráfico y edición de video) no están emparentados y siguen indexables. No se aplica por "tener 1 perfil": eso
  es SP-01.
- **Simulado sobre el rastreo de producción:** 6 URL salen por SP-20; de ellas, 2 tienen impresiones en GSC desde agosto
  (`/servicios/transporte-y-traslados/` 7, solo la consulta "serviplace"; `/servicios/contabilidad/` 1).

## P1 — Alto impacto

### SP-16 — Redirecciones a WhatsApp fuera del rastreo
- **Estado:** **hecho en rama** (b9b8784).
- **Detalle:** `Disallow` en robots y `nofollow` en los botones.

### SP-09 — Enlaces `<a>` rastreables desde `/servicios/` y los grupos
- **Estado:** **hecho en rama** (e809d59)
- **Evidencia:** verificado en vivo el 15-11: los hubs solo enlazan a los grupos; rubro×comuna solo se descubre por
  sitemap, migas y portada.
- **Detalle:**
  - enlazar solo a los listados que pasan SP-01, reusando el conteo de `ListadosSitemap`;
  - prueba: cada enlace del hub responde 200 sin `noindex`.
- **Detalle:** `directory/indexables.py` alimenta el sitemap y el hub.

### SP-02 — Hubs con contenido propio y JSON-LD en `/profesionales/`
- **Estado:** propuesto, después de SP-01 y SP-09.
- **Evidencia:** los 3 hubs están "rastreados, sin indexar".
- **Detalle:** cualquier texto nuevo se entrega como propuesta para aprobación; no se inventan datos.

### SP-03 — Guías a primera página
- **Estado:** guía de salud implementada el 01-12-2026 (rama `seo/sp20-sobre-main-0112`, sin publicar); la SEC sigue propuesta.
- **Evidencia:** la guía de salud tiene 149 impr. (pos. 18,9) y la SEC 56 (pos. 19,4). Al 01-12: salud 374 impr., pos. 15,5, 2 clics en 28 días (02 al 29-11).
- **Detalle:** datos verificables, FAQ visible y enlaces a destinos indexables.
- **Hecho en salud (01-12):** title «Registro de médicos y profesionales de salud», H1 «Cómo saber si un médico o profesional de la salud está registrado» (suma «médico» y conserva «registro», «profesional(es) de (la) salud» y «registrado»), bloque «Buscar a un médico por nombre o por RUT» escrito mirando rnpi.superdesalud.gob.cl, tres preguntas visibles = FAQPage, la barra lateral solo enlaza listados indexables (`indexables.destinos_indexables_por_rubro`, con los listados por comuna propios del rubro antes que `igual_a` de SP-20) y `/preguntas-frecuentes/` enlaza la guía. Pruebas: `core/tests_guia_salud.py`.
- **Medición (15-12):** por consulta contra la línea base de GoGoCRM `docs/seo-semanal/2026-12-01/datos/serviplace-linea-base-guia-salud.json` (grupos médico, enfermera, psicólogo, RNPI/Superintendencia y profesional de salud general).

### SP-12 — `search` no manda a GA4 el texto libre
- **Estado:** **hecho en rama** (148b63c)
- **Evidencia:** `directory/views.py` manda `search_term` (hasta 80 caracteres).
- **Detalle:** mandar solo slugs. El término completo ya queda en LeadEvent.
- **Detalle:** va el rubro o "sin rubro".

### SP-04 — Marca en 1.º lugar
- **Estado:** propuesto.
- **Evidencia:** `serviplace` está en la posición 4,1.
- **Detalle:** revisar la SERP y `sameAs` (Instagram real).

## P2 — Mejoras

### SP-05 — Títulos de ficha normalizados
- **Estado:** propuesto.
- **Evidencia:** "(Abogado) Yanko Conejera: …".

### SP-06 — "SERVIPLACE" → "ServiPlace" en el title de `/profesionales/`
- **Estado:** propuesto.
- **Evidencia:** muestra de páginas.

### SP-07 — Plan de Render (el free duerme a los 15 min)
- **Estado:** **decisión de Diego** (costo; regla 13).
- **Evidencia:** primera visita en frío.

### SP-08 — Las dos conversiones por canal en el informe semanal
- **Estado:** propuesto.
- **Evidencia:** ya son eventos clave en GA4.

### SP-13 — Ficha "Asesor 001" en el sitemap
- **Estado:** **resuelto:** es un negocio real; no se despublica (SEO_AUDIT §7)
- **Evidencia:** `/prestadores/asesor-001-santiago/` está en vivo; no se tocó.

### SP-17 — Que el sitemap cuente la cobertura como lo hace el listado
- **Estado:** hecho en la rama `seo/sp20-conjuntos` junto con SP-20, **sin publicar**. Ampliado el 16-11: los
  listados de grupo × comuna que pasan la regla también entran al sitemap (jev-seo encontró 21 indexables fuera de él).
- **Detalle:** hoy cuenta por comuna base, así que una página con 1 local y 1 de cobertura se indexa pero no está en
  el sitemap. Nunca al revés. Ahora la vista, el sitemap y el hub usan la misma decisión (`directory/indexables.mapa`),
  y una prueba recorre cada listado: noindex en la página si y solo si está fuera del sitemap.

### SP-18 — Excepción: `/servicios/traslados-y-turismo/santiago/`
- **Estado:** **decidido el 23-11-2026** (GPT SEO, aprobado por Diego): se mantiene indexable. Hecho en
  `seo/sp20-rebase-2311`, **sin publicar**.
- **Evidencia:** es la única página que aparece por "transporte/traslado de pasajeros" (17 consultas, posiciones 12-40,
  0 clics). Al 21-11: 76 impresiones en 28 días, posición media 24.
- **Detalle:** excepción fija en `config/settings.py` (`LISTADOS_INDEXAR_SIEMPRE_FIJOS`), no por variable de entorno,
  para que una variable mal puesta en Render no la borre. No cambia el umbral de SP-01 ni la regla de SP-20 para
  ninguna otra página (`core/tests_llms_indexables.py`).
- **Condición:** el único perfil (VOA Chile) tiene su base en Santiago. Si la cambiara a otra comuna, la página
  quedaría como "solo cobertura" y saldría del índice igual: la excepción no salva ese caso.
- **Pendiente:** el texto de la página es la plantilla del rubro×comuna ("1 perfil de traslados y turismo que atiende
  en Santiago. Revisa qué hace cada uno, cómo atiende y su formación"). Un texto propio del rubro necesita aprobación.
- **Medir:** a los 28 días de publicada, impresiones y posición de "transporte de pasajeros".

### SP-21 — `/llms.txt` alineado con la indexación
- **Estado:** **decidido el 23-11-2026** (GPT SEO, aprobado por Diego). Hecho en `seo/sp20-rebase-2311`, **sin
  publicar**.
- **Evidencia:** el `/llms.txt` de `main` (20-11) enlazaba cada rubro a `/servicios/<rubro>/`, también los que tienen
  noindex por el umbral o por SP-20.
- **Regla:** lo que se le cuenta a un asistente con IA y lo que se posiciona en Google son decisiones distintas.
  - Un **enlace** en `/llms.txt` es una recomendación: nunca apunta a un listado con noindex.
  - Un rubro repetido por SP-20 enlaza el listado que se indexa en su lugar (igual que el hub).
  - Un rubro bajo el umbral enlaza sus listados por comuna que sí son indexables (como SP-18).
  - Un rubro sin ninguna página indexable **se nombra sin enlace** ("Otros servicios con perfiles publicados"). No se
    borra: que el servicio exista le sirve al asistente.
- **Excepción documentada:** "Publicar gratis" sigue enlazando `/cuenta/registro/`, que lleva noindex por ser un
  formulario. Es una acción para el profesional, no una página para posicionar. Decisión pendiente de GPT si prefiere
  enlazar `/profesionales/` en su lugar.
- **Código:** `directory/indexables.rubros_para_asistentes()`, la misma decisión del sitemap, el hub y el noindex.

### SP-22 — Excepción: `/servicios/psicologia/pudahuel/`
- **Estado:** **decidido el 01-01-2027** (Diego): se indexa aunque tenga un solo perfil.
- **Evidencia:** "psicologo pudahuel" la muestra en posición 9 (Search Console, 30-11 al 29-12-2026) pese al noindex
  por umbral. Pudahuel es la comuna foco de la estrategia de demanda (memoria `serviplace-estrategia-demanda`).
- **Detalle:** excepción fija en `config/settings.py`, igual que SP-18; prueba en `core/tests_llms_indexables.py`.
- **Condición:** si el único perfil cambia su base a otra comuna, la página queda como solo cobertura y sale igual.
- **Medir:** a los 28 días, impresiones, posición y clics de "psicologo pudahuel".

### SP-19 — Plazo de retención de LeadEvent
- **Estado:** **decisión de Diego** (legal).
- **Detalle:** propuesta de 12 meses; va en la política.

## P3 — Detalle

### SP-14 — `/sumate/` marca `desde=sumate`
- **Estado:** propuesto.
- **Detalle:** así el origen queda en LeadEvent.

### SP-15 — El aviso de "publicado" dura 4,5 s y trae el último paso
- **Estado:** propuesto.
- **Detalle:** dejarlo fijo o repetir el último paso en la ficha.

## No se hace

- Páginas por comuna sin prestadores reales.
- Publicar perfiles importados sin consentimiento.
- FAQPage con preguntas que no estén visibles.
- Afirmar "verificados" sin verificación.
- Inventar textos, precios o datos de prestadores sin aprobación.

## Orden sugerido

- **Publicación 1** (`seo/sprint-15-11`): SP-01, SP-10, SP-16, SP-09, SP-12 y la decisión de SP-18.
- **Publicación 2** (`privacidad/consentimiento-ga4`): SP-11, con los textos aprobados, antes del 01-12.
- **Publicación 1b** (`seo/sp20-conjuntos`, encima de la 1): SP-20 y SP-17. Se decide con GPT y Diego.
- **Después:** SP-02, SP-03 y SP-04.
