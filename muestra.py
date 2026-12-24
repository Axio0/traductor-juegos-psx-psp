#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Arma muestra.txt con original y traduccion lado a lado, para revisar la
# calidad a ojo. Solo muestra los textos que de verdad estan traducidos.
#
# Uso:
#   python muestra.py textos.json traducciones_HM_completo.csv 15

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hm_puente as hp  # noqa: E402
import json  # noqa: E402


def main():
    if len(sys.argv) < 3:
        print("Uso: python muestra.py textos.json traducciones.csv [cantidad]")
        sys.exit(1)

    cantidad = int(sys.argv[3]) if len(sys.argv) > 3 else 15

    with open(sys.argv[1], "r", encoding="utf-8-sig") as f:
        originales = json.load(f)

    traducciones = hp.leer_traducciones(sys.argv[2])
    bloques = []

    for item in originales:
        ident = str(item.get("id", ""))
        original = str(item.get("text", ""))

        if ident not in traducciones:
            continue

        preparado, _ = hp.preparar_texto(original)
        traducido = traducciones[ident]

        # Si es igual al original, todavia no se tradujo.
        if traducido.strip() == preparado.strip():
            continue

        limpio = hp.MARCADOR.sub("", preparado)
        limpio_t = hp.MARCADOR.sub("", traducido)
        bloques.append(
            f"[{ident}]\nINGLES:\n{limpio}\n\nESPANOL:\n{limpio_t}\n"
        )

        if len(bloques) >= cantidad:
            break

    salida = Path("muestra.txt")
    salida.write_text(("\n" + "-" * 50 + "\n\n").join(bloques),
                      encoding="utf-8")
    print(f"Textos traducidos encontrados en la muestra: {len(bloques)}")
    print(f"Abri el archivo: {salida.resolve()}")


if __name__ == "__main__":
    main()
