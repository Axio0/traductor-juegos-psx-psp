#!/usr/bin/env python3
"""gtrad - Traductor de textos de videojuegos con Ollama."""

import argparse
import csv
import json
import os
import re
import sys
import requests
from pathlib import Path

OLLAMA = "http://localhost:11434/api/chat"

# Códigos de control, variables, marcadores y saltos literales.
CODIGOS = re.compile(
    r"(\{[^}]*\}|<[^>]*>|\[[^\]]*\]|%\w|\\n)"
)

CAMPOS = ["id", "original", "max", "traduccion", "estado"]
BASE = Path("proyectos")


def ruta(nombre):
    return BASE / nombre


def cfg_de(p):
    archivo = p / "proyecto.json"
    if not archivo.exists():
        sys.exit(f"No existe el proyecto: {archivo}")
    return json.loads(archivo.read_text(encoding="utf-8"))


def leer(p):
    archivo = p / "textos.csv"
    if not archivo.exists():
        sys.exit(f"No existe el archivo: {archivo}")

    with archivo.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def guardar(p, filas):
    p.mkdir(parents=True, exist_ok=True)

    # Escritura atomica: una interrupcion no deja el CSV a medio escribir.
    destino = p / "textos.csv"
    temporal = p / "textos.csv.tmp"
    with temporal.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)
    os.replace(temporal, destino)


def glosario(p):
    g = {}

    for archivo in (
        Path("glosario_comun.json"),
        p / "glosario.json"
    ):
        if archivo.exists():
            contenido = json.loads(
                archivo.read_text(encoding="utf-8")
            )
            if not isinstance(contenido, dict):
                sys.exit(f"El glosario no es un objeto JSON: {archivo}")
            g.update(contenido)

    return g


def validar_codigos(original, traduccion):
    """Comprueba que todos los códigos estén presentes y en el mismo orden."""
    return CODIGOS.findall(original) == CODIGOS.findall(traduccion)


# ------------------------------------------------------------------
# NUEVO PROYECTO
# ------------------------------------------------------------------

def nuevo(a):
    p = ruta(a.proyecto)
    p.mkdir(parents=True, exist_ok=True)

    cfg = {
        "juego": a.proyecto,
        "origen": "inglés",
        "destino": "español neutro",
        "modelo": "qwen3.5:9b",
        "textos_por_solicitud": 1,
        "contexto": (
            "Describí acá el juego, el tono y los personajes."
        )
    }

    archivo_cfg = p / "proyecto.json"

    if not archivo_cfg.exists():
        archivo_cfg.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    archivo_glosario = p / "glosario.json"

    if not archivo_glosario.exists():
        archivo_glosario.write_text(
            "{}",
            encoding="utf-8"
        )

    archivo_csv = p / "textos.csv"

    if not archivo_csv.exists():
        guardar(p, [])

    print(f"Proyecto creado en: {p}")
    print("Editá proyecto.json para configurar el contexto.")


# ------------------------------------------------------------------
# IMPORTAR
# ------------------------------------------------------------------

def importar(a):
    p = ruta(a.proyecto)
    src = Path(a.archivo)

    if not (p / "proyecto.json").exists():
        sys.exit(f"No existe el proyecto: {p}")

    if not src.exists():
        sys.exit(f"No existe el archivo de entrada: {src}")

    ext = src.suffix.lower()

    if ext == ".txt":
        nuevas = [
            {
                "id": str(i + 1),
                "original": linea.rstrip("\n"),
                "max": ""
            }
            for i, linea in enumerate(
                src.read_text(encoding="utf-8").splitlines()
            )
        ]

    elif ext == ".json":
        d = json.loads(src.read_text(encoding="utf-8"))

        if isinstance(d, dict):
            nuevas = [
                {
                    "id": str(k),
                    "original": str(v),
                    "max": ""
                }
                for k, v in d.items()
            ]

        elif isinstance(d, list):
            nuevas = [
                {
                    "id": str(x["id"]),
                    "original": str(
                        x.get("original", x.get("text", ""))
                    ),
                    "max": str(x.get("max", ""))
                }
                for x in d
            ]

        else:
            sys.exit("El JSON debe contener una lista o un objeto.")

    elif ext == ".csv":
        with src.open(
            encoding="utf-8-sig", newline=""
        ) as f:
            nuevas = [
                {
                    "id": str(r["id"]),
                    "original": str(r["original"]),
                    "max": str(r.get("max", ""))
                }
                for r in csv.DictReader(f)
            ]

    else:
        sys.exit("Formato no soportado. Usá .txt, .json o .csv.")

    ids = [x["id"] for x in nuevas]

    if len(ids) != len(set(ids)):
        sys.exit("El archivo contiene IDs duplicados.")

    previas = {
        r["id"]: r
        for r in leer(p)
    }

    for n in nuevas:
        anterior = previas.get(n["id"])

        if anterior and anterior["original"] == n["original"]:
            n["traduccion"] = anterior.get("traduccion", "")
            n["estado"] = anterior.get("estado", "")
        else:
            n["traduccion"] = ""
            n["estado"] = ""

    guardar(p, nuevas)

    print(f"{len(nuevas)} entradas importadas.")


# ------------------------------------------------------------------
# OLLAMA
# ------------------------------------------------------------------

def pedir(cfg, system, prompt, modelo):
    try:
        r = requests.post(
            OLLAMA,
            json={
                "model": modelo,
                "stream": False,
                "think": False,
                "options": {
                    "temperature": 0.2,
                    "num_ctx": 8192
                },
                "messages": [
                    {
                        "role": "system",
                        "content": system
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            },
            timeout=300
        )

        r.raise_for_status()
        datos = r.json()

        if "error" in datos:
            raise RuntimeError(datos["error"])

        contenido = datos.get("message", {}).get("content")

        if not isinstance(contenido, str):
            raise RuntimeError("Ollama no devolvió texto.")

        return contenido.strip()

    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            "No se pudo conectar con Ollama. "
            "Comprobá que esté iniciado."
        )

    except requests.exceptions.Timeout:
        raise RuntimeError("Ollama agotó el tiempo de espera.")

    except requests.exceptions.HTTPError as e:
        raise RuntimeError(f"Error HTTP de Ollama: {e}")

    except ValueError:
        raise RuntimeError("Ollama devolvió una respuesta JSON inválida.")


# ------------------------------------------------------------------
# TRADUCIR
# ------------------------------------------------------------------

def terminos_glosario(gl, texto):
    # Conserva la compatibilidad con idiomas sin separacion por espacios.
    return {k: v for k, v in gl.items() if k.lower() in texto.lower()}


def problema_traduccion(src, out, maximo):
    if not isinstance(out, str) or not out.strip():
        return "La respuesta esta vacia."
    if not validar_codigos(src, out):
        return "Se alteraron, perdieron o duplicaron codigos. Copialos exactamente."
    if maximo and len(out) > maximo:
        return f"La traduccion tiene {len(out)} caracteres; maximo {maximo}."
    return ""


def leer_respuesta_grupo(texto):
    """Acepta un objeto JSON id -> traduccion, sin claves duplicadas."""
    texto = texto.strip()
    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?[ \t]*\r?\n", "", texto, flags=re.I)
        texto = re.sub(r"\r?\n```[ \t]*$", "", texto).strip()

    def sin_duplicados(pares):
        resultado = {}
        for clave, valor in pares:
            if clave in resultado:
                raise ValueError(f"ID duplicado: {clave}")
            resultado[clave] = valor
        return resultado

    datos = json.loads(texto, object_pairs_hook=sin_duplicados)
    if not isinstance(datos, dict):
        raise ValueError("La respuesta agrupada no es un objeto JSON.")
    return datos


def traducir(a):
    p = ruta(a.proyecto)
    cfg = cfg_de(p)
    gl = glosario(p)
    modelo = a.modelo or cfg["modelo"]
    cantidad = a.textos_por_solicitud
    if cantidad is None:
        cantidad = cfg.get("textos_por_solicitud", 1)
    if type(cantidad) is not int or not 1 <= cantidad <= 20:
        sys.exit("textos_por_solicitud debe ser un entero entre 1 y 20.")
    if a.limite is not None and a.limite < 0:
        sys.exit("--limite no puede ser negativo.")

    reglas = (
        "Sos traductor profesional de videojuegos. "
        f"Juego: {cfg['juego']}. "
        f"Traduci del {cfg['origen']} al {cfg['destino']}. "
        f"{cfg['contexto']} "
        "Conserva exactamente todos los codigos, etiquetas y marcadores "
        "entre llaves, corchetes o signos angulares. No los traduzcas, "
        "elimines, dupliques ni cambies de orden. "
        "Los marcadores [HM_CTRL_XXXX] son elementos protegidos del juego."
    )
    system_individual = reglas + " Devolve solamente la traduccion, sin explicaciones ni envoltorios."
    system_grupo = reglas + (
        " Traduce varios textos independientes. Entrega exclusivamente un "
        "objeto JSON valido con cada ID exacto como clave y su traduccion "
        "como valor de texto. Escapa las comillas y los saltos de linea "
        "segun JSON. No agregues ids, explicaciones ni bloques de codigo."
    )

    filas = leer(p)
    originales_hm = {}
    if cfg.get("originales_hm"):
        import hm_puente as hp
        originales_hm = {str(x["id"]): x["text"] for x in json.loads(
            Path(cfg["originales_hm"]).read_text(encoding="utf-8-sig"))}

    # No se cambia la columna original ni la numeracion de sus marcadores.
    # La interpretacion de {0053} solo se realiza en memoria, al traducir.
    def fuente(r):
        src = r["original"]
        if r["id"] in originales_hm:
            bruto = originales_hm[r["id"]]
            if src == hp.preparar_texto(bruto, legado=True)[0]:
                return hp.preparar_texto(bruto)[0]
        return src

    fuentes = [fuente(r) for r in filas]
    memoria = {}
    for i, r in enumerate(filas):
        if r["estado"] in ("ok", "manual"):
            t = r["traduccion"]
            if not problema_traduccion(fuentes[i], t, None):
                # Las correcciones manuales tienen prioridad.
                if fuentes[i] not in memoria or r["estado"] == "manual":
                    memoria[fuentes[i]] = t

    indices = [i for i, r in enumerate(filas)
               if r["estado"] != "manual"
               and (a.todo or r["estado"] != "ok")]
    if a.limite is not None:
        indices = indices[:a.limite]

    hechas = reutilizadas = peticiones = grupos = fallback = 0
    print(f"Modelo: {modelo} | Textos por solicitud: {cantidad}", flush=True)

    def maximo(i):
        m = str(filas[i].get("max", ""))
        return int(m) if m.isdigit() else None

    def guardar_resultado(i, texto, ok):
        nonlocal hechas
        r = filas[i]
        r.update(traduccion=texto, estado="ok" if ok else "revisar")
        if ok:
            memoria[fuentes[i]] = texto
        hechas += 1
        # Guardamos tambien cada resultado del fallback.
        print(f"[{r['id']}] {'OK' if ok else 'REVISAR'} {fuentes[i]} -> {texto}", flush=True)

    def pedir_contado(system, prompt):
        nonlocal peticiones
        peticiones += 1
        return pedir(cfg, system, prompt, modelo)

    def traducir_individual(i):
        src = fuentes[i]
        gls = terminos_glosario(gl, src)
        prev = fuentes[max(0, i - 2):i]
        base = (
            ("Glosario obligatorio: " + json.dumps(gls, ensure_ascii=False) + "\n" if gls else "")
            + ("Lineas anteriores (solo contexto): " + " | ".join(prev) + "\n" if prev else "")
            + f"Traduci este texto:\n{src}"
        )
        prompt = base
        out = ""
        for _ in range(3):
            out = pedir_contado(system_individual, prompt)
            error = problema_traduccion(src, out, maximo(i))
            if not error:
                return out, True
            prompt = base + f"\nProblema: {error}\nTu intento anterior:\n{out}"
        return out, False

    def prompt_grupo(grupo):
        entradas = [
            {"id": filas[i]["id"], "original": fuentes[i],
             **({"max": maximo(i)} if maximo(i) else {})}
            for i in grupo
        ]
        gls = terminos_glosario(gl, "\n".join(fuentes[i] for i in grupo))
        datos = {"glosario": gls, "textos": entradas}
        return (
            "Traduce cada entrada manteniendo su ID y sus marcadores. "
            "Usa los otros textos unicamente como contexto. "
            "El campo max, cuando exista, limita los caracteres de salida. "
            "Responde con un objeto JSON id -> traduccion.\n"
            + json.dumps(datos, ensure_ascii=False)
        )

    def procesar_grupo(grupo):
        nonlocal grupos, fallback, reutilizadas
        # Reutilizar traducciones ya guardadas cuando pasan las validaciones.
        pendientes = []
        for i in grupo:
            src = fuentes[i]
            if not src.strip():
                guardar_resultado(i, src, True)
            elif not a.todo and src in memoria and not problema_traduccion(src, memoria[src], maximo(i)):
                guardar_resultado(i, memoria[src], True)
                reutilizadas += 1
            else:
                pendientes.append(i)
        if not pendientes:
            guardar(p, filas)
            return

        faltantes = pendientes
        if len(pendientes) > 1:
            grupos += 1
            print(f"Grupo {grupos}: {len(pendientes)} textos", flush=True)
            respuesta = pedir_contado(system_grupo, prompt_grupo(pendientes))
            try:
                recibidos = leer_respuesta_grupo(respuesta)
            except ValueError as e:
                print(f"JSON agrupado invalido: {e}. Reintento individual.", flush=True)
                recibidos = {}
            faltantes = []
            for i in pendientes:
                candidato = recibidos.get(filas[i]["id"])
                error = problema_traduccion(fuentes[i], candidato, maximo(i))
                if error:
                    print(f"[{filas[i]['id']}] Grupo rechazado: {error}", flush=True)
                    faltantes.append(i)
                else:
                    guardar_resultado(i, candidato.strip(), True)
            guardar(p, filas)
            fallback += len(faltantes)

        for i in faltantes:
            src = fuentes[i]
            if not a.todo and src in memoria and not problema_traduccion(src, memoria[src], maximo(i)):
                guardar_resultado(i, memoria[src], True)
                reutilizadas += 1
            else:
                out, ok = traducir_individual(i)
                guardar_resultado(i, out, ok)
            guardar(p, filas)

    grupo = []
    try:
        for i in indices:
            candidato = grupo + [i]
            # Limite conservador por caracteres (no es un contador de tokens).
            # Evita grupos largos con contexto 4096; un texto largo va solo.
            costo = len(system_grupo) + len(prompt_grupo(candidato)) + sum(
                len(fuentes[j]) + len(filas[j]["id"]) + 24 for j in candidato)
            if grupo and (len(candidato) > cantidad or costo > 9600):
                procesar_grupo(grupo)
                grupo = []
            grupo.append(i)
        if grupo:
            procesar_grupo(grupo)
    except RuntimeError as e:
        guardar(p, filas)
        sys.exit(f"ERROR: {e}. Se conserva el avance guardado; volve a ejecutar la tanda.")

    guardar(p, filas)
    print(f"\nProceso terminado. Textos procesados: {hechas}")
    print(f"Solicitudes a Ollama: {peticiones} | Grupos: {grupos} | Reintentos individuales: {fallback} | Reutilizados: {reutilizadas}")


# ------------------------------------------------------------------
# ESTADO
# ------------------------------------------------------------------

def estado(a):
    filas = leer(ruta(a.proyecto))
    c = {}

    for r in filas:
        estado_actual = r["estado"] or "pendiente"
        c[estado_actual] = c.get(estado_actual, 0) + 1

    print(
        f"Total {len(filas)} | "
        + " | ".join(
            f"{k}: {v}"
            for k, v in c.items()
        )
    )


# ------------------------------------------------------------------
# REVISAR
# ------------------------------------------------------------------

def revisar(a):
    for r in leer(ruta(a.proyecto)):
        if r["estado"] == "revisar":
            print(
                f"[{r['id']}] (max {r['max'] or '-'})\n"
                f"  EN: {r['original']}\n"
                f"  ES: {r['traduccion']}\n"
            )

    print(
        "Corregí textos.csv y colocá estado = manual "
        "para conservar las correcciones."
    )


# ------------------------------------------------------------------
# EXPORTAR
# ------------------------------------------------------------------

def exportar(a):
    filas = leer(ruta(a.proyecto))

    sal = {
        r["id"]: (
            r["traduccion"]
            if r["traduccion"].strip()
            else r["original"]
        )
        for r in filas
    }

    dest = Path(a.salida)

    if a.formato == "json":
        dest.write_text(
            json.dumps(sal, ensure_ascii=False, indent=1),
            encoding="utf-8"
        )

    elif a.formato == "txt":
        dest.write_text(
            "\n".join(sal.values()),
            encoding="utf-8"
        )

    else:
        with dest.open(
            "w", encoding="utf-8", newline=""
        ) as f:
            w = csv.writer(f)
            w.writerow(["id", "traduccion"])
            w.writerows(sal.items())

    print(f"Exportado a {dest}")


# ------------------------------------------------------------------
# ARGUMENTOS
# ------------------------------------------------------------------

ap = argparse.ArgumentParser(
    description="Traductor de videojuegos con Ollama"
)

sp = ap.add_subparsers(
    dest="cmd",
    required=True
)

comandos = [
    ("nuevo", nuevo, []),
    ("importar", importar, ["archivo"]),
    ("traducir", traducir, []),
    ("estado", estado, []),
    ("revisar", revisar, []),
    ("exportar", exportar, ["salida"])
]

for nom, fn, extra in comandos:
    s = sp.add_parser(nom)

    s.add_argument("proyecto")

    for e in extra:
        s.add_argument(e)

    s.set_defaults(fn=fn)

    if nom == "traducir":
        s.add_argument("--modelo")
        s.add_argument("--limite", type=int)
        s.add_argument("--textos-por-solicitud", type=int)
        s.add_argument(
            "--todo",
            action="store_true",
            help="Retraducir también los textos ya traducidos"
        )

    if nom == "exportar":
        s.add_argument(
            "--formato",
            choices=["json", "txt", "csv"],
            default="json"
        )

if __name__ == "__main__":
    a = ap.parse_args()
    a.fn(a)
