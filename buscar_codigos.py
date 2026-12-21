import json
import re

with open("textos.json", encoding="utf-8") as f:
    datos = json.load(f)

patron_prefijo = re.compile(r"^(?:\{[0-9a-fA-F]{4}\})+")
patron_codigo = re.compile(r"\{[0-9a-fA-F]{4}\}")

encontrados = 0

for entrada in datos:
    texto = entrada["text"]
    prefijo = patron_prefijo.match(texto)
    cuerpo = texto[prefijo.end():] if prefijo else texto

    if patron_codigo.search(cuerpo):
        print(entrada["id"], repr(texto))
        encontrados += 1
        if encontrados == 5:
            break

if encontrados == 0:
    print("No se encontraron códigos internos.")
