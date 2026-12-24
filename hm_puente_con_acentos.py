#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Puente GTrad <-> Harvest Moon: Back to Nature (PSX)
#
# Flujo:
#   preparar: JSON extraido -> JSON con codigos protegidos (para GTrad)
#   ajustar:  CSV/JSON de GTrad -> JSON final para insertar en el juego
#
# El CSV de GTrad conserva el espanol correcto.
# La normalizacion a caracteres compatibles con la fuente del juego
# se aplica SOLO al generar el JSON final.

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path


# Codigos del juego.
TOK = re.compile(r"\{[0-9a-fA-F]{4}\}")

# Separador estructural entre cuadros.
# No se convierte en marcador.
SEP = re.compile(r"(\{0ffc\}\{0ffb\}\n?)", re.IGNORECASE)

# Marcadores temporales usados durante la traduccion.
MARCADOR = re.compile(r"\[HM_CTRL_[0-9]{4,}\]")

# Secuencia inicial de codigos de control.
PREFIJO = re.compile(r"^(?:\{[0-9a-fA-F]{4}\})+")

ANCHO_NOMBRE = 6

# Codigos de menu de elecciones.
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

CARACTERES_ES = set("ÑÁÉáñ¡éÜíóü¿úÚÍÓ")


# La tabla del juego no tiene guion ni raya.
RAYA_INICIAL = re.compile(r"(^|\n|\])[ ]*[—–−-]+[ ]*")
RAYA = re.compile(r"[ ]*[—–−-]+[ ]*")


def normalizar(texto, con_acentos=False):
    """
    Convierte texto a la fuente del juego.
    Por defecto conserva la compatibilidad con la fuente original.
    Con con_acentos=True preserva los 16 glifos de la fuente ES.
    No toca los codigos {xxxx} ni los marcadores [HM_CTRL_xxxx].
    """
    if con_acentos:
        texto = unicodedata.normalize("NFC", texto)

    for origen, destino in REEMPLAZOS.items():
        if con_acentos and origen in CARACTERES_ES:
            continue
        texto = texto.replace(origen, destino)

    texto = RAYA_INICIAL.sub(r"\1", texto)
    texto = RAYA.sub(" ", texto)

    if con_acentos:
        return "".join(
            c if c in CARACTERES_ES else "".join(
                d for d in unicodedata.normalize("NFD", c)
                if unicodedata.category(d) != "Mn"
            )
            for c in texto
        )

    texto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


# Tabla real de hm_texto.py.
# El apostrofe solo existe en las contracciones 't 's 'l 'm 'r 'v.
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
    """Devuelve los caracteres no representables por la tabla."""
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


def caracter_linguistico(match):
    """Interpreta solo codigos con significado linguistico conocido.

    0053 se usa para la contraccion inglesa 'd.
    0069 se trata como guion solo entre letras (part-time, get-together).
    Se conserva cuando aparece aislado, repetido o en estructuras graficas.
    """
    codigo = match.group(0).lower()
    if codigo == "{0053}":
        return "'d"
    if codigo == "{0069}":
        texto = match.string
        if (match.start() > 0 and match.end() < len(texto)
                and texto[match.start() - 1].isalpha()
                and texto[match.end()].isalpha()):
            return "-"
    return None


def codigos_estructurales(texto):
    """Devuelve solo los codigos que deben sobrevivir a la traduccion."""
    return [m.group(0) for m in TOK.finditer(texto)
            if caracter_linguistico(m) is None]


def proteger_bloque(texto, contador, mapa, legado=False):
    """Sustituye los codigos del bloque por marcadores unicos."""

    def reemplazar(match):
        contador[0] += 1
        marcador = f"[HM_CTRL_{contador[0]:04d}]"
        if not legado:
            caracter = caracter_linguistico(match)
            if caracter is not None:
                return caracter
        mapa[marcador] = match.group(0)
        return marcador

    return TOK.sub(reemplazar, texto)


def preparar_texto(texto, legado=False):
    """
    Protege todos los codigos del juego.
    Los separadores {0ffc}{0ffb} permanecen como estructura.
    """
    bloques, separadores = separar_bloques(texto)
    contador = [0]
    mapa = {}

    preparados = [
        proteger_bloque(bloque, contador, mapa, legado)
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
    Conserva los espacios iniciales de los menus.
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

    salida = [sangria + parte for parte in resultado]
    if any(ancho(linea) > max_ancho for linea in salida):
        raise ValueError(f"Una palabra o linea supera el ancho maximo de {max_ancho}.")
    return salida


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


def restaurar_bloque(
    original_sin_proteger,
    original_protegido,
    traducido,
    mapa,
    max_ancho,
    max_lineas,
    reflujo=False,
    continuacion_dialogo=False
):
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

    if len(set(marcadores_originales)) != len(marcadores_originales):
        raise ValueError("Hay marcadores repetidos en el original.")

    restaurado = traducido

    for marcador in marcadores_originales:
        if marcador not in mapa:
            raise ValueError(f"Marcador desconocido: {marcador}")

        restaurado = restaurado.replace(marcador, mapa[marcador], 1)

    if MARCADOR.search(restaurado):
        raise ValueError("Quedaron marcadores sin restaurar.")

    if TOK.sub("", original_sin_proteger).strip() and not TOK.sub("", restaurado).strip():
        raise ValueError("Un cuadro con texto original quedo vacio.")

    dialogo = es_dialogo(original_sin_proteger)
    if not dialogo and not continuacion_dialogo:
        return restaurado

    cabecera = ""
    cuerpo = restaurado
    if dialogo:
        prefijo_original = PREFIJO.match(original_sin_proteger)
        prefijo_traducido = PREFIJO.match(restaurado)
        if not prefijo_traducido:
            raise ValueError("La traduccion perdio la cabecera del dialogo.")
        if TOK.findall(prefijo_original.group(0)) != TOK.findall(prefijo_traducido.group(0)):
            raise ValueError("Cambio la cabecera del dialogo.")
        cabecera = prefijo_traducido.group(0)
        cuerpo = restaurado[prefijo_traducido.end():]

    try:
        cuerpo = envolver(cuerpo, max_ancho, max_lineas)

    except ValueError:
        if not reflujo or ELECCION.search(cuerpo):
            raise

        # Reacomoda el texto sin modificar los codigos.
        cuerpo = envolver(
            " ".join(cuerpo.split("\n")),
            max_ancho,
            max_lineas
        )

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

def reconstruir(
    original,
    traducido_original,
    validos,
    max_ancho,
    max_lineas,
    reflujo=False,
    con_acentos=False
):
    """
    Valida una traduccion y devuelve el texto final listo para insertar.
    La usan ajustar y reintentar.py.
    """
    if con_acentos:
        validos = set(validos) | CARACTERES_ES
    traducido = normalizar(traducido_original, con_acentos=con_acentos)
    _, mapa_legado = preparar_texto(original, legado=True)
    preparado, mapa = preparar_texto(original)

    # Mantener compatibilidad con el CSV antiguo, sin renumerar los
    # marcadores restantes. Solo se retiran los que eran linguisticos.
    for marcador, codigo in mapa_legado.items():
        if marcador in mapa:
            continue
        if codigo.lower() == "{0069}":
            # Si el marcador antiguo quedo entre dos palabras, no unirlas.
            patron = r"(?<=[^\W\d_])" + re.escape(marcador) + r"(?=[^\W\d_])"
            traducido = re.sub(patron, " ", traducido)
        traducido = traducido.replace(marcador, "")

    bloques_originales, separadores_originales = separar_bloques(preparado)
    bloques_traducidos, separadores_traducidos = separar_bloques(traducido)

    # CAMBIO:
    # Compara los codigos estructurales sin exigir que el modelo
    # conserve el salto de linea posterior al separador.
    # Al reconstruir se utilizan los separadores originales.
    sep_originales = [
        s.rstrip("\n").lower()
        for s in separadores_originales
    ]

    sep_traducidos = [
        s.rstrip("\n").lower()
        for s in separadores_traducidos
    ]

    if sep_originales != sep_traducidos:
        raise ValueError(
            "Se modificaron o eliminaron separadores de cuadros."
        )

    if len(bloques_originales) != len(bloques_traducidos):
        raise ValueError("Cambio la cantidad de bloques del texto.")

    originales_por_bloque, _ = separar_bloques(original)

    if len(originales_por_bloque) != len(bloques_originales):
        raise ValueError("No coincide la estructura del original.")

    bloques_restaurados = []
    dialogo_activo = False

    for original_bloque, bloque_original, bloque_traducido in zip(
        originales_por_bloque,
        bloques_originales,
        bloques_traducidos
    ):
        dialogo_activo = dialogo_activo or es_dialogo(original_bloque)
        bloques_restaurados.append(
            restaurar_bloque(
                original_bloque,
                bloque_original,
                bloque_traducido,
                mapa,
                max_ancho,
                max_lineas,
                reflujo,
                continuacion_dialogo=dialogo_activo
            )
        )

    # Reconstruye utilizando los separadores originales.
    partes = []

    for i, bloque in enumerate(bloques_restaurados):
        partes.append(bloque)

        if i < len(separadores_originales):
            partes.append(separadores_originales[i])

    texto_final = "".join(partes)

    # Todos los codigos originales deben conservarse en el mismo orden.
    if codigos_estructurales(original) != TOK.findall(texto_final):
        raise ValueError(
            "La secuencia final de codigos no coincide con el original."
        )

    invalidos = caracteres_invalidos(texto_final, validos)

    if invalidos:
        raise ValueError(
            "Caracteres no soportados por la tabla: "
            + " ".join(repr(c) for c in invalidos)
        )

    # GTRAD_VALIDACION_SECTOR
    import hm_texto

    if con_acentos:
        faltan = CARACTERES_ES - set(hm_texto.ENC)
        if faltan:
            raise ValueError("Primero instala la tabla española en hm_texto.py. Faltan: "
                             + "".join(sorted(faltan)))

    avisos = set()
    cantidad = len(hm_texto.codificar(texto_final, sin_acentos=not con_acentos, avisos=avisos))
    if con_acentos and avisos:
        raise ValueError("Caracteres sin codificar: " + "".join(sorted(avisos)))

    if cantidad > hm_texto.WORDS:
        exceso = cantidad - hm_texto.WORDS

        raise ValueError(
            f"Texto demasiado largo para el sector: "
            f"{cantidad} > {hm_texto.WORDS} palabras binarias. "
            f"Reduce al menos {exceso} unidades codificadas. "
            "Acorta las frases sin perder informacion ni "
            "modificar los codigos de control."
        )

    return texto_final


def ajustar(args):
    ruta_original = Path(args.original)
    ruta_salida = Path(args.salida)

    with ruta_original.open("r", encoding="utf-8-sig") as f:
        originales = json.load(f)

    traducciones = leer_traducciones(args.traduccion)

    # Las correcciones posteriores tienen prioridad.
    for ruta_corr in args.correcciones:
        corregidas = leer_traducciones(ruta_corr)
        traducciones.update(corregidas)
        print(f"Correcciones de {ruta_corr}: {len(corregidas)}")

    validos = cargar_tabla(args.tabla)
    con_acentos = getattr(args, "con_acentos", False)
    if con_acentos:
        import hm_texto
        faltan = CARACTERES_ES - set(hm_texto.ENC)
        if faltan:
            raise ValueError("Primero instala la tabla española en hm_texto.py. Faltan: "
                             + "".join(sorted(faltan)))
        validos |= CARACTERES_ES
        print("Modo fuente española: conserva ñ, tildes, diéresis y signos.")

    if not isinstance(originales, list):
        raise ValueError("El JSON original debe ser una lista.")

    listos = {}
    revisar = []
    sin_traducir = 0

    for item in originales:
        identificador = str(item.get("id", ""))
        original = str(item.get("text", ""))

        if identificador not in traducciones:
            sin_traducir += 1
            continue

        traducido_original = traducciones[identificador]
        preparado, _ = preparar_texto(original)

        if traducido_original.strip() in (preparado.strip(), preparar_texto(original, legado=True)[0].strip()):
            sin_traducir += 1
            continue

        try:
            listos[identificador] = reconstruir(
                original,
                traducido_original,
                validos,
                args.ancho,
                args.lineas,
                args.reflujo,
                con_acentos=con_acentos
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

    ruta_revision = ruta_salida.with_name(
        ruta_salida.stem + "_revisar.json"
    )

    with ruta_revision.open("w", encoding="utf-8") as f:
        json.dump(revisar, f, ensure_ascii=False, indent=2)

    print()
    print("===== RESULTADO =====")
    print(f"Textos reconstruidos: {len(listos)}")
    print(f"Textos para revisar:  {len(revisar)}")
    print(f"Sin traducir (no se tocan): {sin_traducir}")
    print(f"Archivo listo:        {ruta_salida}")
    print(f"Archivo de revision:   {ruta_revision}")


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
        help="Lista de ids separados por coma."
    )

    p_preparar.add_argument("--ancho", type=int, default=32)
    p_preparar.add_argument("--lineas", type=int, default=4)
    p_preparar.add_argument("--proyecto", default="")
    p_preparar.set_defaults(func=preparar)

    p_ajustar = sub.add_parser(
        "ajustar",
        help="Normaliza, restaura codigos y prepara el JSON final."
    )

    p_ajustar.add_argument("original")
    p_ajustar.add_argument("traduccion")
    p_ajustar.add_argument("salida")
    p_ajustar.add_argument("--ancho", type=int, default=32)
    p_ajustar.add_argument("--lineas", type=int, default=4)

    p_ajustar.add_argument(
        "--reflujo",
        action="store_true",
        help="Reacomoda el texto al ancho del cuadro."
    )

    p_ajustar.add_argument(
        "--con-acentos",
        action="store_true",
        help="Conserva los 16 caracteres nuevos (requiere la fuente ES parcheada)."
    )

    p_ajustar.add_argument(
        "--tabla",
        default="",
        help="Archivo UTF-8 con los caracteres validos del juego."
    )

    p_ajustar.add_argument(
        "--correcciones",
        nargs="+",
        default=[],
        help="JSON de correcciones. El ultimo tiene prioridad."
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