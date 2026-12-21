
#!/usr/bin/env python3
"""gtrad - Traductor de textos de videojuegos con Ollama."""

import argparse
import csv
import json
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

    with (p / "textos.csv").open(
        "w", encoding="utf-8", newline=""
    ) as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)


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
                    "num_ctx": 4096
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

def traducir(a):
    p = ruta(a.proyecto)
    cfg = cfg_de(p)
    gl = glosario(p)

    modelo = a.modelo or cfg["modelo"]

    system = (
        f"Sos traductor profesional de videojuegos. "
        f"Juego: {cfg['juego']}. "
        f"Traducí del {cfg['origen']} al {cfg['destino']}. "
        f"{cfg['contexto']} "
        "Devolvé SOLAMENTE la traducción, sin comillas ni explicaciones. "
        "Conservá exactamente todos los códigos, etiquetas y marcadores "
        "entre llaves, corchetes o signos angulares. "
        "No traduzcas, elimines, dupliques ni cambies de orden esos códigos. "
        "Los marcadores [HM_CTRL_XXXX] son elementos protegidos del juego: "
        "copialos exactamente como aparecen. "
        "No inventes marcadores nuevos."
    )

    filas = leer(p)

    memoria = {
        r["original"]: r["traduccion"]
        for r in filas
        if r["estado"] in ("ok", "manual")
        and r["traduccion"].strip()
    }

    hechas = 0

    for i, r in enumerate(filas):

        if r["estado"] in ("ok", "manual") and not a.todo:
            continue

        if a.limite is not None and hechas >= a.limite:
            break

        src = r["original"]

        if not src.strip():
            r.update(
                traduccion=src,
                estado="ok"
            )
            guardar(p, filas)
            continue

        if src in memoria:
            traduccion = memoria[src]

            if validar_codigos(src, traduccion):
                r.update(
                    traduccion=traduccion,
                    estado="ok"
                )
                guardar(p, filas)
                continue

        gls = [
            f'"{k}" = "{v}"'
            for k, v in gl.items()
            if k.lower() in src.lower()
        ]

        prev = [
            x["original"]
            for x in filas[max(0, i - 2):i]
        ]

        base = (
            (f"Glosario obligatorio: {'; '.join(gls)}\n" if gls else "")
            + (
                f"Líneas anteriores (solo contexto): "
                f"{' | '.join(prev)}\n"
                if prev else ""
            )
            + f"Traducí este texto:\n{src}"
        )

        tope = (
            int(r["max"])
            if str(r["max"]).isdigit()
            else None
        )

        prompt = base
        ok = False
        out = ""

        for intento in range(3):
            try:
                out = pedir(cfg, system, prompt, modelo)

            except RuntimeError as e:
                r.update(
                    traduccion="",
                    estado="revisar"
                )
                guardar(p, filas)
                print(f"[{r['id']}] ERROR: {e}")
                break

            if not out:
                prompt = (
                    base
                    + "\nTu respuesta estaba vacía. "
                    "Devolvé solamente la traducción."
                )

            elif not validar_codigos(src, out):
                prompt = (
                    base
                    + "\nTu intento alteró, perdió o duplicó códigos. "
                    "Copiá exactamente todos los códigos originales "
                    "y mantené su orden. "
                    f"\nTu intento anterior:\n{out}"
                )

            elif tope and len(out) > tope:
                prompt = (
                    base
                    + f"\nTu versión tiene {len(out)} caracteres. "
                    f"El máximo es {tope}. "
                    f"\nTu intento anterior:\n{out}"
                )

            else:
                ok = True
                break

        else:
            r.update(
                traduccion=out,
                estado="revisar"
            )

        if ok:
            r.update(
                traduccion=out,
                estado="ok"
            )
            memoria[src] = out

        guardar(p, filas)
        hechas += 1

        print(
            f"[{r['id']}] "
            f"{'OK' if ok else 'REVISAR'} "
            f"{src} -> {r['traduccion']}"
        )

    guardar(p, filas)

    print(f"\nProceso terminado. Textos procesados: {hechas}")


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

a = ap.parse_args()
a.fn(a)
