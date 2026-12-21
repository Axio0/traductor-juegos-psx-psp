#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Una tanda completa de traduccion, en un solo comando:
#   1. traduce N textos pendientes con GTrad (Ollama)
#   2. exporta todo lo traducido hasta ahora a CSV
#   3. reintenta con el modelo los textos que fallan la validacion
#   4. ajusta y genera el JSON final listo para insertar en el juego
#
# Uso (desde la carpeta de trabajo):
#   python tanda.py 50
#   python tanda.py 200 --proyecto HM_completo
#
# Se puede repetir las veces que haga falta: cada tanda sigue donde quedo la
# anterior. Con 0 no traduce nada y solo vuelve a procesar lo que ya hay
# (util despues de agregar correcciones manuales).

import argparse
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def correr(titulo, comando):
    print()
    print("=" * 60)
    print(titulo)
    print("=" * 60)
    sys.stdout.flush()

    resultado = subprocess.run([sys.executable] + comando)

    if resultado.returncode != 0:
        print()
        print(f"ERROR en el paso: {titulo}")
        print("La tanda se detuvo. Corregi el problema y volve a correr el "
              "mismo comando; las correcciones ya hechas se conservan.")
        sys.exit(resultado.returncode)


def main():
    p = argparse.ArgumentParser(description="Una tanda completa de traduccion.")
    p.add_argument("cantidad", type=int, nargs="?", default=50,
                   help="cuantos textos pendientes traducir (por defecto 50)")
    p.add_argument("--proyecto", default="HM_completo")
    p.add_argument("--textos", default="textos.json")
    p.add_argument("--ancho", type=int, default=32)
    p.add_argument("--lineas", type=int, default=8)
    p.add_argument("--tabla", default="caracteres_validos.txt")
    p.add_argument("--sin-reintento", action="store_true",
                   help="saltear el reintento automatico con el modelo")
    a = p.parse_args()

    csv_ = f"traducciones_{a.proyecto}.csv"
    auto = f"correcciones_auto_{a.proyecto}.json"
    pendientes = f"pendientes_{a.proyecto}.json"
    manual = f"correcciones_manual_{a.proyecto}.json"
    final = f"final_{a.proyecto}.json"

    gtrad = str(AQUI / "gtrad.py")
    puente = str(AQUI / "hm_puente.py")
    reintentar = str(AQUI / "reintentar.py")

    hay_manual = Path(manual).exists()

    if a.cantidad > 0:
        correr(f"1/4  Traduciendo {a.cantidad} textos",
               [gtrad, "traducir", a.proyecto, "--limite", str(a.cantidad)])
    else:
        print("1/4  Traduccion salteada (cantidad 0)")

    correr("2/4  Exportando traducciones",
           [gtrad, "exportar", a.proyecto, csv_, "--formato", "csv"])

    if a.sin_reintento:
        print("3/4  Reintento automatico salteado")
    else:
        cmd = [reintentar, a.textos, csv_, str(Path("proyectos") / a.proyecto),
               "--salida", auto, "--pendientes", pendientes,
               "--ancho", str(a.ancho), "--lineas", str(a.lineas),
               "--tabla", a.tabla, "--reflujo"]
        if hay_manual:
            cmd += ["--correcciones", manual]
        correr("3/4  Corrigiendo con el modelo los textos que fallan", cmd)

    correcciones = [c for c in (auto, manual) if Path(c).exists()]
    cmd = [puente, "ajustar", a.textos, csv_, final,
           "--ancho", str(a.ancho), "--lineas", str(a.lineas),
           "--tabla", a.tabla, "--reflujo"]
    if correcciones:
        cmd += ["--correcciones"] + correcciones
    correr("4/4  Ajustando para el juego", cmd)

    revisar = final.replace(".json", "_revisar.json")
    print()
    print("Listo. Archivos:")
    print(f"  Para insertar en el juego:  {final}")
    print(f"  Textos que necesitan ojos:  {revisar}")
    print(f"  Pendientes del reintento:   {pendientes}")


if __name__ == "__main__":
    main()
