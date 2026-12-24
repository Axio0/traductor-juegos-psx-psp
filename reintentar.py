#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Reintento automatico de traducciones que fallan la validacion.
#
# Toma las traducciones de GTrad (CSV), prueba cuales no pasan las reglas
# de hm_puente.py y le pide a Ollama que las corrija.
#
# Solo acepta correcciones que pasan la misma validacion.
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
    """Convierte el motivo tecnico en una instruccion para el modelo."""

    if motivo.startswith("El texto necesita"):
        return (
            "La traduccion es demasiado larga para el cuadro de texto ("
            + motivo
            + "). Acortala con palabras mas cortas o una frase mas "
            "breve, sin perder el sentido. Cada linea puede tener como "
            f"maximo {ancho} caracteres y el cuadro admite {lineas} lineas."
        )

    if "marcadores" in motivo.lower():
        return (
            "Los marcadores [HM_CTRL_xxxx] no coinciden con el original. "
            "Deben aparecer todos, iguales, en el mismo orden y sin espacios "
            "dentro de ellos. No los elimines ni los reemplaces por otros "
            "codigos. Copialos exactamente del texto original."
        )

    if "separadores de cuadros" in motivo.lower():
        return (
            "La traduccion modifico o elimino separadores "
            "entre cuadros de dialogo. "
            "Conserva exactamente cada separador "
            "{0ffc}{0ffb}, en la misma cantidad y orden "
            "que aparecen en el texto original. "
            "No reemplaces estos codigos por marcadores "
            "[HM_CTRL_xxxx]. Traduce cada cuadro por separado."
        )

    if "secuencia final de codigos" in motivo.lower():
        return (
            "La secuencia de codigos del juego cambio. "
            "Conserva todos los marcadores y separadores "
            "exactamente en el orden del original."
        )

    if "cantidad de bloques" in motivo.lower():
        return (
            "Cambio la cantidad de cuadros de dialogo. "
            "Conserva todos los separadores {0ffc}{0ffb} "
            "y traduce cada cuadro por separado."
        )

    if motivo.startswith("Caracteres no soportados"):
        return (
            "Usaste caracteres que el juego no puede mostrar ("
            + motivo.split(":", 1)[-1].strip()
            + "). Reescribe la frase sin ellos. No uses guiones, "
            "parentesis, punto y coma, porcentajes ni barras."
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
        "Texto original:\n<<<\n"
        + preparado
        + "\n>>>\n\n"
        "Traduccion anterior (tiene un problema):\n<<<\n"
        + previa
        + "\n>>>\n\n"
        "Problema: "
        + explicar(motivo, ancho, lineas)
        + "\n\n"
        "Reglas:\n"
        f"- Marcadores que deben aparecer, iguales y en orden: {marcadores}\n"
        "- Conserva los separadores {0ffc}{0ffb} en su lugar.\n"
        "- No elimines ni dupliques marcadores.\n"
        "- No conviertas los marcadores en codigos originales.\n"
        "- No inventes codigos de control.\n"
        f"- Cada linea de {ancho} caracteres como maximo; "
        f"hasta {lineas} lineas por cuadro, separadas con saltos de linea.\n"
        "- Escribe solo la traduccion corregida."
        + "\nGlosario aplicable:\n" + obtener_glosario(proyecto, original)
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
        "options": {
            "temperature": temperatura
        }
    }).encode("utf-8")

    peticion = urllib.request.Request(
        url.rstrip("/") + "/api/chat",
        data=cuerpo,
        headers={"Content-Type": "application/json"},
    )

    with urllib.request.urlopen(peticion, timeout=espera) as r:
        datos = json.loads(r.read().decode("utf-8"))

    return limpiar_respuesta(datos["message"]["content"])



def obtener_glosario(proyecto, texto):
    encontrados = []
    for origen, destino in sorted(proyecto.get("_glosario", {}).items(),
                                  key=lambda par: -len(par[0])):
        patron = r"(?<!\w)" + re.escape(origen) + r"(?!\w)"
        if re.search(patron, texto, re.IGNORECASE):
            encontrados.append(f"{origen} = {destino}")
    return "\n".join(encontrados)


def reintento_por_cuadros(proyecto, original, url, modelo, espera, ancho, lineas):
    preparado, mapa = hp.preparar_texto(original)
    bloques, separadores = hp.separar_bloques(preparado)
    contexto = hp.TOK.sub("\n", hp.MARCADOR.sub("", preparado))
    resultado = []
    anteriores = []
    for i, bloque in enumerate(bloques):
        cabecera = re.match(r'^(?:\[HM_CTRL_[0-9]{4,}\])+', bloque)
        prefijo = cabecera.group(0) if cabecera else ""
        cuerpo = bloque[len(prefijo):]
        if not hp.MARCADOR.sub("", cuerpo).strip():
            resultado.append(bloque)
            continue
        marcadores = hp.MARCADOR.findall(cuerpo)
        glosario = obtener_glosario(proyecto, contexto)
        sistema = (str(proyecto.get("contexto", ""))
                   + "\nTraduce al español únicamente el fragmento solicitado. "
                   "Devuelve solo la traducción. No agregues cabeceras ni códigos. "
                   "Respeta el glosario.")
        usuario = (f"Contexto de referencia (no traducir entero):\n{contexto}\n\n"
                   + "Traducciones anteriores:\n" + "\n".join(anteriores)
                   + f"\n\nGlosario:\n{glosario}\n\n"
                   f"Fragmento a traducir ({i+1}/{len(bloques)}):\n{cuerpo}\n\n"
                   f"Marcadores permitidos, en orden: {marcadores}. "
                   f"Máximo {ancho} caracteres por línea y {lineas} líneas. "
                   "Conserva el sentido aunque la frase continúe en otro cuadro. "
                   "No traduzcas el contexto completo.")
        candidato = preguntar(url, modelo, [
            {"role": "system", "content": sistema},
            {"role": "user", "content": usuario}], 0.1, espera)
        recibidos = hp.MARCADOR.findall(candidato)
        if recibidos != marcadores:
            raise ValueError(f"Cuadro {i+1}: marcadores incorrectos. Esperados: {marcadores}. Recibidos: {recibidos}. Respuesta: {candidato!r}")
        if hp.TOK.search(candidato):
            raise ValueError(f"Cuadro {i+1}: códigos no permitidos. Respuesta: {candidato!r}")
        if not hp.MARCADOR.sub("", candidato).strip():
            raise ValueError(f"Cuadro {i+1}: respuesta vacía.")
        resultado.append(prefijo + candidato)
        anteriores.append(hp.MARCADOR.sub("", candidato))
    return "".join(b + (separadores[i] if i < len(separadores) else "")
                   for i, b in enumerate(resultado))


def guardar(ruta, datos):
    with Path(ruta).open("w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def main():
    p = argparse.ArgumentParser(
        description="Reintenta con Ollama las traducciones que fallan."
    )

    p.add_argument(
        "original",
        help="textos.json (originales del juego)"
    )

    p.add_argument(
        "traduccion",
        help="CSV o JSON exportado por GTrad"
    )

    p.add_argument(
        "proyecto",
        help="Carpeta del proyecto GTrad o su proyecto.json"
    )

    p.add_argument("--salida", default="correcciones_auto.json")
    p.add_argument("--pendientes", default="reintentar_pendientes.json")

    p.add_argument(
        "--correcciones",
        nargs="+",
        default=[],
        help="Correcciones manuales (no se reintentan)"
    )

    p.add_argument("--tabla", default="")
    p.add_argument("--modelo", default="")
    p.add_argument("--url", default="http://localhost:11434")
    p.add_argument("--intentos", type=int, default=3)
    p.add_argument("--ancho", type=int, default=32)
    p.add_argument("--lineas", type=int, default=4)

    p.add_argument(
        "--reflujo",
        action="store_true",
        help="Usar el mismo reflujo que hm_puente.py ajustar"
    )

    p.add_argument(
        "--limite",
        type=int,
        default=0,
        help="Reintentar solo los primeros N que fallen"
    )

    p.add_argument(
        "--espera",
        type=int,
        default=300,
        help="Segundos maximos de espera por respuesta"
    )

    args = p.parse_args()

    proyecto = leer_proyecto(args.proyecto)
    ruta_glosario = Path(args.proyecto)
    if not ruta_glosario.is_dir():
        ruta_glosario = ruta_glosario.parent
    ruta_glosario = ruta_glosario / "glosario.json"
    proyecto["_glosario"] = {}
    if ruta_glosario.exists():
        with ruta_glosario.open("r", encoding="utf-8-sig") as f:
            glosario = json.load(f)
        if not isinstance(glosario, dict) or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str)
            for k, v in glosario.items()
        ):
            p.error("glosario.json debe contener un objeto con términos y traducciones de texto")
        proyecto["_glosario"] = glosario
    print(f"Glosario cargado: {len(proyecto['_glosario'])} términos")
    modelo = args.modelo or proyecto.get("modelo", "")

    if not modelo:
        print(
            "ERROR: falta el modelo (--modelo o proyecto.json).",
            file=sys.stderr
        )
        sys.exit(1)

    with Path(args.original).open("r", encoding="utf-8-sig") as f:
        originales = json.load(f)

    traducciones = hp.leer_traducciones(args.traduccion)

    # Conserva las correcciones automaticas anteriores.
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

        # Si no se tradujo todavia, no se reintenta.
        preparado, _ = hp.preparar_texto(original)

        if traducciones[ident].strip() in (preparado.strip(), hp.preparar_texto(original, legado=True)[0].strip()):
            continue

        try:
            hp.reconstruir(
                original,
                traducciones[ident],
                validos,
                args.ancho,
                args.lineas,
                args.reflujo
            )

        except Exception as error:
            fallan.append((
                ident,
                original,
                traducciones[ident],
                str(error)
            ))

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
            mensajes = armar_mensajes(
                proyecto,
                original,
                actual,
                motivo,
                args.ancho,
                args.lineas
            )

            # Un poco mas de variedad en cada intento.
            temperatura = min(0.2 + 0.2 * (intento - 1), 0.8)

            try:
                candidata = preguntar(
                    args.url,
                    modelo,
                    mensajes,
                    temperatura,
                    args.espera
                )

            except (
                urllib.error.URLError,
                ConnectionError,
                TimeoutError
            ) as e:
                print()
                print(
                    "ERROR: no se pudo hablar con Ollama en "
                    f"{args.url} ({e})."
                )
                print(
                    "Abri Ollama y comprueba que el modelo "
                    f"'{modelo}' este disponible."
                )

                guardar(args.salida, nuevas)
                sys.exit(1)

            try:
                hp.reconstruir(
                    original,
                    candidata,
                    validos,
                    args.ancho,
                    args.lineas,
                    args.reflujo
                )

            except Exception as error:
                actual = candidata or actual
                motivo = str(error)
                continue

            nuevas[ident] = candidata
            guardar(args.salida, nuevas)

            arregladas += 1
            resuelto = True

            print(
                f"[{n}/{len(fallan)}] {ident}: corregido "
                f"(intento {intento})"
            )

            break

        if not resuelto:
            try:
                candidata = reintento_por_cuadros(proyecto, original, args.url, modelo, args.espera, args.ancho, args.lineas)
                hp.reconstruir(original, candidata, validos, args.ancho, args.lineas, args.reflujo)
            except (ValueError, urllib.error.URLError, ConnectionError, TimeoutError) as error:
                motivo = str(error)
            else:
                nuevas[ident] = candidata
                guardar(args.salida, nuevas)
                arregladas += 1
                resuelto = True
                print(f"[{n}/{len(fallan)}] {ident}: corregido por cuadros")

        if not resuelto:
            pendientes.append({
                "id": ident,
                "original": original,
                "ultima_traduccion": actual,
                "motivo": motivo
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