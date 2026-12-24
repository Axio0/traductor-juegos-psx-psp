#!/usr/bin/env python3
"""hm_texto - Extrae e inserta el texto de Harvest Moon: Back to Nature (PSX, USA).

Uso (desde la carpeta donde estan los archivos):
  python hm_texto.py verificar A_FILE.BIN A_FILE.HDT
  python hm_texto.py extraer   A_FILE.BIN A_FILE.HDT textos.json
  python hm_texto.py insertar  A_FILE.BIN A_FILE.HDT traducido.json A_FILE_NUEVO.BIN
"""
import argparse, json, re, struct, sys, unicodedata
from pathlib import Path

SECTOR = 0x800            # un sector de datos = 2048 bytes
SLOT = 0x2000             # cada escena ocupa 4 sectores...
TEXT_OFF = 0x1800         # ...y el ultimo (offset 0x1800) es el de texto
WORDS = SECTOR // 2       # 1024 palabras de 16 bits por sector de texto

# ---- tabla de caracteres (cada caracter = 1 palabra de 16 bits) ----
DEC = {}
for i in range(26):
    DEC[i] = chr(65 + i)          # A-Z = 0x00-0x19
    DEC[0x20 + i] = chr(97 + i)   # a-z = 0x20-0x39
for i in range(10):
    DEC[0x40 + i] = str(i)        # 0-9 = 0x40-0x49
DEC.update({
    0x0FFD: " ", 0xFFFE: "\n",
    0x62: "?", 0x63: "!", 0x6C: ".", 0x7F: "...", 0x8C: ",", 0x8E: '"', 0x66: ":",
    0x50: "'t", 0x51: "'s", 0x52: "'l", 0x54: "'m", 0x55: "'r", 0x56: "'v",
})
DEC.update({26: 'Ñ', 28: 'Á', 29: 'É', 58: 'á', 60: 'ñ', 61: '¡', 62: 'é', 63: 'Ü', 74: 'í', 75: 'ó', 76: 'ü', 77: '¿', 78: 'ú', 79: 'Ú', 94: 'Í', 95: 'Ó'})
ENC = {v: k for k, v in DEC.items()}
END = 0xFFFF

def decodificar(words):
    out = []
    for w in words:
        w = int(w)
        if w == END:
            break
        out.append(DEC.get(w, "{%04x}" % w))
    return "".join(out)

def codificar(texto, sin_acentos=True, avisos=None):
    if sin_acentos:
        texto = texto.replace("¿", "").replace("¡", "")
        texto = "".join(c for c in unicodedata.normalize("NFD", texto)
                        if unicodedata.category(c) != "Mn")
    words, i = [], 0
    while i < len(texto):
        m = re.match(r"\{([0-9a-fA-F]{4})\}", texto[i:])
        if m:
            words.append(int(m.group(1), 16)); i += 6; continue
        if texto.startswith("...", i):
            words.append(0x7F); i += 3; continue
        if texto[i] == "'" and i + 1 < len(texto) and ("'" + texto[i + 1]) in ENC:
            words.append(ENC["'" + texto[i + 1]]); i += 2; continue
        if texto[i] in ENC:
            words.append(ENC[texto[i]]); i += 1; continue
        if avisos is not None:
            avisos.add(texto[i])
        i += 1
    words.append(END)
    return words

def leer_hdt(ruta):
    h = Path(ruta).read_bytes()
    return struct.unpack("<%dI" % (len(h) // 4), h)

def _sectores_de_texto_original(bin_data, hdt):
    """Devuelve [(id, offset_absoluto)] de todos los sectores de texto."""
    res = []
    for b in range(len(hdt) - 1):
        ini, fin = hdt[b], hdt[b + 1]
        for off in range(ini, fin - SLOT + 1, SLOT):
            a = off + TEXT_OFF
            w = struct.unpack_from("<%dH" % WORDS, bin_data, a)
            nz = [x for x in w if x]
            if len(nz) < 8 or END not in w:
                continue
            letras = sum(1 for x in nz if 0x20 <= x <= 0x39 or x == 0x0FFD)
            if letras / len(nz) > 0.6 and nz.count(0x0FFD) >= 2:
                res.append(("b%02d_%08X" % (b, off - ini), a))
    return res


def sectores_de_texto(bin_data, hdt):
    """Detecta sectores originales y adicionales autorizados."""
    import hashlib

    res = _sectores_de_texto_original(bin_data, hdt)
    encontrados = dict(res)

    ruta = Path(__file__).resolve().with_name(
        "sectores_adicionales_HM.json"
    )

    if not ruta.exists():
        return res

    adicionales = json.loads(
        ruta.read_text(encoding="utf-8-sig")
    )

    for ident, info in adicionales.items():
        bloque, relativo = ident.split("_")
        b = int(bloque[1:])
        rel = int(relativo, 16)

        inicio = hdt[b] + rel
        offset = inicio + TEXT_OFF

        if rel < 0 or rel % SLOT:
            raise ValueError(f"Sector desalineado: {ident}")

        if inicio + SLOT > hdt[b + 1]:
            raise ValueError(f"Sector fuera del bloque: {ident}")

        if offset != info["offset"]:
            raise ValueError(f"Offset incorrecto: {ident}")

        sector = bin_data[offset:offset + WORDS * 2]

        if hashlib.sha256(sector).hexdigest() != info["sha256"]:
            raise ValueError(
                f"Sector original distinto: {ident}. "
                "Usa A_FILE.BIN original."
            )

        if ident in encontrados:
            if encontrados[ident] != offset:
                raise ValueError(f"ID conflictivo: {ident}")
            continue

        encontrados[ident] = offset

    return sorted(encontrados.items(), key=lambda x: x[1])


def cmd_verificar(a):
    data = Path(a.bin).read_bytes(); hdt = leer_hdt(a.hdt)
    secs = sectores_de_texto(data, hdt); malos = 0
    for id_, off in secs:
        orig = struct.unpack_from("<%dH" % WORDS, data, off)
        fin = orig.index(END) + 1
        nuevo = codificar(decodificar(orig), sin_acentos=False)
        resto_ceros = not any(orig[fin:])
        if list(orig[:fin]) != nuevo or not resto_ceros:
            malos += 1
            if malos <= 5: print("DIFERENCIA en", id_)
    print(f"Sectores de texto: {len(secs)} | con diferencias: {malos}")

def cmd_extraer(a):
    data = Path(a.bin).read_bytes(); hdt = leer_hdt(a.hdt)
    items = []
    for id_, off in sectores_de_texto(data, hdt):
        w = struct.unpack_from("<%dH" % WORDS, data, off)
        items.append({"id": id_, "text": decodificar(w)})
    Path(a.salida).write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(items)} textos extraidos a {a.salida}")

def cmd_insertar(a):
    data = bytearray(Path(a.bin).read_bytes()); hdt = leer_hdt(a.hdt)
    pos = {i: off for i, off in sectores_de_texto(bytes(data), hdt)}
    trad = json.loads(Path(a.traducido).read_text(encoding="utf-8"))
    if isinstance(trad, dict):   # formato exportado por gtrad: {id: traduccion}
        trad = [{"id": k, "text": v} for k, v in trad.items()]
    n = largos = 0; avisos = set()
    for t in trad:
        off = pos.get(t["id"])
        if off is None or not t["text"]:
            continue
        w = codificar(t["text"], sin_acentos=not a.con_acentos, avisos=avisos)
        if len(w) > WORDS:
            largos += 1
            print(f"DEMASIADO LARGO ({len(w)} > {WORDS} palabras): {t['id']}")
            continue
        w += [0] * (WORDS - len(w))
        struct.pack_into("<%dH" % WORDS, data, off, *w); n += 1
    Path(a.nuevo).write_bytes(bytes(data))
    print(f"Insertados: {n} | demasiado largos (omitidos): {largos}")
    if avisos: print("Caracteres no soportados (ignorados):", "".join(sorted(avisos)))
    print("Archivo escrito:", a.nuevo)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="c", required=True)
    v = s.add_parser("verificar"); v.add_argument("bin"); v.add_argument("hdt"); v.set_defaults(f=cmd_verificar)
    e = s.add_parser("extraer"); e.add_argument("bin"); e.add_argument("hdt"); e.add_argument("salida"); e.set_defaults(f=cmd_extraer)
    i = s.add_parser("insertar"); i.add_argument("bin"); i.add_argument("hdt"); i.add_argument("traducido"); i.add_argument("nuevo")
    i.add_argument("--con-acentos", action="store_true", help="no quitar acentos (solo si ya editaste la fuente)")
    i.set_defaults(f=cmd_insertar)
    a = p.parse_args(); a.f(a)
