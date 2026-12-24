#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Valida e inserta textos fijos de un ejecutable PS-X EXE.
No mueve punteros, terminadores, saltos de linea ni el archivo original.
Requiere hm_texto.py (el decodificador del proyecto).
"""
import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

import hm_texto as hm

BASE = 0x80010000
HEADER = 0x800
SIZE = 323584
END = 0xFFFF
LIMITS = {
    "principal": (0x8005175C, 0x80054BBA),
    "nombres": (0x800556B6, 0x800558A2),
}
TOKEN = re.compile(r"\{[0-9a-fA-F]{4}\}")
# Estas pantallas tienen rejillas, columnas o valores incrustados.
FIXED_CONTROLS = {
    "exe-80051AF6", "exe-800537B2", "exe-80053888",
    "exe-80053946", "exe-80053B22", "exe-80053636",
    "exe-80051D9E", "exe-80051DBA", "exe-80051C0E",
    "exe-80051D8E",
}
EXACT_LENGTH = {"exe-80054396", "exe-800543A2"}
EXPECTED_COUNTS = {"principal": 354, "nombres": 39}
CALENDAR = (
    (0x8004908C, 6, {"Spring": "Prim.", "Summer": "Verano", "Fall": "Otonio", "Winter": "Inv."}),
    (0x800490BC, 3, {"Mon": "Lun", "Tue": "Mar", "Wed": "Mie", "Thu": "Jue", "Fri": "Vie", "Sat": "Sab", "Sun": "Dom"}),
)


def read_json(path):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError(f"Clave JSON duplicada: {k}")
            result[k] = v
        return result
    return json.loads(Path(path).read_text(encoding="utf-8-sig"),
                      object_pairs_hook=unique)


def encode(s):
    if not isinstance(s, str):
        raise ValueError("Texto no es una cadena")
    if "\r" in s:
        raise ValueError("Usa LF, no CR ni CRLF")
    bad = set()
    w = hm.codificar(s, sin_acentos=False, avisos=bad)
    if bad:
        raise ValueError(f"Caracteres no soportados: {sorted(bad)!r}")
    if not w or w[-1] != END or END in w[:-1]:
        raise ValueError("Terminador inesperado")
    if hm.decodificar(w) != s:
        raise ValueError("La codificacion no es reversible")
    return w[:-1]


def controls(s):
    return [(m.group().lower(), len(encode(s[:m.start()]))) for m in TOKEN.finditer(s)]


def prepare(original, translation, ident, n):
    old_lines, new_lines = original.split("\n"), translation.split("\n")
    if len(old_lines) != len(new_lines):
        raise ValueError("Cambio la cantidad de lineas")
    if len(encode(original)) != n:
        raise ValueError("Longitud original distinta del indice")
    if ident in EXACT_LENGTH and len(encode(translation)) != n:
        raise ValueError("Este texto debe ocupar el largo exacto")
    space, newline = encode(" "), encode("\n")
    if len(space) != 1 or len(newline) != 1:
        raise ValueError("Tabla de espacios/saltos inesperada")
    result = []
    for k, (o, t) in enumerate(zip(old_lines, new_lines), 1):
        oc, nc = controls(o), controls(t)
        if [v for v, _ in oc] != [v for v, _ in nc]:
            raise ValueError(f"Linea {k}: cambiaron los codigos de control")
        if ident in FIXED_CONTROLS and oc != nc:
            raise ValueError(f"Linea {k}: cambiaron posiciones de controles")
        ow, tw = encode(o), encode(t)
        if len(tw) > len(ow):
            raise ValueError(f"Linea {k}: {len(tw)} > {len(ow)} unidades")
        result.extend(tw)
        result.extend(space * (len(ow) - len(tw)))
        if k < len(old_lines):
            result.extend(newline)
    if len(result) != n:
        raise ValueError("Longitud final distinta")
    return result


def plan(index_path, translations_path):
    items = read_json(index_path)
    trans = read_json(translations_path)
    if not isinstance(items, list) or not isinstance(trans, dict):
        raise ValueError("Formato de indice/traducciones incorrecto")
    ids = [t["id"] for t in items]
    if len(ids) != 393 or len(ids) != len(set(ids)):
        raise ValueError("Se esperaban 393 IDs unicos")
    if set(ids) != set(trans):
        raise ValueError(f"IDs diferentes: faltan {len(set(ids)-set(trans))}, sobran {len(set(trans)-set(ids))}")
    counts = {k: 0 for k in LIMITS}
    expected_next = {k: v[0] for k, v in LIMITS.items()}
    jobs = []
    for t in sorted(items, key=lambda x: x["offset"]):
        ident, block, off, n, original = (t[k] for k in ("id", "bloque", "offset", "max", "text"))
        if block not in LIMITS or type(off) is not int or type(n) is not int or n < 1:
            raise ValueError(f"Registro invalido: {ident}")
        addr = BASE + off - HEADER
        low, high = LIMITS[block]
        if ident != f"exe-{addr:08X}" or addr != expected_next[block] or off % 2 or addr < low or addr + n*2 > high or off + (n+1)*2 > SIZE:
            raise ValueError(f"Offset/limite incorrecto: {ident}")
        expected_next[block] = addr + (n+1)*2
        counts[block] += 1
        try:
            replacement = prepare(original, trans[ident], ident, n)
        except Exception as exc:
            raise ValueError(f"{ident}: {exc}") from exc
        jobs.append((ident, off, n, original, trans[ident], replacement))
    if counts != EXPECTED_COUNTS:
        raise ValueError(f"Cantidad de registros inesperada: {counts}")
    return jobs


def validate(index_path, translations_path):
    jobs = plan(index_path, translations_path)
    modified = sum(o != t for _, _, _, o, t, _ in jobs)
    print(f"Registros validados: {len(jobs)}")
    print(f"Traducciones diferentes: {modified}")
    print(f"Conservados: {len(jobs)-modified}")
    print("Errores: 0")
    return jobs


def calendar_jobs(data):
    """Tablas de ancho fijo; verifica todos los nombres antes de escribir."""
    result = []
    for addr, width, mapping in CALENDAR:
        start = addr - BASE + HEADER
        seen = set()
        for i in range(len(mapping)):
            off = start + i * width * 2
            old = list(struct.unpack_from(f"<{width}H", data, off))
            label = hm.decodificar(old)
            key = label.rstrip(" ")
            if key not in mapping or key in seen or END in old:
                raise ValueError(f"Tabla calendario no reconocida 0x{addr:08X}: {label!r} ({old})")
            seen.add(key)
            new = encode(mapping[key])
            if len(new) > width:
                raise ValueError(f"Etiqueta calendario demasiado larga: {key}")
            new += encode(" ") * (width-len(new))
            result.append((off, key, mapping[key], new))
        if seen != set(mapping):
            raise ValueError("Tabla de calendario incompleta")
    return result


def insert(original_path, index_path, translations_path, output_path):
    input_path, output = Path(original_path), Path(output_path)
    if input_path.resolve() == output.resolve() or output.exists():
        raise ValueError("La salida debe ser un archivo nuevo")
    jobs = validate(index_path, translations_path)
    data = input_path.read_bytes()
    if len(data) != SIZE or data[:8] != b"PS-X EXE" or struct.unpack_from("<I", data, 0x18)[0] != BASE:
        raise ValueError("No coincide la cabecera/tamano esperado del ejecutable")
    buf = bytearray(data)
    permitted = set()
    patched = 0
    for ident, off, n, original, translation, replacement in jobs:
        before = struct.unpack_from(f"<{n+1}H", data, off)
        if before[-1] != END or END in before[:-1] or hm.decodificar(before) != original:
            raise ValueError(f"{ident}: contenido original o terminador distinto")
        if list(before[:-1]) != encode(original):
            raise ValueError(f"{ident}: bytes originales no coinciden con la tabla")
        if original == translation:
            continue
        # Solo escribe el cuerpo, conserva el terminador original.
        struct.pack_into(f"<{n}H", buf, off, *replacement)
        permitted.update(range(off, off+n*2))
        check = struct.unpack_from(f"<{n+1}H", buf, off)
        if list(check[:-1]) != replacement or check[-1] != END:
            raise ValueError(f"{ident}: fallo de verificacion")
        patched += 1
    calendar = calendar_jobs(data)
    for off, old, new, words in calendar:
        struct.pack_into(f"<{len(words)}H", buf, off, *words)
        permitted.update(range(off, off+2*len(words)))
        if list(struct.unpack_from(f"<{len(words)}H", buf, off)) != words:
            raise ValueError("No coincide tabla de calendario tras escritura")
    diff = {i for i, (a, b) in enumerate(zip(data, buf)) if a != b}
    if len(buf) != len(data) or not diff <= permitted:
        raise ValueError("Se modificaron bytes fuera de los registros")
    with output.open("xb") as f:
        f.write(buf)
    if output.read_bytes() != buf:
        raise OSError("La relectura del archivo no coincide")
    print(f"Textos modificados: {patched}")
    print(f"Etiquetas de calendario modificadas: {len(calendar)}")
    print(f"Bytes modificados: {len(diff)}")
    print(f"Tamano: {len(buf)} (sin cambios)")
    print(f"SHA256 original: {hashlib.sha256(data).hexdigest()}")
    print(f"SHA256 salida:   {hashlib.sha256(buf).hexdigest()}")
    print(f"Archivo: {output}")


def audit(path, index_path):
    """Busca etiquetas restantes en todo el ejecutable, sin modificarlo."""
    data = Path(path).read_bytes()
    if len(data) != SIZE or data[:8] != b"PS-X EXE":
        raise ValueError("No es el ejecutable esperado")
    print("===== TABLAS DE CALENDARIO =====")
    for addr, width, mapping in CALENDAR:
        start = addr-BASE+HEADER
        for i in range(len(mapping)):
            words = struct.unpack_from(f"<{width}H",data,start+i*width*2)
            print(f"0x{addr+i*width*2:08X}: {hm.decodificar(words)!r} | " + " ".join(f"{w:04X}" for w in words))
    try:
        calendar_jobs(data)
        print("Calendario: OK, tablas reconocidas.")
    except ValueError as exc:
        print("Calendario: REVISAR:", exc)
    print("===== OTRAS COINCIDENCIAS =====")
    known = [(x["offset"], x["offset"] + (x["max"]+1)*2) for x in read_json(index_path)]
    for term in ("Spring", "Summer", "Fall", "Autumn", "Winter", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"):
        for s in (term, term.upper(), term.lower()):
            if s != term and s == term.lower() and len(term) == 3:
                continue
            words = encode(s)
            needle = struct.pack(f"<{len(words)}H", *words)
            pos, hits = 0, []
            while True:
                pos = data.find(needle, pos)
                if pos < 0:
                    break
                if pos >= HEADER and pos % 2 == 0 and not any(a <= pos < b for a,b in known):
                    prior = struct.unpack_from("<H", data, pos-2)[0]
                    after = struct.unpack_from("<H", data, pos+len(needle))[0] if pos+len(needle)+2 <= len(data) else -1
                    # No confundir prefijos de palabras con abreviaturas del calendario.
                    alpha = lambda w: 0 <= w <= 0x19 or 0x20 <= w <= 0x39
                    if not alpha(prior) and not alpha(after):
                        hits.append((pos, prior, after))
                pos += 1
            if hits:
                print(f"{s}: {len(hits)} candidatos")
                for off, prior, after in hits[:20]:
                    print(f"  offset 0x{off:06X} | RAM 0x{BASE+off-HEADER:08X} | antes {prior:04X} | despues {after:04X}")



def scan_overlays(bin_path, hdt_path, output_path):
    """Busca candidatos textuales en cinco overlays; no autoriza escrituras."""
    hdt = hm.leer_hdt(hdt_path)
    data = Path(bin_path).read_bytes()
    if len(hdt) <= 26 or any(a > b for a,b in zip(hdt,hdt[1:])) or hdt[-1] > len(data):
        raise ValueError("HDT invalido para esta imagen")
    out = []
    allowed = set(hm.DEC) | {0x53,0x65,0x69,0x6A,0x6B,0x71,0x74,0x76,0x77,0x80,0x8D}
    allowed.update(range(0x4000, 0x4030))
    exact = {"odds", "tickets", "yes", "no", "start", "go", "ready"}
    for block in (11,17,21,23,25):
        start,end=hdt[block],hdt[block+1]
        if (end-start)%2:
            raise ValueError(f"Overlay {block} desalineado")
        words = struct.unpack_from(f"<{(end-start)//2}H",data,start)
        begin = 0
        for i,w in enumerate(words):
            if w == END:
                raw = words[begin:i]
                if 3 <= len(raw) <= 400:
                    text = hm.decodificar(raw)
                    plain = TOKEN.sub(" ",text)
                    letters = sum(c.isalpha() for c in plain)
                    words_en = re.findall(r"[A-Za-z]{2,}",plain)
                    if (letters >= 5 and (" " in plain or "\n" in plain or "?" in plain or "!" in plain) and len(words_en)>=2 and letters/max(1,len(plain))>=0.45) or plain.strip().lower() in exact:
                        off = start + begin*2
                        out.append({"id":f"ov{block:02d}-{begin*2:05X}","bloque":block,"offset":off,"max":len(raw),"text":text})
                begin=i+1
            elif w not in allowed:
                begin=i+1
        print(f"Overlay {block:02d}: {sum(t['bloque']==block for t in out)} candidatos")
    # Permite volver a ejecutar sin destruir la auditoria anterior.
    dest = Path(output_path)
    if dest.exists():
        raise ValueError(f"La salida ya existe: {dest}")
    with dest.open("x",encoding="utf-8") as f:
        json.dump(out,f,indent=2,ensure_ascii=False)
    print(f"Total candidatos: {len(out)}")
    print(f"Informe: {dest}")
    print("Son candidatos, no textos autorizados para insercion.")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)
    v = s.add_parser("validar")
    v.add_argument("indice")
    v.add_argument("traducciones")
    i = s.add_parser("insertar")
    i.add_argument("original")
    i.add_argument("indice")
    i.add_argument("traducciones")
    i.add_argument("salida")
    a = s.add_parser("auditar")
    a.add_argument("original")
    a.add_argument("indice")
    a.add_argument("--a-file")
    a.add_argument("--hdt")
    a.add_argument("--informe", default="textos_minijuegos_candidatos.json")
    args = p.parse_args()
    try:
        if args.cmd == "validar":
            validate(args.indice, args.traducciones)
        elif args.cmd == "insertar":
            insert(args.original, args.indice, args.traducciones, args.salida)
        else:
            audit(args.original, args.indice)
            if bool(args.a_file) != bool(args.hdt):
                raise ValueError("Indica --a-file y --hdt juntos")
            if args.a_file:
                scan_overlays(args.a_file,args.hdt,args.informe)
    except (ValueError, OSError, KeyError, TypeError, struct.error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
