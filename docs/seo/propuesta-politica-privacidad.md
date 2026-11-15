# Propuesta: política de privacidad con consentimiento de analítica

**Estado:** BORRADOR, no aplicado. Lo aprueba Diego, y conviene que lo revise alguien con criterio legal antes de
publicarlo. Acompaña a la rama `privacidad/consentimiento-ga4`.

**Por qué:** la sección 3 actual dice "Si no quieres que te midan, puedes bloquear las cookies de terceros en tu
navegador o instalar el complemento de inhabilitación". Eso describe un modelo sin consentimiento. Con la rama 2,
GA4 solo carga si la persona acepta, y la política tiene que decir eso mismo.

## Sección 3 — reemplazo propuesto

> **3. Google Analytics**
>
> Usamos Google Analytics 4 para medir cuántas personas visitan el sitio, desde dónde llegan y qué páginas sirven.
> **Solo se activa si lo aceptas** en el aviso de cookies. Si lo rechazas o no decides, no se carga y el sitio
> funciona igual. Si tu navegador envía la señal Global Privacy Control, la tomamos como un rechazo.
>
> Cuando lo aceptas, Google usa cookies (`_ga` y `_ga_*`) y procesa los datos en sus servidores. No le enviamos las
> páginas privadas (el panel de tu cuenta, la edición de tu perfil ni el inicio de sesión), ni lo que escribes en el
> buscador: solo el tipo de servicio que buscaste.
>
> Puedes cambiar tu decisión cuando quieras en «Preferencias de cookies», al pie de cada página. Si después de aceptar
> la rechazas, dejamos de medirte y borramos esas cookies.

## Sección nueva (propuesta) — medición propia

> **Medición propia, sin cookies**
>
> Para saber si el directorio funciona, registramos en nuestra propia base algunos hechos:
> - una búsqueda (sin números largos, como teléfonos o RUT);
> - la visita a una ficha;
> - un clic en «Contactar por WhatsApp»;
> - un registro o un perfil publicado.
>
> No usamos cookies para esto y no guardamos tu IP. Cada visita se identifica con un código que cambia todos los
> días, así que no podemos seguir a una persona de un día a otro. Guardamos estos registros por **[PLAZO A DEFINIR]**.

## Sección 8 — ajuste propuesto

> Además de las de Google Analytics (**solo si las aceptas**), el sitio usa dos cookies propias necesarias para que
> funcione: una para mantener tu sesión iniciada (`sessionid`) y otra que protege los formularios contra envíos
> falsificados (`csrftoken`). También guardamos en tu navegador tu decisión sobre las cookies, para no volver a
> preguntarte durante un año.

## Lo que decide Diego

- **El plazo de retención de LeadEvent.** Hoy no hay ninguno definido; propongo 12 meses.
- **Si "solo el tipo de servicio que buscaste" queda tal cual.** Depende de que SP-12 se publique antes o junto con
  esto.
