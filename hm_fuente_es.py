#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Genera dos bloques de 4 sectores: fuente original y fuente con caracteres ES.

Reutiliza font.py y accents.py del proyecto MIT:
https://github.com/GabriPires/traducao-hm-btn-ptbr
Autor del proyecto de referencia: GabriPires. No modifica el repositorio ni A_FILE.BIN.
"""
import argparse
import itertools
import sys
from pathlib import Path

# Solo posiciones vacías; no usamos 0x1B, 0x1E ni letras alemanas.
# Carácter -> (destino, letra/símbolo base, marca y opciones).
GLIFOS = {
    "Ñ": (0x1A, "N", "tilde", None),
    "Á": (0x1C, "A", "acute", {"drop": (1, 9)}),
    "É": (0x1D, "E", "acute", {"drop": (2, 6)}),
    "á": (0x3A, "a", "acute", {}),
    "ñ": (0x3C, "n", "tilde", {}),
    "¡": (0x3D, "!", "invert", {}),
    "é": (0x3E, "e", "acute", {}),
    "Ü": (0x3F, "U", "diaeresis", {"drop": (1, 4)}),
    "í": (0x4A, "i", "acute", {"dotless": True, "shift": 1}),
    "ó": (0x4B, "o", "acute", {}),
    "ü": (0x4C, "u", "diaeresis", {}),
    "¿": (0x4D, "?", "invert", {}),
    "ú": (0x4E, "u", "acute", {}),
    "Ú": (0x4F, "U", "acute", {"drop": (1, 4)}),
    "Í": (0x5E, "I", "acute", {"drop": (3, 6)}),
    "Ó": (0x5F, "O", "acute", {"drop": (3, 5)}),
}


def codigo_base(ch):
    if "A" <= ch <= "Z":
        return ord(ch) - ord("A")
    if "a" <= ch <= "z":
        return ord(ch) - ord("a") + 0x20
    return {"?": 0x62, "!": 0x63}[ch]


def filas_n(rows):
    """Elige dos filas interiores de N cuya supresión altere menos sus trazos."""
    def distancia(a, b):
        return sum(abs(x - y) for x, y in zip(a, b))

    def coste(pair):
        return (sum(min(distancia(rows[i], rows[i-1]),
                        distancia(rows[i], rows[i+1])) for i in pair),
                abs(pair[0] - 3) + abs(pair[1] - 7))

    return min((pair for pair in itertools.combinations(range(1, 10), 2)
                if pair[1] - pair[0] > 1), key=coste)


def transformar(sheet, accents, ch, base, marca, opciones):
    rows = sheet.glyph(codigo_base(base))
    if marca == "invert":
        return [row[::-1] for row in rows[::-1]]
    if opciones is None:
        opciones = {"drop": filas_n(rows)}
        print("Compresion vertical de N:", opciones["drop"])
    return accents.build(rows, marca, opciones)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("a_file", type=Path)
    p.add_argument("--referencia", type=Path, required=True,
                   help="Carpeta del repositorio GabriPires")
    args = p.parse_args()

    tools = args.referencia / "tools"
    if not (tools / "hmbtn" / "font.py").is_file() or not (tools / "hmbtn" / "accents.py").is_file():
        raise ValueError("No se encontraron font.py y accents.py en el repositorio")
    sys.path.insert(0, str(tools.resolve()))
    from hmbtn import font, accents

    limite = 0x2000
    destinos = {spec[0] for spec in GLIFOS.values()}
    if len(destinos) != len(GLIFOS):
        raise ValueError("Codigos españoles duplicados")
    if font.PACKAGE_LIMIT != limite or font.FONT_RECT != (896, 0, 32, 120):
        raise ValueError("Formato de fuente inesperado")
    with args.a_file.open("rb") as f:
        original = f.read(limite)
    if len(original) != limite:
        raise ValueError("A_FILE.BIN demasiado corto")

    chunks, end = font.read_package(original, 0)
    if end != 6904 or any(original[end:limite]):
        raise ValueError("El paquete no es el original esperado o el espacio libre contiene datos")
    if font.write_package(chunks) != original[:end]:
        raise ValueError("La reconstruccion del paquete original no coincide byte a byte")
    indice = font.find_font(chunks)
    old = font.rle_decode(chunks[indice]["payload"], 7680)
    antes, nueva = font.Sheet(old), font.Sheet(old)
    for code in destinos:
        if not antes.is_blank(code):
            raise ValueError(f"El destino 0x{code:04X} no esta vacio")

    # Marca propia para diéresis: se añade solo a la copia en memoria del módulo.
    accents.MARKS["diaeresis"] = ("..1..1..", "..1..1..")
    for ch, (code, base, marca, opciones) in GLIFOS.items():
        rows = transformar(antes, accents, ch, base, marca, opciones)
        if len(rows) != 12 or any(len(row) != 8 for row in rows):
            raise ValueError(f"Glifo invalido: {ch}")
        if not any(any(row) for row in rows):
            raise ValueError(f"Glifo vacio: {ch}")
        nueva.set_glyph(code, rows)

    cambios = {code for code in range(160) if antes.glyph(code) != nueva.glyph(code)}
    if cambios != destinos:
        raise ValueError("Se cambiaron posiciones no autorizadas")

    chunks[indice]["payload"] = font.rle_encode(bytes(nueva.data))
    if font.rle_decode(chunks[indice]["payload"], 7680) != bytes(nueva.data):
        raise ValueError("La compresion de fuente no es reversible")
    paquete = font.write_package(chunks)
    if len(paquete) > limite:
        raise ValueError(f"El paquete no cabe: {len(paquete)} > {limite}")
    nuevo = paquete + bytes(limite - len(paquete))
    recuperados, nuevo_end = font.read_package(nuevo, 0)
    if recuperados != chunks or nuevo_end != len(paquete):
        raise ValueError("Fallo la relectura del paquete")
    if len(nuevo) != len(original):
        raise ValueError("Cambió el tamaño del bloque")

    out_orig = Path("fuente_ES_original.bin")
    out_new = Path("fuente_ES_nueva.bin")
    if out_orig.exists() or out_new.exists():
        raise ValueError("Ya existe una salida de fuente: no se sobrescribe")
    with out_orig.open("xb") as f:
        f.write(original)
    with out_new.open("xb") as f:
        f.write(nuevo)
    if out_orig.read_bytes() != original or out_new.read_bytes() != nuevo:
        raise OSError("Fallo la verificacion de los archivos guardados")

    print(f"Paquete original: {end} bytes")
    print(f"Paquete nuevo: {len(paquete)} bytes")
    print(f"Espacio libre: {limite-len(paquete)} bytes")
    print(f"Glifos españoles nuevos: {len(cambios)}")
    print("Glifos originales modificados: 0")
    print("Tamaño de cada salida: 8192 bytes")
    print("Compresion y relectura: OK")
    print("\nTabla de caracteres:")
    print(" ".join(f"{ch}={code:04X}" for ch, (code, *_rest) in GLIFOS.items()))
    print("\nVista de los glifos (puntos = fondo):")
    for ch, (code, *_rest) in GLIFOS.items():
        print(f"\n{ch} (0x{code:04X})")
        for row in nueva.glyph(code):
            print("".join("#" if pixel else "." for pixel in row))
    print("\nArchivos:", out_orig, out_new)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, ImportError, IndexError) as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
