# Auditoría SEO — serviplace.cl

**Versión:** 13-11-2026, auditoría inicial de solo lectura. Ampliada el 15-11-2026 en el sprint, con lectura del
código y recorridos móviles en local.
**Autor:** Claude Code (Lead SEO Engineer). **Dirección SEO:** gogodevs SEO TRYHARD (GPT). **Aprueba:** Diego.

## 0. Fuentes

- **Sitio en vivo** (solo GET públicos):
  - `robots.txt`;
  - `sitemap.xml`, con 165 URLs el 13-11 y 183 el 15-11.
- **Search Console** `sc-domain:serviplace.cl` por API, solo lectura:
  - rendimiento desde la primera impresión (17-10);
  - inspección de las 165 URLs (13-11).
- **GA4** propiedad 559460692 por API, desde el 18-10.
- **Código:** repo `GoGo-DevS/serviplace`, rama local `seo/sprint-15-11` sobre `main` 82227ec.
- **Lighthouse 12** en celular.
- **Recorrido móvil en local** (15-11):
  - Playwright 412×915 contra `runserver` con SQLite descartable;
  - datos de prueba ficticios;
  - todo host externo bloqueado.

## 1. El código (fase 1)

- **Apps.**
  - `core`: portada, profesionales, guías, robots, sitemaps.
  - `directory`: listados, fichas, redirección a WhatsApp, SEO en `directory/seo.py`.
  - `accounts`: registro, publicar, panel.
  - `leads`: `LeadEvent`, la medición propia.
- **Quién es público.** `Provider.objects.publicos()` = `is_active` y con dueño (`owner`). Los 361 importados de
  Google Maps están ocultos desde el 18-10 (Ley 21.719).
- **Listados.** `directory/views.py::_listado` decide `robots` y JSON-LD:
  - con búsqueda (`?q=`): `noindex`;
  - vacío: 404;
  - paginación con canónica propia;
  - los filtros `?categoria=`/`?comuna=` redirigen 301 a la URL limpia (`/servicios/<rubro>/<comuna>/`).
- **Sitemap.** `core/sitemaps.py` publica:
  - estáticas;
  - listados (`ListadosSitemap`);
  - fichas públicas;
  - guías;
  - profesiones con contenido.
- **WhatsApp.**
  - Los botones apuntan a `/prestadores/<slug>/whatsapp/?desde=ficha|tarjeta` (`whatsapp_redirect`).
  - Esa vista cuenta el clic (sin bots) y redirige 302 a `wa.me`.
  - Así el contacto se mide en el servidor aunque GA4 no cargue.
- **Despliegue.** Render free; un push a `main` despliega. El plan duerme a los 15 min, así que la primera visita
  espera el arranque.

## 2. Técnica

- ✅ Canónica propia en todo lo público; `noindex` en cuenta, búsqueda y (desde este sprint) listados poco densos.
- ✅ JSON-LD:
  - portada: Organization, WebSite y SearchAction;
  - listados: CollectionPage, ItemList y BreadcrumbList;
  - fichas: Person + ProfessionalService/LegalService;
  - profesiones: FAQPage.
- 🟡 `/profesionales/` sin JSON-LD, y su title dice "SERVIPLACE" en mayúsculas.
- ✅ Celular (Lighthouse, un listado): rendimiento 99, SEO 100, accesibilidad 98, LCP 2,0 s, CLS 0.
- 🟡 Algunos títulos de ficha salen del nombre tal como lo escribió el dueño ("(Abogado) Yanko Conejera: …").
- 🔴 **Enlaces internos (nuevo, 15-11).** `/servicios/` y las páginas de grupo (`/servicios/hogar-y-oficios/`)
  no tienen ningún `<a>` hacia los rubros, las comunas ni rubro×comuna. Solo enlazan a los otros grupos.
  - La persona llega a esos listados con el filtro (formulario), que Google no envía.
  - Verificado en vivo el 15-11 con GET a las dos páginas.
  - Rubro×comuna solo se descubre por el sitemap, las migas de las fichas y las baldosas de la portada.
  - Encaja con las 81 URLs "descubiertas, sin indexar" y los hubs rechazados (ver SP-09).
- 🟡 **Rastreo de redirecciones (corregido en la rama).** Cada tarjeta y cada ficha enlazaban a
  `/prestadores/<slug>/whatsapp/`, una redirección a un sitio externo, sin `nofollow` ni bloqueo en robots.

## 3. Indexación (inspección de las 165 URLs, 13-11)

| Tipo | URLs | Indexadas | Descubierta, sin indexar | Rastreada, sin indexar | Google no la conoce |
|---|---:|---:|---:|---:|---:|
| Portada | 1 | 1 | — | — | — |
| **Hubs** (`/servicios/`, `/profesionales/`, `/guias/`) | 3 | **0** | — | **3** | — |
| Servicio rubro×comuna | 47 | 17 | 27 | — | 3 |
| Servicio rubro o comuna | 33 | 7 | 20 | — | 6 |
| Profesiones | 42 | 14 | 20 | 5 | 3 |
| Fichas | 28 | 10 | 13 | — | 5 |
| Guías | 6 | 4 | 1 | 1 | — |
| Estáticas | 5 | 2 | — | 3 | — |
| **Total** | **165** | **55 (33 %)** | **81** | **12** | **17** |

Los tres hubs fueron rastreados y rechazados. Junto con las 81 URLs que Google conoce y no quiso rastrear, apunta a
una señal de calidad del sitio entero. *(Hipótesis: el dominio es del 16-10, tiene pocos enlaces externos y muchas
páginas casi vacías.)*

## 4. ¿Se indexan las combinaciones servicio×comuna sin prestadores reales? (fase 2)

**No.** Una combinación sin perfiles públicos responde 404 y nunca entra al sitemap. Eso ya estaba bien.

El problema eran las combinaciones con **un** perfil:

- 60 de 80 listados (13-11) mostraban una sola ficha, repetida bajo otro título.
- En rubro×comuna eran 41 de 47.
- Con unos 28 perfiles públicos, el sitio publicaba casi tres listados por perfil.

**Corregido en la rama** (SP-01, umbral `MIN_PERFILES_INDEXAR`). Lo que cuesta, medido en Search Console del 17-10
al 13-11 por página:

| Listados | Cuántos | Hoy indexados | Clics | Impresiones |
|---|---:|---:|---:|---:|
| Con 1 perfil (salen del índice con umbral 2) | 60 | 20 | **1** | **106** |
| Con 2 o más (se quedan) | 20 | 4 | 0 | 34 |
| Todo el sitio | — | 55 | 25 | 689 |

- La mayor pérdida es `/servicios/traslados-y-turismo/santiago/`: 78 impresiones, posición 19,9, 0 clics.
- El resto de los listados de 1 perfil suma 28 impresiones.
- Los totales por página (25 clics / 689 impresiones) son mayores que los por consulta (15 / 553): Search Console
  omite las consultas anónimas en la dimensión `query`.

## 5. Medición y conversiones (fase 4)

**Lo que ya existe.** No se propone nada que duplique esto.

| Conversión | Paso | GA4 (navegador) | LeadEvent (servidor, sin bots) |
|---|---|---|---|
| **A** búsqueda → ficha → WhatsApp | búsqueda o filtro | `search` (`search_term`, `categoria`, `comuna`, `resultados`) | `SEARCH` |
| | ficha | `page_view` | `DETAIL_VIEW` |
| | WhatsApp | `contacto_whatsapp` (`categoria`, `comuna`, `origen`) — evento clave | `WHATSAPP_CLICK` + `whatsapp_clicks_count` |
| **B** negocio → registro → ficha publicada | entra al registro | — | `SIGNUP_STARTED` (`origen` = `?desde=`) |
| | se registra | `sign_up` — evento clave | — |
| | publica | `publicar_perfil` — evento clave | `PROFILE_PUBLISHED` |

Resultados en GA4 desde el 18-10:

- 7 `contacto_whatsapp`, 9 `sign_up` y 7 `publicar_perfil`.
- Orgánico: 47 sesiones y 6 eventos clave.

Hallazgos de medición:

1. 🔴 **GA4 carga sin consentimiento.**
   - `gtag('config')` se arma al cargar la página y el script se baja con la primera interacción o a los 3,5 s.
   - No hay aviso ni modo de consentimiento, y la Ley 21.719 rige desde el 01-12-2026.
   - gogodevs.cl ya pasó a opt-in el 01-11.
   - **Propuesta, no implementada:** necesita la aprobación de Diego y baja lo que GA4 mide. LeadEvent sigue
     contando en el servidor, así que las dos conversiones no se pierden.
2. 🟡 **`search_term` manda a GA4 el texto libre que escribe el visitante** (hasta 80 caracteres). Si alguien busca
   un nombre o un teléfono, ese dato personal llega a Google.
   - **Propuesta:** mandar solo `categoria`/`comuna` (slugs), o el término sin dígitos ni correos.
   - El término completo ya queda en LeadEvent, en la base propia.
3. ✅ `contacto_whatsapp`, `sign_up` y `publicar_perfil` no llevan datos personales.
4. 🟡 `/sumate/` no marcaba origen: llega al registro con `next` y `ref`, pero sin `desde`, así que en LeadEvent cae
   como `register`. El botón del pie ahora manda `desde=pie`.

## 6. Recorridos móviles en local (fase 6, 15-11)

Montaje:

- Playwright, viewport 412×915, UA Android.
- Servidor local con SQLite descartable, sin R2 y sin GA4.
- Datos ficticios: dos gasfiterías en Maipú y una kinesióloga en La Florida.
- Todo host externo bloqueado: no se pidió ninguno.

**Visitante.** 14 de 15 pasos OK.

1. Portada → directorio.
2. El filtro de rubro redirige con 301 a `/servicios/gasfiteria/`.
3. Rubro → `/servicios/gasfiteria/maipu/`: 2 perfiles, sin `noindex`.
4. Ficha sin scroll horizontal.
5. Botón de WhatsApp fijo abajo:
   - 388×44 px;
   - `rel="nofollow noopener"`;
   - la redirección local da 302 a `https://wa.me/56900000000?text=…`.
   - **No se abrió wa.me.**
6. `/servicios/kinesiologia/la-florida/` (1 perfil) responde 200, muestra el perfil y lleva `noindex, follow`.

- **Única falla:** el directorio no tiene `<a>` rastreable al rubro (SP-09). La persona sí llega, por el filtro.

**Negocio.** 6 de 6 pasos OK, después del arreglo del pie.

1. `/profesionales/`: los CTA visibles llevan a `/cuenta/registro/?desde=landing`.
2. Pie (anónimo): `/cuenta/registro/?desde=pie`. **Antes llevaba a `/cuenta/publicar/` → "Iniciar sesión".**
3. `/sumate/?ref=PRUEBA1`: `/cuenta/registro/?next=/cuenta/publicar/&ref=PRUEBA1`.
4. Registro con datos de prueba → Publicar.
5. Formulario completo → ficha publicada, con el aviso "Listo: … ya está publicado. Último paso: confirma tu
   WhatsApp con el botón de tu perfil."

- **Corrección del primer intento:** al omitir "Sector o barrio", el formulario mostró un resumen claro
  ("Revisa lo siguiente para continuar").
- 🟡 **P3:** el aviso de éxito desaparece a los 4,5 s, y trae el "último paso" (confirmar WhatsApp).

## 7. Perfil "Asesor 001" (revisado el 15-11, segunda ronda)

- `/prestadores/asesor-001-santiago/` es un **negocio real, no una cuenta de prueba**:
  - una asesoría en patentes, resoluciones sanitarias y permisos;
  - tiene sitio web e Instagram propios;
  - en la ficha figura "WhatsApp confirmado el 15-11-2026" y el sello "Verificado por ServiPlace", que lo da Diego a
    mano.
- El único problema es el nombre visible que eligió el dueño. **No se despublica.**
- Sugerirle su nombre comercial es decisión de Diego, porque es un mensaje a un usuario.

## 8. Línea base (para medir el 17-11, el 01-12 y 4 semanas después del deploy)

- **Search Console, 17-10 a 12-11:**
  - por consulta: 15 clics, 553 impresiones, posición 25,7;
  - por página: 25 clics, 689 impresiones (hasta el 13-11);
  - marca `serviplace`: 9 clics, posición 4,1.
- **Indexadas:** 55 de 165, y 0 de 3 hubs.
- **Sitemap en vivo el 15-11:** 183 URLs, de las cuales 91 son de `/servicios/` y 32 fichas.
- **GA4 desde el 18-10:** 7 contactos por WhatsApp, 9 registros y 7 perfiles publicados.
