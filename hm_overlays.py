#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Inserta los 20 textos autorizados de overlays de HM BTN USA, sin moverlos.

Las ubicaciones de la tabla se contrastaron con OVERLAY_STRINGS en
tools/hmbtn/exetext.py del proyecto GabriPires/traducao-hm-btn-ptbr (MIT).
Referencia: https://github.com/GabriPires/traducao-hm-btn-ptbr
Traducciones españolas propias, a partir del índice local del usuario.

Requiere hm_texto.py con la tabla de caracteres españoles de GTrad.
No modifica el A_FILE original ni la base de la última beta.
"""
import argparse
import re
import struct
import sys
from pathlib import Path

import hm_texto as hm

TAMANO = 133935104
SECTOR = 2048
END = 0xFFFF
SPACE = 0x0FFD
CODIGO = re.compile(r"\{[0-9A-Fa-f]{4}\}")

REGISTROS = (
    ('ov11-70328', 121948968, 25, 'There is a hole.\nGo down?', 'Hay un agujero.\n¿Bajar?'),
    ('ov11-7035C', 121949020, 40, 'Climb the ladder to get out of\nthe mine?', '¿Subir la escalera y salir de\nla mina?'),
    ('ov17-03662', 133074530, 11, 'Race {4000} bets', 'Carr {4000} ap.'),
    ('ov17-0367A', 133074554, 4, 'Odds', 'Cuot'),
    ('ov17-03684', 133074564, 7, 'Tickets', 'Boletos'),
    ('ov17-03694', 133074580, 23, 'You can win      medals', 'Premio:          fichas'),
    ('ov21-04C58', 133375064, 47, "Hey! You're out already.\nYou can't throw anymore.", '¡Eh! Ya estás fuera.\nYa no puedes lanzar.'),
    ('ov21-04CB8', 133375160, 62, "Ahhh, you're out of the game.\nYou can't throw anymore,\nyou know.", 'Ah, estás fuera del juego.\nNo puedes lanzar más,\n¿sabes?'),
    ('ov23-03A40', 133499456, 18, "Happy Farm's Smiley", 'Gr. Happy: Smiley'),
    ('ov23-03A66', 133499494, 17, "River Farm's Puchi", 'Gr. River: Puchi'),
    ('ov23-03A8A', 133499530, 16, "Bambi Farm's Onyx", 'Gr. Bambi: Onyx'),
    ('ov23-03AAC', 133499564, 16, "Max Farm's Speedy", 'Gr. Max: Speedy'),
    ('ov23-03ACE', 133499598, 20, "Markay Family's Dylan", 'Fam. Markay: Dylan'),
    ('ov23-03AF8', 133499640, 23, "Natsume Farm's LuckyStar", 'Gr. Natsume: LuckyStar'),
    ('ov23-03B28', 133499688, 21, "Hungry Garden's Junior", 'Hungry Garden: Junior'),
    ('ov23-03B54', 133499732, 16, "T{0069}Bone Farm's Rex", 'Gr. T{0069}Bone: Rex'),
    ('ov23-03B76', 133499766, 21, "Gaudy Family's Antonio", 'Fam. Gaudy: Antonio'),
    ('ov23-03BA2', 133499810, 16, "Green Farm's Taro", 'Gr. Green: Taro'),
    ('ov25-04D14', 133666068, 44, 'Just a little more!  Come on!\nYou can do it!', '¡Un poco más! ¡Vamos!\n¡Tú puedes!'),
    ('ov25-04D6E', 133666158, 36, 'What happened?\nEverybody is waiting.', '¿Qué pasó?\nTe esperan todos.'),
)


def exigir(condicion, mensaje):
    if not condicion:
        raise ValueError(mensaje)


def encode(texto):
    avisos = set()
    palabras = hm.codificar(texto, sin_acentos=False, avisos=avisos)
    exigir(not avisos, f"Caracteres no soportados: {sorted(avisos)}")
    exigir(palabras[-1] == END and END not in palabras[:-1],
           "Terminador inesperado")
    exigir(hm.decodificar(palabras) == texto, "Codificacion no reversible")
    return palabras[:-1]


def preparar(ident, original, traduccion, capacidad):
    exigir(CODIGO.findall(original) == CODIGO.findall(traduccion),
           f"{ident}: cambiaron codigos")
    antes = original.split("\n")
    despues = traduccion.split("\n")
    exigir(len(antes) == len(despues), f"{ident}: cambio de lineas")
    exigir(len(encode(original)) == capacidad, f"{ident}: capacidad distinta")
    resultado = []
    for i, (a, b) in enumerate(zip(antes, despues)):
        oa, nb = encode(a), encode(b)
        exigir(len(nb) <= len(oa),
               f"{ident} linea {i+1}: {len(nb)} > {len(oa)}")
        resultado.extend(nb)
        resultado.extend([SPACE] * (len(oa) - len(nb)))
        if i < len(antes) - 1:
            resultado.extend(encode("\n"))
    exigir(len(resultado) == capacidad, f"{ident}: longitud final incorrecta")
    # El número de la carrera conserva su posición.
    if ident == "ov17-03662":
        exigir(resultado.index(0x4000) == encode(original).index(0x4000),
               "Se movio el control de la carrera")
    # Campo reservado: conserva sus seis espacios y la posición del sufijo.
    if ident == "ov17-03694":
        exigir(resultado[11:17] == [SPACE] * 6 and
               resultado[17:] == encode("fichas"), "Se movio el campo de medallas")
    return struct.pack(f"<{capacidad}H", *resultado)


def plan(original, base, hdt):
    exigir(len(original) == len(base) == TAMANO, "Tamano inesperado de A_FILE")
    exigir(len(hdt) > 26 and hdt[0] == 0 and
           all(a <= b for a, b in zip(hdt, hdt[1:])) and
           hdt[-1] <= len(original), "HDT invalido")
    exigir(len(REGISTROS) == 20, "Tabla de overlays incorrecta")
    jobs = []
    for ident, absoluto, capacidad, texto, traduccion in REGISTROS:
        bloque, relativo = ident.split("-")
        n = int(bloque[2:])
        rel = int(relativo, 16)
        offset = hdt[n] + rel
        limite = offset + (capacidad + 1) * 2
        exigir(offset == absoluto and offset % 2 == 0 and
               hdt[n] <= offset < limite <= hdt[n+1],
               f"{ident}: ubicacion distinta")
        esperado = struct.pack(f"<{capacidad+1}H", *encode(texto), END)
        exigir(original[offset:limite] == esperado,
               f"{ident}: los bytes originales no coinciden")
        exigir(base[offset:limite] == esperado,
               f"{ident}: el texto de la beta ya cambio")
        if ident == "ov11-70328":
            # No incluir el valor 0x63 inmediatamente anterior al texto.
            exigir(original[offset-2:offset] == base[offset-2:offset] == b"\x63\x00",
                   "El prefijo del texto de la mina no coincide")
        replacement = preparar(ident, texto, traduccion, capacidad)
        jobs.append((offset, offset + capacidad*2, ident, replacement))
    jobs.sort()
    exigir(all(a[1]+2 <= b[0] for a, b in zip(jobs, jobs[1:])),
           "Textos superpuestos")
    return jobs


def insertar(original_path, hdt_path, base_path, salida_path):
    original = Path(original_path).read_bytes()
    base = Path(base_path).read_bytes()
    salida = Path(salida_path)
    exigir(not salida.exists(), "La salida ya existe: no se sobrescribe")
    jobs = plan(original, base, hm.leer_hdt(hdt_path))
    nuevo = bytearray(base)
    sectores = set()
    for inicio, fin, ident, replacement in jobs:
        nuevo[inicio:fin] = replacement
        exigir(nuevo[fin:fin+2] == b"\xff\xff", f"{ident}: terminador cambiado")
        for pos in range(inicio, fin):
            if nuevo[pos] != base[pos]:
                sectores.add(pos // SECTOR)
        print(ident, "OK")
    # Comprueba preservación byte a byte de todos los intervalos fuera de los textos.
    anterior = 0
    for inicio, fin, ident, replacement in jobs:
        exigir(nuevo[anterior:inicio] == base[anterior:inicio], "Cambio fuera del texto")
        exigir(nuevo[inicio:fin] == replacement, f"{ident}: escritura incorrecta")
        anterior = fin
    exigir(nuevo[anterior:] == base[anterior:] and len(nuevo) == len(base),
           "Cambio fuera de los textos o del tamano")
    with salida.open("xb") as f:
        f.write(nuevo)
    exigir(salida.read_bytes() == nuevo, "La relectura del archivo no coincide")
    print("Textos insertados:", len(jobs))
    print("Sectores de datos modificados:", len(sectores))
    print("Fuente y resto de A_FILE conservados.")
    print("Archivo:", salida)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", help="A_FILE.BIN original")
    parser.add_argument("hdt", help="A_FILE.HDT original")
    parser.add_argument("base", help="A_FILE de la ultima beta")
    parser.add_argument("salida", help="Nuevo A_FILE, sin sobrescribir")
    args = parser.parse_args()
    try:
        insertar(args.original, args.hdt, args.base, args.salida)
    except (OSError, ValueError, struct.error, IndexError) as e:
        print("ERROR:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
