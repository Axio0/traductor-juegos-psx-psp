#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Reintento automatico de traducciones que fallan la validacion.
#
# Toma las traducciones de GTrad (CSV), prueba cuales no pasan las reglas de
# hm_puente.py (marcadores, ancho, lineas, caracteres) y le pide a Ollama que
# las corrija diciendole exactamente que fallo. Solo acepta una correccion si
# pasa la misma validacion. El resultado es un JSON {id: traduccion} que se
# usa con:  hm_puente.py ajustar ... --correcciones correcciones_auto.json
#
# Uso:
#   python reintentar.py textos.json traducciones.csv proyectos\NOMBRE

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hm_puente as hp  # noqa: E402

THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
FENCE = re.compile(r"^```[a-zA-Z]*\n?|\n?```$")


def leer_proyecto(ruta):
    ruta = Path(ruta)
    if ruta.is_dir():
        ruta = ruta / "proyecto.json"
    with ruta.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def explicar(motivo, ancho, lineas):
    """Convierte el motivo tecnico en una instruccion clara para el modelo."""
    if motivo.startswith("El texto necesita"):
        return (
            "La traduccion es demasiado larga para el cuadro de texto ("
            + motivo + "). Acortala con palabras mas cortas o una frase mas "
            "breve, sin perder el sentido. Cada linea puede tener como "
            f"maximo {ancho} caracteres y el cuadro admite {lineas} lineas."
        )
    if "marcadores" in motivo.lower():
        return (
            "Los marcadores [HM_CTRL_xxxx] no coinciden con el original. "
            "Deben aparecer todos, iguales, en el mismo orden y sin espacios "
            "dentro de ellos."
        )
    if motivo.startswith("Caracteres no soportados"):
        return (
            "Usaste caracteres que el juego no puede mostrar ("
            + motivo.split(":", 1)[-1].strip() + "). Reescribe la frase "
            "sin ellos. No uses guiones, parentesis, punto y coma, "
            "porcentajes ni barras."
        )
    return motivo


def armar_mensajes(proyecto, original, previa, motivo, ancho, lineas):
    preparado, mapa = hp.preparar_texto(original)
    marcadores = ", ".join(sorted(mapa.keys()))

    sistema = (
        str(proyecto.get("contexto", "")).strip()
        + "\n\nAhora eres un corrector de traducciones de videojuegos. "
        "Corriges UNA traduccion que no cumplio las reglas tecnicas. "
        "Responde UNICAMENTE con la traduccion corregida, sin explicaciones, "
        "sin comillas alrededor y sin bloques de codigo."
    )

    usuario = (
        "Texto original:\n<<<\n" + preparado + "\n>>>\n\n"
        "Traduccion anterior (tiene un problema):\n<<<\n" + previa
        + "\n>>>\n\n"
        "Problema: " + explicar(motivo, ancho, lineas) + "\n\n"
        "Reglas:\n"
        f"- Marcadores que deben aparecer, iguales y en orden: {marcadores}\n"
        "- Conserva los separadores {0ffc}{0ffb} en su lugar.\n"
        f"- Cada linea de {ancho} caracteres como maximo; "
        f"hasta {lineas} lineas por cuadro, separadas con saltos de linea.\n"
        "- Escribe solo la traduccion corregida."
    )

    return [
        {"role": "system", "content": sistema},
        {"role": "user", "content": usuario},
    ]


def limpiar_respuesta(texto):
    texto = THINK.sub("", texto)
    texto = texto.replace("\r\n", "\n").strip()
    texto = FENCE.sub("", texto).strip()
    return texto


def preguntar(url, modelo, mensajes, temperatura, espera):
    cuerpo = json.dumps({
        "model": modelo,
        "messages": mensajes,
        "stream": False,
        "think": False,
        "options": {"temperature": temperatura},
    }).encode("utf-8")

    peticion = urllib.request.Request(
        url.rstrip("/") + "/api/chat",
        data=cuerpo,
        headers={"Content-Type": "application/json"},
    )

    with urllib.request.urlopen(peticion, timeout=espera) as r:
        datos = json.loads(r.read().decode("utf-8"))

    return limpiar_respuesta(datos["message"]["content"])


def guardar(ruta, datos):
    with Path(ruta).open("w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def main():
    p = argparse.ArgumentParser(
        description="Reintenta con Ollama las traducciones que fallan."
    )
    p.add_argument("original", help="textos.json (originales del juego)")
    p.add_argument("traduccion", help="CSV o JSON exportado por GTrad")
    p.add_argument("proyecto", help="carpeta del proyecto GTrad o su "
                                    "proyecto.json")
    p.add_argument("--salida", default="correcciones_auto.json")
    p.add_argument("--pendientes", default="reintentar_pendientes.json")
    p.add_argument("--correcciones", nargs="+", default=[],
                   help="correcciones manuales (no se reintentan)")
    p.add_argument("--tabla", default="")
    p.add_argument("--modelo", default="")
    p.add_argument("--url", default="http://localhost:11434")
    p.add_argument("--intentos", type=int, default=3)
    p.add_argument("--ancho", type=int, default=32)
    p.add_argument("--lineas", type=int, default=4)
    p.add_argument("--reflujo", action="store_true",
                   help="usar el mismo reflujo que hm_puente.py ajustar")
    p.add_argument("--limite", type=int, default=0,
                   help="reintentar solo los primeros N que fallen")
    p.add_argument("--espera", type=int, default=300,
                   help="segundos maximos de espera por respuesta")
    args = p.parse_args()

    proyecto = leer_proyecto(args.proyecto)
    modelo = args.modelo or proyecto.get("modelo", "")
    if not modelo:
        print("ERROR: falta el modelo (--modelo o proyecto.json).",
              file=sys.stderr)
        sys.exit(1)

    with Path(args.original).open("r", encoding="utf-8-sig") as f:
        originales = json.load(f)

    traducciones = hp.leer_traducciones(args.traduccion)

    # Lo que ya se corrigio en corridas anteriores se conserva.
    previas = {}
    if Path(args.salida).exists():
        previas = hp.leer_traducciones(args.salida)
        traducciones.update(previas)

    # Las correcciones manuales ganan siempre.
    for ruta in args.correcciones:
        traducciones.update(hp.leer_traducciones(ruta))

    validos = hp.cargar_tabla(args.tabla)
    nuevas = dict(previas)
    pendientes = []

    # 1) Buscar cuales fallan.
    fallan = []
    for item in originales:
        ident = str(item.get("id", ""))
        original = str(item.get("text", ""))

        if ident not in traducciones:
            continue

        # Sin traducir todavia (igual al original): no hay nada que corregir.
        preparado, _ = hp.preparar_texto(original)
        if traducciones[ident].strip() == preparado.strip():
            continue

        try:
            hp.reconstruir(original, traducciones[ident], validos,
                           args.ancho, args.lineas, args.reflujo)
        except Exception as error:
            fallan.append((ident, original, traducciones[ident], str(error)))

    print(f"Traducciones revisadas: {len(traducciones)}")
    print(f"Con problemas: {len(fallan)}")

    if args.limite:
        fallan = fallan[:args.limite]

    # 2) Reintentar cada una.
    arregladas = 0

    for n, (ident, original, previa, motivo) in enumerate(fallan, 1):
        actual = previa
        resuelto = False

        for intento in range(1, args.intentos + 1):
            mensajes = armar_mensajes(proyecto, original, actual, motivo,
                                      args.ancho, args.lineas)
            # Un poco mas de variedad en cada intento.
            temperatura = min(0.2 + 0.2 * (intento - 1), 0.8)

            try:
                candidata = preguntar(args.url, modelo, mensajes,
                                      temperatura, args.espera)
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                print()
                print("ERROR: no se pudo hablar con Ollama en "
                      f"{args.url} ({e}).")
                print("Abri Ollama y comprueba que el modelo "
                      f"'{modelo}' este disponible.")
                guardar(args.salida, nuevas)
                sys.exit(1)

            try:
                hp.reconstruir(original, candidata, validos,
                               args.ancho, args.lineas, args.reflujo)
            except Exception as error:
                actual = candidata or actual
                motivo = str(error)
                continue

            nuevas[ident] = candidata
            guardar(args.salida, nuevas)
            arregladas += 1
            resuelto = True
            print(f"[{n}/{len(fallan)}] {ident}: corregido "
                  f"(intento {intento})")
            break

        if not resuelto:
            pendientes.append({
                "id": ident,
                "original": original,
                "ultima_traduccion": actual,
                "motivo": motivo,
            })
            print(f"[{n}/{len(fallan)}] {ident}: sigue con problemas")

    guardar(args.salida, nuevas)
    guardar(args.pendientes, pendientes)

    print()
    print("===== RESULTADO =====")
    print(f"Corregidos automaticamente: {arregladas}")
    print(f"Siguen con problemas:       {len(pendientes)}")
    print(f"Correcciones guardadas en:  {args.salida}")
    print(f"Pendientes para revisar:    {args.pendientes}")


if __name__ == "__main__":
    main()
