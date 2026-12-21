# Traductor Harvest Moon: Back to Nature (PSX)

Herramientas para extraer, traducir con IA local (Ollama + GTrad) e insertar
los textos de Harvest Moon: Back to Nature (PSX) al español.

**Este repositorio no contiene el juego ni sus textos.** Hace falta tener tu
propia copia del juego.

## Archivos

| Archivo | Función |
|---|---|
| `hm_texto.py` | Extrae e inserta los textos del juego |
| `hm_puente.py` | Protege los códigos de control y ajusta la traducción |
| `parchear_bin.py` | Aplica los cambios sobre la imagen del juego |
| `proyecto.json` | Configuración del proyecto para GTrad |
| `caracteres_validos.txt` | Caracteres que la fuente del juego puede mostrar |

## Flujo

1. Extraer los textos con `hm_texto.py`.
2. Preparar para GTrad (protege los códigos `{xxxx}` con marcadores):

   ```
   python hm_puente.py preparar extraidos.json para_gtrad.json --limite 5
   ```

3. Traducir en GTrad. El CSV conserva el español correcto, con tildes y ñ.
4. Ajustar para el juego (normaliza caracteres, restaura códigos, envuelve
   líneas y valida contra la tabla):

   ```
   python hm_puente.py ajustar extraidos.json traducciones.csv final.json --tabla caracteres_validos.txt
   ```

   Genera `final.json` y `final_revisar.json` con los textos que fallaron.
5. Insertar `final.json` con `hm_texto.py` y parchear con `parchear_bin.py`.

## Normalización de caracteres

La fuente del juego solo tiene letras sin tilde, números, espacio y `? ! . , " :`
(más las contracciones `'t 's 'l 'm 'r 'v`). Al generar el JSON final:

- `ñ` pasa a `ni` (año → anio, niño → ninio) para no cambiar el sentido.
- Se quitan las tildes y los signos `¿` `¡`.
- Comillas tipográficas pasan a `"`; `…` pasa a `...`; `;` pasa a `,`.
- Los paréntesis se eliminan.
- Guiones y rayas: al inicio de línea se eliminan, en medio pasan a espacio.

Las traducciones del CSV nunca se modifican. Si más adelante se amplía la
fuente, basta con volver a correr `ajustar`.

## Tabla de caracteres

`caracteres_validos.txt` refleja la tabla de `hm_texto.py`. Cualquier carácter
fuera de esa lista (por ejemplo `%`, `/` o `&`) envía el texto a `_revisar.json`
en vez de insertarlo. Si se agregan caracteres a la fuente del juego, hay que
agregarlos también en ese archivo.
