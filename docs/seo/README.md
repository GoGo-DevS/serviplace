# docs/seo/ — serviplace.cl

SEO del directorio. La historia del proyecto sigue en `docs/bitacora.md` y la operación en
`docs/production_notes.md`; acá va solo lo de búsqueda, medición y conversión.

| Archivo | Qué es |
|---|---|
| `SEO_AUDIT.md` | Auditoría (13-11, ampliada en el sprint del 15-11): código, técnica, indexación, medición y línea base |
| `KEYWORD_MAP.md` | Palabras clave por intención, una URL por intención, solo con datos reales de Search Console |
| `implementation-log.md` | Cada cambio aplicado: evidencia, archivos, prueba, verificación al revés y cómo se confirma en vivo |
| `backlog.md` | Pendientes P0-P3 (`SP-xx`) con su estado |
| `handoffs/` | Entregas para gogodevs SEO TRYHARD (GPT): `AAAA-MM-DD-SEO-AAAAMMDD-NNN.md` |

Reglas de este directorio:

- Ningún número sin fuente. Si algo es supuesto, dice *(supuesto)*.
- Nada se da por hecho en vivo porque se haya pusheado: un push a `main` despliega en Render, y aun así se confirma
  abriendo el sitio.
- No se indexan páginas por comuna sin prestadores reales ni se publican perfiles sin dueño (Ley 21.719).

Datos crudos de la auditoría (en GoGoCRM, no en este repo): `GoGoCRM/docs/seo-semanal/serviplace/`:

- `sitemap-urls-2026-11-13.txt`
- `indexacion-2026-11-13.json` (165 URLs inspeccionadas)
- `fichas-por-listado-2026-11-13.tsv`
- `recorrido-2026-11-15/` (capturas del recorrido móvil)
