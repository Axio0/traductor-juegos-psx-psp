# GTrad — Traductor de videojuegos con IA local

GTrad es un proyecto experimental para facilitar la traducción de videojuegos
al español mediante IA local (Ollama). Su objetivo a largo plazo es automatizar
la extracción, traducción, revisión e inserción de textos de juegos de PS1 y PSP.

Por ahora, el flujo se ha probado con **Harvest Moon: Back to Nature (PSX, USA)**.
No es todavía un traductor universal: cada juego puede requerir un extractor,
una codificación de caracteres y un sistema de reinserción específicos.
El soporte de PSP queda pendiente.

## Harvest Moon: Back to Nature — español Beta 7

Primera traducción de prueba desarrollada con GTrad y revisión manual.
La Beta 7 incorpora diálogos, menús, calendario, caracteres propios del español
y textos de minijuegos.

- 5845 registros incorporados al archivo de diálogos.
- 316 entradas del ejecutable modificadas y 11 etiquetas de calendario adaptadas.
- 20 textos adicionales de overlays (minijuegos y otros eventos).
- Tildes, ñ, Ñ, diéresis y signos de apertura.
- Validación de sectores EDC/ECC y del SHA-256 de la imagen final.
- Arranque y pruebas iniciales realizados en DuckStation.

Es una beta para testers. Todavía pueden existir errores de traducción,
problemas de espacio, textos sin localizar o eventos que requieren pruebas.

### Cómo aplicar la traducción (Windows)

Cuando se publique la Beta 7 en la sección [Releases](../../releases):

1. Descarga el parcheador portátil de la Beta 7.
2. Utiliza una copia propia del BIN original de Harvest Moon: Back to Nature
   (USA), sin modificar.
3. Arrastra el BIN sobre el ejecutable del parcheador o abre el programa
   y selecciona el BIN.
4. Espera a que finalice la verificación. Se crearán, junto al original,
   `Harvest Moon ES Beta 7.bin` y `Harvest Moon ES Beta 7.cue`.
5. Abre el nuevo CUE en tu emulador.

No hace falta instalar Python ni Ollama para utilizar el EXE portátil.
El original no se modifica. Si ya existe una salida de la Beta 7 en la misma
carpeta, el programa evita sobrescribirla.

**Versión compatible:** PSX USA, SLUS_011.15, BIN MODE2/2352.

| Imagen | SHA-256 |
| --- | --- |
| Original | `41f81532a5fd70d6f79e7b5750513c35eee732d5e31ba144a1db7e90d84d97de` |
| Beta 7 | `aeb834c62aa18e57d65ec00e7eff77a1fac3a26a4a26deb0e518a146980d37d0` |

La release puede incluir también el parche Xdelta independiente para utilizarlo
con otras herramientas compatibles.

## Herramientas de desarrollo

Esta sección es para quienes desean experimentar con la traducción de textos,
no para quienes solo desean jugar a la Beta 7.

| Archivo | Función |
| --- | --- |
| `gtrad.py` | Gestiona proyectos, traducción local, revisión y exportación. |
| `hm_texto.py` | Extrae, verifica y reinserta textos de Harvest Moon. |
| `hm_puente.py` | Protege códigos de control y ajusta traducciones al formato del juego. |
| `hm_puente_con_acentos.py` | Variante con reflujo y soporte de caracteres españoles. |
| `reintentar.py` y `tanda.py` | Automatización de tandas y reintentos de validación. |
| `buscar_codigos.py` | Ayuda a identificar códigos de control en los textos. |
| `hm_ejecutable.py` | Herramientas de revisión e inserción de textos del ejecutable. |
| `hm_fuente_es.py` | Genera los caracteres españoles usando la fuente de la copia local. |
| `hm_overlays.py` | Aplica correcciones puntuales de textos de overlays. |
| `hm_revision_textos.py` | Revisión específica de los datos de la Beta 6 para generar la Beta 7. |
| `parchear_bin.py` | Inserta archivos modificados en el disco y recalcula EDC/ECC. |
| `HarvestMoon_ES.py` | Código fuente del parcheador portátil de la Beta 7. |
| `caracteres_validos.txt` | Tabla utilizada para validar caracteres. |

### Requisitos de GTrad

- Python 3 y el paquete `requests`.
- Ollama ejecutándose localmente y un modelo de traducción instalado.
- Archivos obtenidos de una copia propia del juego.

```powershell
python -m pip install requests
python gtrad.py -h
```

Ejemplo de un primer lote de cinco textos (tras extraer A_FILE.BIN y A_FILE.HDT
de la imagen propia):

```powershell
python hm_texto.py verificar A_FILE.BIN A_FILE.HDT
python hm_texto.py extraer A_FILE.BIN A_FILE.HDT extraidos.json
python hm_puente.py preparar extraidos.json para_gtrad.json --limite 5
python gtrad.py nuevo HM_demo
python gtrad.py importar HM_demo para_gtrad.json
python gtrad.py traducir HM_demo --limite 5
python gtrad.py exportar HM_demo traducciones.csv --formato csv
python hm_puente.py ajustar extraidos.json traducciones.csv final.json --tabla caracteres_validos.txt
```

Edita `proyectos/HM_demo/proyecto.json` para elegir el modelo y configurar
el contexto antes de traducir. Revisa los textos rechazados antes de insertarlos.

Para conservar tildes, ñ y signos de apertura, es necesario usar la variante con
acentos y activar `--con-acentos` al ajustar e insertar, junto con la fuente
española y la tabla de caracteres correspondiente. No actives esta opción en
una imagen que todavía tenga la fuente original.

Los scripts de fuente, overlays y revisión son específicos de Harvest Moon
y algunos necesitan material de trabajo local, índices de validación o módulos
externos que no se incluyen en el repositorio. El repositorio por sí solo no
reconstruye automáticamente todos los pasos de la Beta 7. Para jugar, utiliza
el parche de la release.

## Cómo colaborar

Los reportes de testers ayudan a encontrar problemas que no aparecen en las
comprobaciones automáticas. Si encuentras alguno, indica:

- Versión del parche y emulador o consola utilizados.
- Día, estación, lugar, personaje o evento en el que ocurrió.
- Qué esperabas ver y qué sucedió; una captura puede ayudar.

Son especialmente útiles los reportes de textos en inglés, errores de
traducción, texto cortado, caracteres incorrectos y bloqueos.

## Créditos y uso

- Proyecto GTrad y localización española: Axio0.
- Traducción asistida por IA local y revisiones realizadas durante el desarrollo.
- Referencia técnica para la fuente y los overlays:
  [GabriPires/traducao-hm-btn-ptbr](https://github.com/GabriPires/traducao-hm-btn-ptbr).
- [Xdelta](https://github.com/jmacd/xdelta), utilizado por el parcheador.
- [PyInstaller](https://pyinstaller.org/), utilizado para empaquetar el parcheador.

Proyecto de fans no oficial, independiente de los titulares del juego.
No se distribuyen imágenes completas del juego ni volcados completos de sus
recursos o textos. Hace falta una copia propia compatible. La traducción se
plantea como un parche gratuito.

## Apoyá el desarrollo de GTrad

GTrad y sus traducciones son gratuitas. Si querés apoyar el
desarrollo del proyecto, podés realizar una donación voluntaria.

- [☕ Cafecito (Argentina)](https://cafecito.app/axio0)
- [❤️ Ko-fi (Internacional)](https://ko-fi.com/axio0)

## Apoyá el desarrollo de GTrad

GTrad y sus traducciones son gratuitas. Si querés apoyar el
desarrollo del proyecto, podés realizar una donación voluntaria.

- [☕ Cafecito (Argentina)](https://cafecito.app/axio0)
- [❤️ Ko-fi (Internacional)](https://ko-fi.com/axio0)
