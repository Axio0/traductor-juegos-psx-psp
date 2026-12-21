#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Puente GTrad <-> Harvest Moon: Back to Nature (PSX)
#
# Flujo:
#   preparar: JSON extraido -> JSON con codigos protegidos (para GTrad)
#   ajustar:  CSV/JSON de GTrad -> JSON final para insertar en el juego
#
# El CSV de GTrad conserva el espanol correcto (tildes, enie).
# La normalizacion a caracteres compatibles con la fuente del juego
# se aplica SOLO al generar el JSON final.

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path


# Codigos del juego: todos se protegen, incluidos los de cabecera.
TOK = re.compile(r"\{[0-9a-fA-F]{4}\}")

# Separador estructural entre cuadros. No se convierte en marcador.
SEP = re.compile(r"(\{0ffc\}\{0ffb\}\n?)", re.IGNORECASE)

# Marcadores temporales usados durante la traduccion.
MARCADOR = re.compile(r"\[HM_CTRL_[0-9]{4,}\]")

# Secuencia inicial de codigos de control.
PREFIJO = re.compile(r"^(?:\{[0-9a-fA-F]{4}\})+")

ANCHO_NOMBRE = 6

# Codigos de menu de elecciones: sus lineas no se pueden reacomodar.
ELECCION = re.compile(r"\{0ff(?:6|8|9|a)\}", re.IGNORECASE)

# ---------------------------------------------------------------------------
# Normalizacion de caracteres
# ---------------------------------------------------------------------------

REEMPLAZOS = {
    "ñ": "ni", "Ñ": "NI",
    "¿": "", "¡": "",
    "“": '"', "”": '"', "«": '"', "»": '"', "„": '"',
    "‘": '"', "’": '"', "`": '"',
    "…": "...",
    ";": ",",
    "(": "", ")": "",
    "\u00a0": " ",
    "\t": " ",
}

# La tabla del juego no tiene guion ni raya.
RAYA_INICIAL = re.compile(r"(^|\n|\])[ ]*[—–−-]+[ ]*")
RAYA = re.compile(r"[ ]*[—–−-]+[ ]*")


def normalizar(texto):
    """
    Convierte el texto a caracteres que la fuente del juego puede mostrar.
    La enie se reemplaza ANTES de quitar tildes, si no NFD la descompone.
    Una raya o guion al inicio de linea se elimina; en medio pasa a espacio.
    No toca los codigos {xxxx} ni los marcadores [HM_CTRL_xxxx].
    """
    for origen, destino in REEMPLAZOS.items():
        texto = texto.replace(origen, destino)

    texto = RAYA_INICIAL.sub(r"\1", texto)
    texto = RAYA.sub(" ", texto)

    texto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


# Tabla real de hm_texto.py: letras, numeros, espacio y  ? ! . , " :
# El apostrofe solo existe en las contracciones 't 's 'l 'm 'r 'v.
# Se puede reemplazar con --tabla caracteres_validos.txt
CARACTERES_POR_DEFECTO = (
    set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
    | set(' ?!.,":')
)
CONTRACCION = re.compile(r"'[tslmrv]")


def cargar_tabla(ruta):
    """Lee los caracteres validos desde un archivo de texto UTF-8."""
    if not ruta:
        return set(CARACTERES_POR_DEFECTO)

    with Path(ruta).open("r", encoding="utf-8-sig") as f:
        contenido = f.read()

    validos = {c for c in contenido if c not in "\r\n"}
    validos.add(" ")
    return validos


def caracteres_invalidos(texto, validos):
    """Devuelve los caracteres del texto que la tabla no puede representar."""
    sin_codigos = TOK.sub("", texto).replace("\n", "")
    sin_codigos = CONTRACCION.sub("", sin_codigos)
    return sorted({c for c in sin_codigos if c not in validos})


# ---------------------------------------------------------------------------
# Proteccion de codigos
# ---------------------------------------------------------------------------

def separar_bloques(texto):
    """Divide el texto en bloques y separadores, conservando todo."""
    partes = SEP.split(texto)
    bloques = partes[::2]
    separadores = partes[1::2]
    return bloques, separadores


def proteger_bloque(texto, contador, mapa):
    """Sustituye todos los codigos del bloque por marcadores unicos."""
    def reemplazar(match):
        contador[0] += 1
        marcador = f"[HM_CTRL_{contador[0]:04d}]"
        mapa[marcador] = match.group(0)
        return marcador

    return TOK.sub(reemplazar, texto)


def preparar_texto(texto):
    """
    Protege todos los codigos del juego.
    Los separadores {0ffc}{0ffb} permanecen como estructura.
    """
    bloques, separadores = separar_bloques(texto)
    contador = [0]
    mapa = {}

    preparados = [
        proteger_bloque(bloque, contador, mapa)
        for bloque in bloques
    ]

    resultado = []

    for i, bloque in enumerate(preparados):
        resultado.append(bloque)
        if i < len(separadores):
            resultado.append(separadores[i])

    return "".join(resultado), mapa


# ---------------------------------------------------------------------------
# Ancho y ajuste de lineas
# ---------------------------------------------------------------------------

def ancho(texto):
    """Calcula el ancho visible aproximado del texto del juego."""
    total = 0
    pos = 0

    for match in TOK.finditer(texto):
        total += len(texto[pos:match.start()])

        codigo = match.group(0).lower()

        if codigo in ("{400a}", "{400e}", "{400f}"):
            total += ANCHO_NOMBRE
        elif codigo == "{0069}":
            total += 1

        pos = match.end()

    total += len(texto[pos:])
    return total


def envolver_linea(linea, max_ancho):
    """
    Envuelve una linea sin separar codigos de control de sus palabras.
    Conserva los espacios iniciales: en los menus alinean las opciones.
    """
    sangria = linea[:len(linea) - len(linea.lstrip(" "))]
    palabras = linea.split()

    if not palabras:
        return [linea]

    resultado = []
    actual = ""

    for palabra in palabras:
        candidato = palabra if not actual else actual + " " + palabra

        if actual and ancho(sangria + candidato) > max_ancho:
            resultado.append(actual)
            actual = palabra
        else:
            actual = candidato

    if actual:
        resultado.append(actual)

    return [sangria + parte for parte in resultado]


def envolver(texto, max_ancho=32, max_lineas=4):
    """Envuelve el cuerpo respetando los saltos de linea existentes."""
    lineas_salida = []

    for linea in texto.split("\n"):
        lineas_salida.extend(envolver_linea(linea, max_ancho))

    if len(lineas_salida) > max_lineas:
        raise ValueError(
            f"El texto necesita {len(lineas_salida)} lineas; "
            f"el maximo configurado es {max_lineas}."
        )

    return "\n".join(lineas_salida)


def es_dialogo(texto_original):
    """Detecta dialogos por sus codigos iniciales originales."""
    prefijo = PREFIJO.match(texto_original)

    if not prefijo:
        return False

    return "{0ff7}" in prefijo.group(0).lower()


def restaurar_bloque(original_sin_proteger, original_protegido, traducido,
                     mapa, max_ancho, max_lineas, reflujo=False):
    """
    Comprueba los marcadores de un bloque, restaura los codigos
    y ajusta unicamente el cuerpo de los dialogos.
    """
    marcadores_originales = MARCADOR.findall(original_protegido)
    marcadores_traducidos = MARCADOR.findall(traducido)

    if marcadores_originales != marcadores_traducidos:
        raise ValueError(
            "Los marcadores no coinciden en cantidad u orden."
        )

    # Cada marcador debe existir exactamente una vez.
    if len(set(marcadores_originales)) != len(marcadores_originales):
        raise ValueError("Hay marcadores repetidos en el original.")

    restaurado = traducido

    for marcador in marcadores_originales:
        if marcador not in mapa:
            raise ValueError(f"Marcador desconocido: {marcador}")

        restaurado = restaurado.replace(marcador, mapa[marcador], 1)

    if MARCADOR.search(restaurado):
        raise ValueError("Quedaron marcadores sin restaurar.")

    # Los menus y textos informativos conservan sus saltos originales.
    if not es_dialogo(original_sin_proteger):
        return restaurado

    # Separa la cabecera original de su cuerpo.
    prefijo_original = PREFIJO.match(original_sin_proteger)

    if not prefijo_original:
        return restaurado

    cantidad_codigos_cabecera = len(TOK.findall(prefijo_original.group(0)))

    # La cabecera traducida ya esta restaurada. Se extrae la misma
    # cantidad de codigos iniciales para no envolverlos como texto.
    prefijo_traducido = PREFIJO.match(restaurado)

    if not prefijo_traducido:
        raise ValueError("La traduccion perdio la cabecera del dialogo.")

    codigos_traducidos = TOK.findall(prefijo_traducido.group(0))

    if len(codigos_traducidos) != cantidad_codigos_cabecera:
        raise ValueError("Cambio la cantidad de codigos de cabecera.")

    cabecera = prefijo_traducido.group(0)
    cuerpo = restaurado[prefijo_traducido.end():]

    try:
        cuerpo = envolver(cuerpo, max_ancho, max_lineas)
    except ValueError:
        if not reflujo or ELECCION.search(cuerpo):
            raise

        # Reflujo: se ignoran los cortes de linea del modelo, se junta el
        # texto y se vuelve a acomodar al ancho del cuadro.
        cuerpo = envolver(" ".join(cuerpo.split("\n")), max_ancho, max_lineas)

    return cabecera + cuerpo


# ---------------------------------------------------------------------------
# Comando: preparar
# ---------------------------------------------------------------------------

def preparar(args):
    entrada = Path(args.entrada)
    salida = Path(args.salida)

    with entrada.open("r", encoding="utf-8-sig") as f:
        datos = json.load(f)

    if not isinstance(datos, list):
        raise ValueError("El JSON de entrada debe ser una lista.")

    resultado = []
    omitidos = 0
    ids = {i.strip() for i in args.ids.split(",") if i.strip()}

    for item in datos:
        identificador = str(item.get("id", ""))
        original = str(item.get("text", ""))

        if not identificador or not original:
            omitidos += 1
            continue

        if ids and identificador not in ids:
            continue

        if args.prefijo and not identificador.startswith(args.prefijo):
            continue

        if args.desde and identificador < args.desde:
            continue

        if args.hasta and identificador > args.hasta:
            continue

        preparado, _ = preparar_texto(original)

        resultado.append({
            "id": identificador,
            "text": preparado,
            "max": ""
        })

        if args.limite and len(resultado) >= args.limite:
            break

    salida.parent.mkdir(parents=True, exist_ok=True)

    with salida.open("w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"Textos preparados: {len(resultado)}")
    print(f"Entradas omitidas: {omitidos}")
    print(f"Archivo: {salida}")


# ---------------------------------------------------------------------------
# Lectura de traducciones
# ---------------------------------------------------------------------------

def leer_traducciones(ruta):
    """Lee traducciones desde CSV de GTrad o desde JSON."""
    ruta = Path(ruta)
    traducciones = {}

    if ruta.suffix.lower() == ".csv":
        with ruta.open("r", encoding="utf-8-sig", newline="") as f:
            lector = csv.DictReader(f)

            requeridos = {"id", "traduccion"}
            if not lector.fieldnames or not requeridos.issubset(
                set(lector.fieldnames)
            ):
                raise ValueError(
                    "El CSV debe tener al menos las columnas id,traduccion."
                )

            # La columna "estado" es opcional: si existe, solo se toman
            # las filas ok o manual; si no existe, se toman todas.
            tiene_estado = "estado" in lector.fieldnames

            for fila in lector:
                if tiene_estado:
                    estado = str(fila.get("estado", "")).strip().lower()

                    if estado not in ("ok", "manual"):
                        continue

                identificador = str(fila.get("id", "")).strip()
                texto = str(fila.get("traduccion", ""))

                if identificador and texto.strip():
                    traducciones[identificador] = texto

    else:
        with ruta.open("r", encoding="utf-8-sig") as f:
            datos = json.load(f)

        if isinstance(datos, dict):
            for identificador, texto in datos.items():
                if isinstance(texto, str) and texto.strip():
                    traducciones[str(identificador)] = texto

        elif isinstance(datos, list):
            for item in datos:
                identificador = str(item.get("id", ""))
                texto = item.get("traduccion", item.get("text", ""))

                if identificador and isinstance(texto, str) and texto.strip():
                    traducciones[identificador] = texto

        else:
            raise ValueError("Formato JSON de traducciones no valido.")

    return traducciones


# ---------------------------------------------------------------------------
# Comando: ajustar
# ---------------------------------------------------------------------------

def reconstruir(original, traducido_original, validos, max_ancho, max_lineas,
                reflujo=False):
    """
    Valida una traduccion y devuelve el texto final listo para insertar.
    Lanza ValueError con el motivo si algo falla. La usan ajustar y
    reintentar.py, asi las dos aplican exactamente las mismas reglas.
    """
    traducido = normalizar(traducido_original)

    preparado, mapa = preparar_texto(original)

    bloques_originales, separadores_originales = separar_bloques(preparado)
    bloques_traducidos, separadores_traducidos = separar_bloques(traducido)

    if separadores_originales != separadores_traducidos:
        raise ValueError("Se modificaron o eliminaron separadores de cuadros.")

    if len(bloques_originales) != len(bloques_traducidos):
        raise ValueError("Cambio la cantidad de bloques del texto.")

    # Para detectar dialogos se usa el original sin proteger.
    originales_por_bloque, _ = separar_bloques(original)

    if len(originales_por_bloque) != len(bloques_originales):
        raise ValueError("No coincide la estructura del original.")

    bloques_restaurados = []

    for original_bloque, bloque_original, bloque_traducido in zip(
        originales_por_bloque, bloques_originales, bloques_traducidos
    ):
        bloques_restaurados.append(restaurar_bloque(
            original_bloque, bloque_original, bloque_traducido,
            mapa, max_ancho, max_lineas, reflujo
        ))

    # Reconstruye el texto con los separadores originales.
    partes = []

    for i, bloque in enumerate(bloques_restaurados):
        partes.append(bloque)

        if i < len(separadores_originales):
            partes.append(separadores_originales[i])

    texto_final = "".join(partes)

    # Todos los codigos originales deben estar en el mismo orden.
    if TOK.findall(original) != TOK.findall(texto_final):
        raise ValueError(
            "La secuencia final de codigos no coincide con el original."
        )

    # Validacion contra la tabla de caracteres del juego.
    invalidos = caracteres_invalidos(texto_final, validos)

    if invalidos:
        raise ValueError(
            "Caracteres no soportados por la tabla: "
            + " ".join(repr(c) for c in invalidos)
        )

    return texto_final


def ajustar(args):
    ruta_original = Path(args.original)
    ruta_salida = Path(args.salida)

    with ruta_original.open("r", encoding="utf-8-sig") as f:
        originales = json.load(f)

    traducciones = leer_traducciones(args.traduccion)

    # Correcciones (automaticas o manuales): pisan lo que venga de GTrad.
    # Se aplican en el orden dado; la ultima gana.
    for ruta_corr in args.correcciones:
        corregidas = leer_traducciones(ruta_corr)
        traducciones.update(corregidas)
        print(f"Correcciones de {ruta_corr}: {len(corregidas)}")

    validos = cargar_tabla(args.tabla)

    if not isinstance(originales, list):
        raise ValueError("El JSON original debe ser una lista.")

    listos = {}
    revisar = []
    sin_traducir = 0

    for item in originales:
        identificador = str(item.get("id", ""))
        original = str(item.get("text", ""))

        if identificador not in traducciones:
            continue

        traducido_original = traducciones[identificador]

        # Si es igual al original, todavia no se tradujo: no se toca.
        preparado, _ = preparar_texto(original)

        if traducido_original.strip() == preparado.strip():
            sin_traducir += 1
            continue

        try:
            listos[identificador] = reconstruir(
                original, traducido_original, validos,
                args.ancho, args.lineas, args.reflujo
            )
        except Exception as error:
            revisar.append({
                "id": identificador,
                "original": original,
                "traduccion": traducido_original,
                "motivo": str(error)
            })

    ruta_salida.parent.mkdir(parents=True, exist_ok=True)

    with ruta_salida.open("w", encoding="utf-8") as f:
        json.dump(listos, f, ensure_ascii=False, indent=2)

    ruta_revision = ruta_salida.with_name(ruta_salida.stem + "_revisar.json")

    with ruta_revision.open("w", encoding="utf-8") as f:
        json.dump(revisar, f, ensure_ascii=False, indent=2)

    print()
    print("===== RESULTADO =====")
    print(f"Textos reconstruidos: {len(listos)}")
    print(f"Textos para revisar:  {len(revisar)}")
    print(f"Sin traducir (no se tocan): {sin_traducir}")
    print(f"Archivo listo:        {ruta_salida}")
    print(f"Archivo de revision:  {ruta_revision}")


# ---------------------------------------------------------------------------
# Linea de comandos
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Puente de traduccion para Harvest Moon: Back to Nature."
    )

    sub = parser.add_subparsers(dest="comando", required=True)

    p_preparar = sub.add_parser(
        "preparar",
        help="Prepara textos y protege los codigos."
    )
    p_preparar.add_argument("entrada")
    p_preparar.add_argument("salida")
    p_preparar.add_argument("--prefijo", default="")
    p_preparar.add_argument("--desde", default="")
    p_preparar.add_argument("--hasta", default="")
    p_preparar.add_argument("--limite", type=int, default=0)
    p_preparar.add_argument(
        "--ids",
        default="",
        help="Lista de ids separados por coma (solo esos textos)."
    )
    # Se aceptan por compatibilidad con GTrad; preparar no los usa.
    p_preparar.add_argument("--ancho", type=int, default=32)
    p_preparar.add_argument("--lineas", type=int, default=4)
    p_preparar.add_argument("--proyecto", default="")
    p_preparar.set_defaults(func=preparar)

    p_ajustar = sub.add_parser(
        "ajustar",
        help="Normaliza, restaura codigos y prepara el JSON para insertar."
    )
    p_ajustar.add_argument("original")
    p_ajustar.add_argument("traduccion")
    p_ajustar.add_argument("salida")
    p_ajustar.add_argument("--ancho", type=int, default=32)
    p_ajustar.add_argument("--lineas", type=int, default=4)
    p_ajustar.add_argument(
        "--reflujo",
        action="store_true",
        help="Si un dialogo no entra, reacomodar el texto al ancho del "
             "cuadro en vez de mandarlo a revision."
    )
    p_ajustar.add_argument(
        "--tabla",
        default="",
        help="Archivo UTF-8 con los caracteres validos del juego "
             "(por defecto, ASCII imprimible)."
    )
    p_ajustar.add_argument(
        "--correcciones",
        nargs="+",
        default=[],
        help="Uno o mas JSON {id: traduccion} que reemplazan a las del "
             "CSV. Si hay varios, el ultimo gana."
    )
    p_ajustar.set_defaults(func=ajustar)

    args = parser.parse_args()

    try:
        args.func(args)
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
