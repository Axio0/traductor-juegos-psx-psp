#!/usr/bin/env python3
"""parchear_bin - Inserta un A_FILE.BIN modificado dentro del .bin del disco (PSX, Mode 2 Form 1).

Recalcula EDC/ECC de cada sector modificado. NUNCA toca el disco original: escribe una copia.

Uso:
  python parchear_bin.py DISCO.bin A_FILE_original.BIN A_FILE_nuevo.bin SALIDA.bin [--lba 182]
"""
import argparse, shutil, struct, sys
from pathlib import Path

RAW, DATA, OFF = 2352, 2048, 24
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"

ECC_F, ECC_B, EDC_T = [0] * 256, [0] * 256, [0] * 256
for i in range(256):
    j = ((i << 1) ^ (0x11D if i & 0x80 else 0)) & 0xFF
    ECC_F[i] = j
    ECC_B[i ^ j] = i
    e = i
    for _ in range(8):
        e = (e >> 1) ^ (0xD8018001 if e & 1 else 0)
    EDC_T[i] = e

def edc(buf):
    e = 0
    for b in buf:
        e = (e >> 8) ^ EDC_T[(e ^ b) & 0xFF]
    return e

def _pq(src, major_count, minor_count, major_mult, minor_inc):
    size = major_count * minor_count
    dest = bytearray(2 * major_count)
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        a = b = 0
        for _ in range(minor_count):
            t = src[index]
            index += minor_inc
            if index >= size:
                index -= size
            a ^= t
            b ^= t
            a = ECC_F[a]
        a = ECC_B[ECC_F[a] ^ b]
        dest[major] = a
        dest[major + major_count] = a ^ b
    return dest

def calcular_edc_ecc(sector):
    """Devuelve (edc4, p172, q104) de un sector Mode 2 Form 1 de 2352 bytes."""
    e = struct.pack("<I", edc(sector[0x10:0x10 + 0x808]))
    tmp = bytearray(sector[0xC:0xC + 2236])
    tmp[0:4] = b"\x00\x00\x00\x00"              # la direccion cuenta como cero
    tmp[0x80C:0x810] = e                        # el ECC tambien cubre el EDC ya calculado
    p = _pq(tmp, 86, 24, 2, 86)
    tmp[0x810:0x810 + 172] = p
    q = _pq(tmp, 52, 43, 86, 88)
    return e, bytes(p), bytes(q)

def reconstruir(sector, datos):
    s = bytearray(sector)
    s[OFF:OFF + DATA] = datos
    e, p, q = calcular_edc_ecc(s)
    s[0x818:0x81C] = e
    s[0x81C:0x81C + 172] = p
    s[0x8C8:0x8C8 + 104] = q
    return bytes(s)

def es_form1(s):
    return s[:12] == SYNC and s[15] == 2 and s[16:20] == s[20:24] and not (s[18] & 0x20)

def sector_correcto(s):
    e, p, q = calcular_edc_ecc(s)
    return s[0x818:0x81C] == e and s[0x81C:0x81C + 172] == p and s[0x8C8:0x8C8 + 104] == q

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("disco"); ap.add_argument("original"); ap.add_argument("nuevo"); ap.add_argument("salida")
    ap.add_argument("--lba", type=int, default=182, help="sector donde empieza A_FILE.BIN (182 en Harvest Moon)")
    a = ap.parse_args()

    orig = Path(a.original).read_bytes(); nuevo = Path(a.nuevo).read_bytes()
    if len(orig) != len(nuevo):
        sys.exit("ERROR: el A_FILE nuevo no tiene el mismo tamano que el original.")
    if len(orig) % DATA:
        sys.exit("ERROR: el tamano de A_FILE no es multiplo de 2048.")
    n = len(orig) // DATA
    if Path(a.salida).resolve() == Path(a.disco).resolve():
        sys.exit("ERROR: la salida no puede ser el mismo archivo que el disco original.")

    with open(a.disco, "rb") as f:
        total = Path(a.disco).stat().st_size // RAW
        if a.lba + n > total:
            sys.exit("ERROR: A_FILE excede los limites del disco.")
        # 1) el A_FILE original debe estar realmente en ese lugar del disco
        for k in (0, n // 2, n - 1):
            f.seek((a.lba + k) * RAW); s = f.read(RAW)
            if not es_form1(s) or s[OFF:OFF + DATA] != orig[k * DATA:(k + 1) * DATA]:
                sys.exit(f"ERROR: el sector {a.lba + k} del disco no coincide con A_FILE original. Revisa --lba o los archivos.")
        # 2) autocomprobacion: mi calculo de EDC/ECC debe reproducir el de sectores originales
        paso = max(1, n // 200); mal = 0
        for k in range(0, n, paso):
            f.seek((a.lba + k) * RAW); s = f.read(RAW)
            if not sector_correcto(s):
                mal += 1
        print(f"Autocomprobacion EDC/ECC sobre {len(range(0, n, paso))} sectores originales: {mal} fallos")
        if mal:
            sys.exit("ERROR: el calculo EDC/ECC no reproduce el del disco original. No se escribe nada.")

    cambiados = [k for k in range(n) if orig[k * DATA:(k + 1) * DATA] != nuevo[k * DATA:(k + 1) * DATA]]
    print(f"Sectores a modificar: {len(cambiados)} de {n}")
    print("Copiando disco...")
    shutil.copyfile(a.disco, a.salida)

    with open(a.salida, "r+b") as f:
        for i, k in enumerate(cambiados, 1):
            pos = (a.lba + k) * RAW
            f.seek(pos); s = f.read(RAW)
            f.seek(pos); f.write(reconstruir(s, nuevo[k * DATA:(k + 1) * DATA]))
            if i % 500 == 0:
                print(f"  {i}/{len(cambiados)}")
        # 3) relectura de comprobacion
        malos = 0
        for k in cambiados:
            f.seek((a.lba + k) * RAW); s = f.read(RAW)
            if s[OFF:OFF + DATA] != nuevo[k * DATA:(k + 1) * DATA] or not sector_correcto(s):
                malos += 1
    print(f"Comprobacion final: {len(cambiados) - malos} correctos, {malos} con error")
    if malos:
        sys.exit("ERROR: hubo sectores mal escritos. No uses ese archivo.")
    print("Listo:", a.salida)
    print("Recorda: el .cue debe apuntar al nombre de este .bin (copia el .cue y cambia la linea FILE).")

if __name__ == "__main__":
    main()
