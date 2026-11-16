# Registro de implementación SEO — serviplace.cl

Cada cambio queda con:

- evidencia;
- archivos;
- explicación;
- prueba;
- verificación al revés (sin el cambio, la prueba falla);
- cómo se confirma en vivo.

**Estado:** rama local `seo/sprint-15-11`. **Sin push, sin merge, sin deploy.** Un push a `main` despliega en Render:
eso lo decide Diego.

## Sprint 15-11-2026

**Suite completa tras el merge (2785963):** 366 pruebas OK. Son las 349 de origin/main más 17 del sprint. `check` sin
problemas y `makemigrations --check` sin cambios. Antes del merge eran 340, contra 326 antes del sprint.

**Después del arreglo del pie (667a357):** `core` + `accounts` dan 144 OK. `manage.py test` corre con
`DATABASE_URL` vacío (SQLite), nunca contra Neon.

### Mejora 1 — Conversión B: quien no tiene cuenta va al registro, no al login (P0)

**Commits:** f46b8ff (`/sumate/`) y 667a357 (botón del pie).

**Evidencia.**
- `/sumate/` es el enlace que se comparte para invitar negocios. Redirigía a `/cuenta/publicar/`, que exige
  sesión, así que el negocio nuevo caía en "Iniciar sesión".
- El recorrido móvil del 15-11 encontró lo mismo en el botón "Publicar mi servicio gratis" del pie, que está en
  todas las páginas.

**Archivos.**
- `core/views.py::join`:
  - sin cuenta → `/cuenta/registro/?next=/cuenta/publicar/&ref=<ref>`;
  - con cuenta → `/cuenta/publicar/`.
- `templates/base.html` (pie):
  - sin cuenta → `/cuenta/registro/?desde=pie`;
  - con cuenta → igual que antes.

**Prueba.** `core/tests_sumate.py`, 6 pruebas:
- recorrido completo `/sumate/?ref` → registro → Publicar, con el referido guardado;
- pie con y sin cuenta.

**Al revés.**
- Con la vista anterior fallan 3 pruebas de `/sumate/`.
- Con el pie anterior falla `test_sin_cuenta_el_pie_lleva_al_registro` (comprobado el 15-11).

**En vivo.**
- `curl -sI https://serviplace.cl/sumate/` debe dar `Location: /cuenta/registro/?next=…`.
- Abrir cualquier página en incógnito y tocar el botón del pie: debe abrir el registro, no el login.

**Riesgo.** Bajo. Solo cambia el destino de dos enlaces; el registro ya continuaba a Publicar.

### Mejora 2 — Umbral de densidad para indexar listados (P0, SP-01)

**Commit:** 1908f74.

**Evidencia (13-11).**
- 60 de 80 listados tenían 1 perfil, la misma ficha repetida bajo otro título.
- 81 URLs estaban "descubiertas, sin indexar".
- Los 3 hubs fueron rastreados y rechazados.

**Archivos.**
- `config/settings.py`: `MIN_PERFILES_INDEXAR` (variable de entorno, por defecto 2, mínimo 1).
- `directory/views.py::_listado`: página limpia con `0 < total < umbral` →
  - `<meta name="robots" content="noindex, follow">`;
  - sin JSON-LD de listado, pero con las migas.
- `core/sitemaps.py::ListadosSitemap`:
  - cuenta cada perfil público una vez por rubro (principal y otros), grupo, comuna y rubro×comuna, igual que la
    vista;
  - publica solo lo que llega al umbral.

**Explicación.**
- Debajo del umbral, el listado sigue abierto para la gente (200, se ve el perfil). Simplemente no se ofrece a Google.
- Los listados vacíos siguen dando 404.
- Las fichas no cambian.

**Prueba.**
- `directory/tests_densidad.py`, 7 pruebas:
  - vista y sitemap con el mismo umbral;
  - todo lo del sitemap responde 200 sin `noindex`;
  - el otro rubro cuenta;
  - el importado sin dueño no cuenta;
  - con umbral 1 vuelve lo anterior;
  - el vacío da 404.
- Tres pruebas antiguas que suponían "1 perfil = indexado" quedan fijadas con
  `@override_settings(MIN_PERFILES_INDEXAR=1)`, con un comentario.

**Al revés.** Sin el cambio fallan 3 pruebas: el listado de 1 perfil sale sin `noindex` y aparece en el sitemap.

**Costo medido** (Search Console por página, 17-10 a 13-11):
- Los listados de 1 perfil trajeron **1 clic y 106 impresiones**; con umbral 2 salen del índice 20 de ellos.
- La mayor pérdida es `/servicios/traslados-y-turismo/santiago/` (78 impr., pos. 19,9, 0 clics).

**Palanca.** `MIN_PERFILES_INDEXAR=1` en Render vuelve al comportamiento anterior sin tocar código.

**En vivo.**
1. `curl -s https://serviplace.cl/servicios/traslados-y-turismo/santiago/ | grep robots` debe mostrar
   `noindex, follow`.
2. Contar los `<loc>` de `/servicios/` en `sitemap.xml`: hoy son 91; tienen que bajar a los listados con 2 o más
   perfiles.
3. Reenviar el sitemap en Search Console.
4. A los 14 y 28 días:
   - la proporción indexada de lo que queda en el sitemap;
   - el estado de los 3 hubs;
   - las impresiones totales contra la línea base (689 / 4 semanas por página).

### Mejora 3 — Las redirecciones a WhatsApp no se rastrean (P1)

**Commit:** b9b8784.

**Evidencia.**
- Cada tarjeta de listado y cada ficha enlazaban a `/prestadores/<slug>/whatsapp/?desde=…`, que es una 302 a
  `wa.me`, un sitio externo. Había dos variantes por perfil, sin `nofollow` y sin bloqueo en robots.
- En un sitio con 81 URLs que Google conoce y no rastrea, cada visita de Googlebot a una redirección externa es
  rastreo perdido.
- **Límite de la evidencia:** no medí visitas reales de Googlebot a esas URLs, porque no hay logs de acceso guardados.

**Archivos.**
- `core/views.py::robots_txt`: `Disallow: /prestadores/*/whatsapp/`.
- `templates/directory/provider_detail.html` (2 enlaces) y `_provider_card.html` (1 enlace):
  `rel="nofollow noopener"`.

**Explicación.** El contacto se sigue contando en el servidor (`whatsapp_redirect`, que ya excluía bots) y en GA4
(`contacto_whatsapp`). La ficha sigue indexable; solo se deja de rastrear la redirección.

**Prueba.** `core/tests_rastreo_whatsapp.py`, 3 pruebas, con un intérprete de robots al estilo de Google: bloquea la
redirección, no bloquea la ficha, y los botones llevan `nofollow`.

**Al revés.** Sin el cambio fallan 2.

**En vivo.**
- `curl https://serviplace.cl/robots.txt` debe tener la línea `Disallow`.
- Search Console:
  - el informe de robots.txt toma la versión nueva;
  - la inspección de `/prestadores/<slug>/whatsapp/` dice "Bloqueada por robots.txt";
  - la de la ficha sigue "indexable".

### Integración con origin/main (2785963)

**Qué pasó.** Mientras corría el sprint se subió 6efa354, "cobertura por comunas" (mejoras de Pedro, 15-11 14:29).
Se integró con un merge, no un rebase, para que los commits citados arriba sigan valiendo.

**Conflicto.** En `directory/views.py::_listado` quedan las dos reglas:

```python
fuera_del_indice = bool(query) or vacia or solo_cobertura or poco_contenido
```

**Cobertura y umbral.**
- La cobertura cuenta para el umbral, porque esos perfiles se ven en el listado.
- El sitemap sigue contando por comuna base. Una página con 1 perfil local y 1 de cobertura se indexa pero no está en
  el sitemap.
- Lo contrario no pasa: nada del sitemap lleva `noindex`, porque n de la base ≥ 2 implica una base presente y un
  total ≥ 2 (SP-17).

**Pruebas.**
- `directory/tests_cobertura.py`: la prueba de "solo cobertura" queda fijada con `MIN_PERFILES_INDEXAR=1`, porque
  prueba esa regla y no la de densidad.
- `test_con_umbral_2_la_cobertura_suma_pero_sola_no_indexa` es nueva y cubre las dos reglas juntas.

## Recorridos móviles (fase 6)

Se corrieron antes del merge, sobre 667a357.

**Resultado:** 20 de 21 pasos OK. La única falla es SP-09 (enlaces de los hubs), que no se arregló en este sprint.

**Script:** `GoGoCRM/docs/seo-semanal/serviplace/recorrido-2026-11-15/recorrido.py`, con resultado en
`recorrido.json` y las capturas al lado.

## Segunda ronda — 15-11-2026, después de la revisión de GPT

Resumen ejecutivo y puerta de publicación: `handoffs/2026-11-15-SEO-20261115-002.md`.

### Integración de 5159f82 (5b8a0c4)

Otra sesión subió 5159f82 (formación solo para personas). Se integró con merge, sin conflictos.

### SP-09 — Enlaces del hub (e809d59)

**Evidencia.** Verificado en vivo el 15-11: `/servicios/` y los grupos solo enlazaban a otros grupos.

**Archivos.**
- `directory/indexables.py`: nuevo; una sola cuenta de listados indexables.
- `core/sitemaps.py`: lo usa.
- `directory/views.py`: `enlaces_hub`.
- `provider_list.html`: bloque "Por especialidad" y "Por comuna".

**Excepción.** `LISTADOS_INDEXAR_SIEMPRE` (settings, variable de entorno vacía por defecto).

**Prueba.** `directory/tests_hub.py`, 11 pruebas:
- cada enlace responde 200, sin `noindex` y con canónica propia;
- el hub está contenido en el sitemap;
- un grupo muestra solo sus rubros;
- toda ficha pública queda enlazada desde `/servicios/`;
- las consultas no crecen con los perfiles (G-04);
- la excepción, con y sin.

**Al revés.** Sin el bloque fallan 4.

**En vivo.**
- `curl -s https://serviplace.cl/servicios/ | grep -A30 'Explorar el directorio'`: cada `href` tiene que estar en
  `sitemap.xml`.
- En Search Console, a los 14 días: las URLs "descubiertas, sin indexar" de `/servicios/` tienen que bajar.

### SP-12 — `search` sin texto libre (148b63c)

**Antes:** `search_term` era la búsqueda cruda.

**Ahora:** va el rubro o "sin rubro". LeadEvent ya guardaba el texto saneado (`sanear_busqueda`).

**Prueba.** `core/tests_analitica.py`: con un nombre y un teléfono, nada de eso llega a GA4.

**Al revés.** Fallan 3.

### Consentimiento de GA4 (8b83bfd, rama `privacidad/consentimiento-ga4`)

**Comportamiento.**
- gtag.js solo se baja si el visitante acepta. GPC cuenta como rechazo.
- "Preferencias de cookies" reabre el aviso.
- Rechazar después de aceptar corta GA4 y borra `_ga`.

**Prueba.** `core/tests_consentimiento.py` (7). Al revés: fallan 5.

**Navegador (Playwright, `consentimiento.py`): 14 de 14.**
- **Al revés:** la rama SEO, que se comporta como el sitio actual, pide gtag.js sin aviso y aun con GPC.

**Pendiente:**
- aprobar el texto del aviso y la política (`propuesta-politica-privacidad.md`);
- el plazo de retención de LeadEvent (SP-19).

### Verificación final

**Suite:**
- rama 1, checkout limpio de 148b63c: **380 OK**, `check` limpio, sin migraciones pendientes;
- rama 2: **387 OK**.

**Servidor local con la rama 1:**
- rastreo del sitemap: 66 `<loc>`, 0 fallas;
- recorrido en el teléfono: 21 de 21.

**Evidencia:** `GoGoCRM/docs/seo-semanal/serviplace/segunda-ronda-2026-11-15/`.

### Integración de ebe7478 (16-11, merge 9478157)

**Qué pasó.** Otra sesión subió ebe7478: el registro sale bien de un 403 de CSRF y pide solo correo y una clave.
Toca tres archivos que el sprint también toca: `config/settings.py`, `core/views.py` y `templates/base.html`.
El merge no tuvo conflictos.

**Por qué importa.** `/sumate/` y el botón del pie mandan a quien no tiene cuenta a ese mismo registro (SP-10).

**Verificación:**
- **Suite:** rama 1, **397 OK**; rama 2 (merge 31b6508), **404 OK**. `check` limpio y sin migraciones pendientes.
- **Recorrido en el teléfono, rama 1:** 21 de 21 con el formulario nuevo: `/sumate/?ref` → registro → Publicar →
  ficha. El script ahora llena usuario y segunda clave solo si existen
  (`GoGoCRM/docs/seo-semanal/serviplace/tercera-ronda-2026-11-16/`).
- **Consentimiento en el navegador, rama 2:** 14 de 14.

### SP-20 y SP-17 (16-11, rama `seo/sp20-conjuntos`)

- **Qué cambia:** `directory/indexables.py` pasa a calcular un mapa de todos los listados (rubro, grupo, comuna,
  rubro × comuna y grupo × comuna) contando como la vista (base, cobertura y toda la región), con el motivo de cada
  noindex: `solo_cobertura`, `umbral` o `conjunto_repetido`. La vista (`directory/views._listado`), el sitemap y el
  hub usan esa decisión. El hub enlaza, en lugar de un rubro que salió por SP-20, el listado que se indexa en su lugar.
- **Pruebas al revés:** `directory/tests_conjuntos.py` (13). Con `indexables.py` y la vista de 6c5dc1f fallan 7 de las
  12 de la primera versión (las que miden la regla y la coherencia página/sitemap). Las 5 que pasan cuidan que no se
  excluya de más: servicios distintos con las mismas personas, padre con más perfiles, comuna distinta, canónica y
  perfiles visibles en el repetido, robots.txt sin bloquear `/servicios/`. La de coherencia destapó un caso real: un
  rubro × comuna con un perfil de toda la región salía indexable sin estar en el sitemap.
- **Pruebas viejas ajustadas:** `tests_densidad` (en/maipu/ ahora es repetido de gasfiteria/maipu/) y `tests_hub`
  (dos perfiles más en el fixture para que gasfiteria/ y en/maipu/ sean distintos; Kine Dos pasa a Maipú).
- **Suite:** 410 OK. `check` limpio, sin migraciones.
