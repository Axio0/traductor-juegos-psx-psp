# GTrad Patcher — Traducciones de videojuegos al español

GTrad es un proyecto de localización de videojuegos clásicos al español. Este repositorio público reúne el **parcheador**, su catálogo de traducciones y las versiones disponibles para descargar. El objetivo es que cualquier persona pueda aplicar una traducción a una copia propia de un juego sin conocimientos técnicos.

**[Ir a las descargas (Releases)](../../releases)** · [Reportar un problema](../../issues)

## GTrad Patcher

El parcheador permite identificar una imagen original compatible, elegir una traducción del catálogo y generar una copia traducida. Comprueba el tamaño y SHA-256 de los archivos, descarga los parches del catálogo oficial cuando corresponde y reutiliza los parches ya descargados.

Actualmente, el parcheador admite imágenes **PS1 (PSX) BIN de una sola pista MODE2/2352**. No convierte otros formatos ni traduce automáticamente juegos sin un parche compatible.

### Cómo aplicar una traducción (Windows)

1. Descargá el parcheador portátil correspondiente desde [Releases](../../releases).
2. Abrí el programa y seleccioná el BIN original, o arrastrá el BIN sobre el ejecutable.
3. Si utilizás GTrad Patcher, podés pulsar **Actualizar catálogo**, seleccionar una traducción compatible y pulsar **Aplicar traducción**.
4. Esperá a que termine la comprobación. El programa generará un nuevo BIN y su CUE junto al original.
5. Abrí el nuevo CUE en tu emulador.

No hace falta instalar Python ni Ollama para usar el ejecutable portátil. El programa no modifica el BIN original ni sobrescribe una salida existente.

## Traducciones

### Harvest Moon: Back to Nature — español Beta 7

Primera traducción de prueba desarrollada con GTrad y revisión manual.

| Plataforma | Región | Versión |
| --- | --- | --- |
| PlayStation (PSX) | USA (SLUS_011.15) | Beta 7 |

La Beta 7 incorpora:

- 5845 registros incorporados al archivo de diálogos.
- 316 entradas del ejecutable modificadas y 11 etiquetas de calendario adaptadas.
- 20 textos adicionales de overlays (minijuegos y otros eventos).
- Tildes, ñ, Ñ, diéresis y signos de apertura.
- Validación de sectores EDC/ECC y del SHA-256 de la imagen final.
- Arranque y pruebas iniciales realizados en DuckStation.

Es una beta para testers. Todavía pueden existir errores de traducción, problemas de espacio, textos sin localizar o eventos que requieren pruebas.

**Imagen compatible:** BIN original USA, una pista MODE2/2352.

| Imagen | SHA-256 |
| --- | --- |
| Original | `41f81532a5fd70d6f79e7b5750513c35eee732d5e31ba144a1db7e90d84d97de` |
| Beta 7 | `aeb834c62aa18e57d65ec00e7eff77a1fac3a26a4a26deb0e518a146980d37d0` |

El parcheador de Beta 7 genera los archivos `Harvest Moon ES Beta 7.bin` y `Harvest Moon ES Beta 7.cue`. Consultá [Releases](../../releases) para ver el ejecutable y los parches Xdelta independientes disponibles.

## Código fuente del parcheador

| Archivo | Función |
| --- | --- |
| `GTrad_Patcher.py` | Parcheador general con catálogo actualizable. |
| `HarvestMoon_ES.py` | Parcheador portátil específico de Harvest Moon Beta 7, conservado por compatibilidad. |
| `catalogo_parches.json` | Catálogo de parches compatibles, versiones, tamaños y hashes. |

Para ejecutar el código fuente se necesita Python 3 con Tkinter y `xdelta3.exe` junto al script. El parcheador específico de Beta 7 requiere también su archivo Xdelta. Para jugar, la opción recomendada es el ejecutable portátil de la release correspondiente.

## Desarrollo de GTrad

El motor de traducción (**GTrad Engine**) y la interfaz gráfica (**GTrad Studio**) continúan en desarrollo en un repositorio separado y privado. Utilizan herramientas de extracción, traducción mediante IA local, revisión e inserción de textos.

Ya se realizaron pruebas de reinserción de diálogos en PSX y PSP, pero eso no significa que todos los juegos puedan traducirse automáticamente. El motor experimental y las traducciones todavía en investigación no forman parte de este repositorio de distribución.

## Cómo colaborar

Los reportes de testers ayudan a encontrar problemas que las comprobaciones automáticas no detectan. Si encontrás un error, indicá:

- Versión del parche y emulador o consola utilizados.
- Día, estación, lugar, personaje o evento en el que ocurrió.
- Qué esperabas ver y qué sucedió; una captura puede ayudar.

Son especialmente útiles los reportes de textos en inglés, errores de traducción, texto cortado, caracteres incorrectos y bloqueos.

## Créditos y uso

- Proyecto GTrad y localización española: **Axio0**.
- Traducción asistida por IA local y revisiones realizadas durante el desarrollo.
- Referencia técnica para la fuente y los overlays: [GabriPires/traducao-hm-btn-ptbr](https://github.com/GabriPires/traducao-hm-btn-ptbr).
- [Xdelta](https://github.com/jmacd/xdelta), utilizado por el parcheador.
- [PyInstaller](https://pyinstaller.org/), utilizado para empaquetar el parcheador.

Proyecto de fans no oficial, independiente de los titulares de los juegos. No se distribuyen imágenes completas del juego ni volcados completos de sus recursos o textos. Hace falta una copia propia compatible. Las traducciones se plantean como parches gratuitos.

## Apoyá el desarrollo de GTrad

GTrad y sus traducciones son gratuitas. Si querés apoyar el desarrollo, podés realizar una donación voluntaria:

- [☕ Cafecito (Argentina)](https://cafecito.app/axio0)
- [❤️ Ko-fi (Internacional)](https://ko-fi.com/axio0)
