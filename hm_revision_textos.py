#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Revision de texto de la Beta 6 de HM BTN USA (GTrad).

Preserva todos los bytes de la beta excepto los sectores de texto revisados.
No vuelve a reconstruir A_FILE desde cero: conserva fuente y overlays.
Requiere hm_texto.py con la tabla española instalada.
"""
import argparse
import hashlib
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

import hm_texto as hm

TAMANO = 133935104
SLOT = 0x2000
SECTOR = 0x800
TEXTO = 0x1800
CONTROL = re.compile(r"\{[0-9a-fA-F]{4}\}")
HASH_ORIGEN = "d57fc76d6c261995e56d6f458b34e6ba48f2bbb4e4b83de87844d283d11638a1"
REGALOS = re.compile(r"\b(?:dregalo|gregalo)(s?)\b")
INTRO = re.compile(r"(?im)^(?:Lo que|¿?Qu[eé]) hay dentro es(?: un(?:a)?| a)?[ ]*\.{3}[ ]*$")
EXTRAS = {
    "b05_008AA000": ("{0ff3}Rucksack L62", "{0ff3}Mochila L62"),
    "b05_008AC000": ("{0ff3}Rucksask L63", "{0ff3}Mochila L63"),
}
ESPECIFICOS = {
    "b05_00812000": (("Pena azul", "Pluma azul"),
                      ("Dásela a tu prometido", "Dásela a tu pareja")),
    "b05_000C0000": (("Mistral", "Mystrile"),),
    "b05_00890000": (("Mistileno", "Mystrile"),),
    "b05_004C0000": (("Fresa de Poder", "Fruta de Poder"),),
    "b05_0089E000": (("Fresa de poder", "Fruta de poder"),),
}


def exigir(condicion, motivo):
    if not condicion:
        raise ValueError(motivo)


def digest(d):
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def corregir(antes):
    exigir(isinstance(antes, dict) and len(antes) == 5843 and
           digest(antes) == HASH_ORIGEN,
           "No coincide el JSON de la Beta 5/6 esperado")
    nuevo = {}
    conteo = Counter()
    for ident, texto in antes.items():
        v, n = REGALOS.subn(lambda m: "regalo" + m.group(1), texto)
        conteo["regalo"] += n
        v, n = INTRO.subn("Dentro hay...", v)
        conteo["introducciones"] += n
        for old, new in (("una invernadero", "un invernadero"),
                         ("las fideos", "los fideos")):
            conteo["gramatica"] += v.count(old)
            v = v.replace(old, new)
        for old, new in ESPECIFICOS.get(ident, ()):
            exigir(v.count(old) == 1, f"{ident}: no coincide la frase")
            v = v.replace(old, new)
            conteo["terminos"] += 1
        nuevo[ident] = v
    for ident, (old, new) in EXTRAS.items():
        exigir(ident not in nuevo, f"{ident}: ID ya presente")
        nuevo[ident] = new
    exigir(conteo["regalo"] == 59 and conteo["introducciones"] == 179,
           f"Cantidad de sustituciones inesperada: {dict(conteo)}")
    exigir(len(nuevo) == 5845, "Cantidad final inesperada")
    return nuevo, conteo


def ancho(texto):
    total = 0
    pos = 0
    for m in CONTROL.finditer(texto):
        total += len(texto[pos:m.start()])
        codigo = m.group().lower()
        if codigo in ("{400a}", "{400e}", "{400f}"):
            total += 6
        elif codigo == "{0069}":
            total += 1
        pos = m.end()
    return total + len(texto[pos:])


def sector(texto):
    avisos = set()
    w = hm.codificar(texto, sin_acentos=False, avisos=avisos)
    exigir(not avisos, f"Caracteres no soportados: {sorted(avisos)}")
    exigir(len(w) <= 1024 and w[-1] == 0xFFFF and 0xFFFF not in w[:-1],
           "Texto demasiado largo o terminador incorrecto")
    exigir(hm.decodificar(w) == texto, "Texto no reversible")
    return struct.pack("<1024H", *(w + [0]*(1024-len(w))))


def plan(original, base, hdt, antes, nuevo):
    exigir(len(original) == len(base) == TAMANO, "Tamano incorrecto de A_FILE")
    exigir(len(hdt) > 6 and hdt[0] == 0 and
           all(a <= b for a,b in zip(hdt,hdt[1:])) and hdt[-1] <= TAMANO,
           "HDT incorrecto")
    trabajos = []
    for ident, v in nuevo.items():
        if ident in antes and v == antes[ident]:
            continue
        old = antes[ident] if ident in antes else EXTRAS[ident][0]
        exigir(CONTROL.findall(old) == CONTROL.findall(v), f"{ident}: codigos distintos")
        lineas_old, lineas_new = old.split("\n"), v.split("\n")
        exigir(len(lineas_old) == len(lineas_new), f"{ident}: cantidad de lineas distinta")
        exigir(all(ancho(n) <= max(32, ancho(o)) for o,n in zip(lineas_old,lineas_new)),
               f"{ident}: aumento de ancho")
        bloque, relativo = ident.split("_")
        b = int(bloque[1:])
        r = int(relativo, 16)
        exigir(b in range(2, 7) and r % SLOT == 0 and
               hdt[b] + r + SLOT <= hdt[b+1], f"{ident}: offset invalido")
        pos = hdt[b] + r + TEXTO
        esperado = sector(old)
        exigir(base[pos:pos+SECTOR] == esperado, f"{ident}: la beta no coincide")
        if ident not in antes:
            exigir(original[pos:pos+SECTOR] == esperado, f"{ident}: original distinto")
        trabajos.append((pos, ident, sector(v)))
    trabajos.sort()
    exigir(len({pos for pos,_,_ in trabajos}) == len(trabajos), "Sectores duplicados")
    return trabajos


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original")
    p.add_argument("hdt")
    p.add_argument("base")
    p.add_argument("json_anterior")
    p.add_argument("salida_bin")
    p.add_argument("salida_json")
    a = p.parse_args()
    try:
        original = Path(a.original).read_bytes()
        base = Path(a.base).read_bytes()
        antes = json.loads(Path(a.json_anterior).read_text(encoding="utf-8-sig"))
        nuevo, conteo = corregir(antes)
        salida_bin = Path(a.salida_bin)
        salida_json = Path(a.salida_json)
        exigir(salida_bin.resolve() != salida_json.resolve() and
               not salida_bin.exists() and not salida_json.exists(),
               "Las salidas deben ser archivos nuevos")
        trabajos = plan(original, base, hm.leer_hdt(a.hdt), antes, nuevo)
        buffer = bytearray(base)
        for pos, ident, encoded in trabajos:
            buffer[pos:pos+SECTOR] = encoded
            exigir(buffer[pos:pos+SECTOR] == encoded, f"{ident}: escritura incorrecta")
        anterior = 0
        for pos, _, _ in trabajos:
            exigir(buffer[anterior:pos] == base[anterior:pos], "Cambio fuera de los textos")
            anterior = pos + SECTOR
        exigir(buffer[anterior:] == base[anterior:] and len(buffer) == len(base),
               "Cambio fuera de los sectores o de tamano")
        with salida_bin.open("xb") as f:
            f.write(buffer)
        with salida_json.open("x", encoding="utf-8") as f:
            json.dump(nuevo, f, ensure_ascii=False, indent=2)
            f.write("\n")
        exigir(salida_bin.read_bytes() == buffer and
               json.loads(salida_json.read_text(encoding="utf-8")) == nuevo,
               "La relectura no coincide")
        print("Registros totales:", len(nuevo))
        print("Sectores de texto modificados:", len(trabajos))
        print("Errores de regalo corregidos:", conteo["regalo"])
        print("Introducciones unificadas:", conteo["introducciones"])
        print("Otras correcciones:", conteo["gramatica"] + conteo["terminos"])
        print("Textos nuevos:", len(EXTRAS))
        print("Fuente, overlays y otros bytes conservados.")
        print("A_FILE:", salida_bin)
        print("JSON:", salida_json)
    except (OSError, ValueError, struct.error, IndexError, TypeError) as e:
        print("ERROR:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
