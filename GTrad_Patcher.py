"""GTrad Patcher: aplica parches locales de un catálogo verificable.

Imágenes PSX BIN de una sola pista MODE2/2352. Selección y créditos.
Uso: ejecutar y elegir un BIN, o arrastrar un BIN sobre el futuro EXE.
Los archivos del catálogo y sus parches se buscan junto al programa.
xdelta3.exe puede estar incluido en el EXE o junto al script.
No modifica ni reemplaza archivos existentes.
"""
import hashlib
import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

CARPETA = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
           else Path(__file__).resolve().parent)
RECURSOS = Path(getattr(sys, "_MEIPASS", CARPETA))
NOMBRE_CATALOGO = "catalogo_parches.json"


def sha256(ruta):
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def nombre_seguro(valor, extension):
    """Solo nombres de archivo locales, sin directorios ni rutas especiales."""
    if (not isinstance(valor, str) or not valor or
            re.search(r'[<>:"/\\|?*\x00-\x1f]', valor) or
            valor != valor.strip() or
            Path(valor).suffix.lower() != extension or
            re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                         valor.split(".", 1)[0].rstrip(), re.IGNORECASE)):
        raise ValueError(f"Nombre de archivo inválido en el catálogo: {valor!r}")
    return valor


def cargar_catalogo(ruta=None):
    if ruta is None:
        ruta = CARPETA / NOMBRE_CATALOGO
        if not ruta.exists() and RECURSOS != CARPETA:
            ruta = RECURSOS / NOMBRE_CATALOGO
    ruta = Path(ruta).resolve(strict=True)
    datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    if (not isinstance(datos, dict) or type(datos.get("version_formato")) is not int
            or datos["version_formato"] != 1 or not isinstance(datos.get("parches"), list)):
        raise ValueError("Formato de catálogo no compatible.")
    ids = set()
    parches = []
    for entrada in datos["parches"]:
        if not isinstance(entrada, dict):
            raise ValueError("Hay una entrada inválida en el catálogo.")
        p = dict(entrada)
        for campo in ("id", "juego", "consola", "region", "idioma", "version", "creditos"):
            if not isinstance(p.get(campo), str) or not p[campo].strip():
                raise ValueError(f"Campo faltante o inválido: {campo}")
        if p["id"] in ids:
            raise ValueError(f"ID duplicado en el catálogo: {p['id']}")
        ids.add(p["id"])
        if p["consola"] != "PSX" or p.get("modo_pista") != "MODE2/2352":
            raise ValueError(f"Formato de imagen aún no compatible: {p['id']}")
        for campo in ("original_bytes", "resultado_bytes"):
            if (type(p.get(campo)) is not int or p[campo] <= 0 or
                    p[campo] % 2352):
                raise ValueError(f"Tamaño de imagen inválido: {p['id']} / {campo}")
        for campo in ("original_sha256", "resultado_sha256"):
            if (not isinstance(p.get(campo), str) or
                    not re.fullmatch(r"[0-9a-fA-F]{64}", p[campo])):
                raise ValueError(f"SHA256 inválido: {p['id']} / {campo}")
            p[campo] = p[campo].lower()
        nombre_seguro(p.get("parche"), ".xdelta")
        nombre_seguro(p.get("salida_bin"), ".bin")
        parches.append(p)
    return ruta.parent, parches


def detectar_parches(original, parches):
    """Busca coincidencias exactas por tamaño y SHA256, no por nombre."""
    candidatos = [p for p in parches if p["original_bytes"] == original.stat().st_size]
    if not candidatos:
        return []
    huella = sha256(original)
    return [p for p in candidatos if p["original_sha256"] == huella]


def identificar_original(original, informar=lambda mensaje: None, *, catalogo=None):
    """Devuelve el BIN y las traducciones exactas disponibles, sin escribir."""
    original = Path(original).resolve(strict=True)
    if not original.is_file() or original.suffix.lower() != ".bin":
        raise ValueError("Seleccioná un archivo BIN original de PSX.")
    informar("Leyendo el catálogo de traducciones...")
    _, parches = cargar_catalogo(catalogo)
    informar("Identificando el BIN original...")
    compatibles = detectar_parches(original, parches)
    if not compatibles:
        raise ValueError("BIN no reconocido. No existe un parche compatible en el catálogo.\n"
                         "No se ha modificado ningún archivo.")
    return original, compatibles


def aplicar_parche(original, informar=lambda mensaje: None, *, catalogo=None,
                   parche_id=None, xdelta=None, entrada_verificada=None):
    """Valida, parchea y verifica; nunca sobrescribe archivos existentes."""
    original = Path(original).resolve(strict=True)
    if not original.is_file() or original.suffix.lower() != ".bin":
        raise ValueError("Seleccioná un archivo BIN original de PSX.")
    informar("Leyendo el catálogo de traducciones...")
    carpeta_parches, parches = cargar_catalogo(catalogo)
    informar("Identificando el BIN original...")
    compatibles = detectar_parches(original, parches)
    if not compatibles:
        raise ValueError("BIN no reconocido. No existe un parche compatible en el catálogo.\n"
                         "No se ha modificado ningún archivo.")
    if parche_id is not None:
        compatibles = [p for p in compatibles if p["id"] == parche_id]
        if not compatibles:
            raise ValueError("La traducción seleccionada no corresponde a este BIN.")
    if len(compatibles) != 1:
        raise ValueError("Hay varias traducciones compatibles. Seleccioná una antes de aplicar.")
    p = compatibles[0]
    if entrada_verificada is not None and entrada_verificada != p:
        raise ValueError("El catálogo cambió. Volvé a seleccionar el BIN.")
    informar(f"Detectado: {p['juego']} ({p['region']}) — {p['version']}")

    if xdelta is None:
        xdelta = RECURSOS / "xdelta3.exe"
        if not xdelta.is_file() and RECURSOS != CARPETA:
            xdelta = CARPETA / "xdelta3.exe"
    xdelta = Path(xdelta).resolve()
    parche = (carpeta_parches / p["parche"]).resolve()
    if parche.parent != carpeta_parches:
        raise ValueError("El parche debe estar dentro de la carpeta del catálogo.")
    if not xdelta.is_file():
        raise FileNotFoundError("Falta xdelta3.exe junto al programa.")
    if not parche.is_file():
        raise FileNotFoundError(f"Falta el parche {p['parche']} junto al catálogo.")

    bin_es = original.parent / p["salida_bin"]
    cue_es = bin_es.with_suffix(".cue")
    if bin_es.exists() or cue_es.exists() or bin_es.is_symlink() or cue_es.is_symlink():
        raise FileExistsError("Ya existe un BIN o CUE de esta traducción en esa carpeta.\n"
                              "Movelo a otra carpeta antes de volver a parchear.")
    # Se preserva la comprobación y publicación por copia de la Beta 7.
    requerido = p["resultado_bytes"] * 2 + 1024 * 1024
    if shutil.disk_usage(original.parent).free < requerido:
        mb = (requerido + 1024 * 1024 - 1) // (1024 * 1024)
        raise OSError(f"No hay espacio libre suficiente. Liberá al menos {mb} MiB.")

    # Los reproductores/emuladores suelen esperar el nombre del BIN en el CUE.
    cue = (f'FILE "{bin_es.name}" BINARY\r\n'
           f'  TRACK 01 {p["modo_pista"]}\r\n'
           '    INDEX 01 00:00:00\r\n')
    # Mantener CUE ASCII, como el instalador original. Si un nombre contiene
    # caracteres no ASCII, se debe elegir un nombre de salida compatible.
    try:
        cue_bytes = cue.encode("ascii")
    except UnicodeEncodeError as e:
        raise ValueError("El nombre de salida del BIN debe usar caracteres ASCII.") from e

    creados = []
    with tempfile.TemporaryDirectory(prefix=".gtrad_", dir=original.parent) as tmp:
        temporal = Path(tmp) / "resultado.bin"
        informar(f"Aplicando {p['juego']} — {p['version']}...")
        proceso = subprocess.run(
            [str(xdelta), "-d", "-s", str(original), str(parche), str(temporal)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
        if proceso.returncode != 0:
            detalle = proceso.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"xdelta3 no pudo aplicar el parche.\n{detalle[:500]}")
        informar("Verificando el BIN traducido...")
        if (not temporal.is_file() or temporal.stat().st_size != p["resultado_bytes"]
                or sha256(temporal) != p["resultado_sha256"]):
            raise ValueError("El BIN generado no coincide con el SHA256 esperado.")
        try:
            informar("Guardando BIN y CUE...")
            with bin_es.open("xb") as dst:
                creados.append(bin_es)
                with temporal.open("rb") as src:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            if sha256(bin_es) != p["resultado_sha256"]:
                raise IOError("Error de escritura del BIN final.")
            with cue_es.open("xb") as f:
                creados.append(cue_es)
                f.write(cue_bytes)
        except Exception:
            for archivo in reversed(creados):
                try:
                    archivo.unlink()
                except OSError:
                    pass
            raise
    return bin_es, cue_es


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from urllib.parse import urlsplit
    import webbrowser

    root = tk.Tk()
    root.title("GTrad Patcher")
    root.geometry("580x420")
    root.minsize(540, 400)
    marco = ttk.Frame(root, padding=20)
    marco.pack(fill="both", expand=True)
    ttk.Label(marco, text="GTrad Patcher", font=("Segoe UI", 22, "bold")).pack(anchor="w")
    ttk.Label(marco, text="PSX • Catálogo de traducciones").pack(anchor="w", pady=(0, 12))

    ruta_texto = tk.StringVar(value="Ningún BIN seleccionado")
    ttk.Label(marco, textvariable=ruta_texto, wraplength=500).pack(anchor="w")
    boton_elegir = ttk.Button(marco, text="Seleccionar BIN")
    boton_elegir.pack(anchor="w", pady=(6, 12))

    ficha = ttk.LabelFrame(marco, text="Traducción compatible", padding=12)
    ficha.pack(fill="x", pady=(0, 12))
    juego = tk.StringVar(value="Seleccioná el BIN original para identificarlo.")
    ttk.Label(ficha, textvariable=juego, wraplength=480,
              font=("Segoe UI", 11, "bold")).pack(anchor="w")
    selector = ttk.Combobox(ficha, state="disabled")
    selector.pack(fill="x", pady=(8, 6))
    creditos = tk.StringVar(value="")
    ttk.Label(ficha, textvariable=creditos, wraplength=480).pack(anchor="w")
    boton_proyecto = ttk.Button(ficha, text="Página del proyecto", state="disabled")
    boton_proyecto.pack(anchor="w", pady=(6, 0))

    estado = tk.StringVar(value="Esperando un BIN original.")
    ttk.Label(marco, textvariable=estado, wraplength=510).pack(anchor="w", pady=(0, 6))
    progreso = ttk.Progressbar(marco, mode="indeterminate")
    progreso.pack(fill="x", pady=(0, 10))
    boton_aplicar = ttk.Button(marco, text="Aplicar traducción", state="disabled")
    boton_aplicar.pack(anchor="e")

    mensajes = queue.Queue()
    ocupado = False
    original = None
    opciones = []

    def seleccion():
        indice = selector.current()
        return opciones[indice] if 0 <= indice < len(opciones) else None

    def enlace_valido(p):
        url = p.get("proyecto") if p else None
        if not isinstance(url, str):
            return None
        try:
            info = urlsplit(url)
            if (info.scheme == "https" and info.hostname and not info.username
                    and not info.password and not any(c.isspace() for c in url)):
                return url
        except ValueError:
            pass
        return None

    def actualizar_ficha(_evento=None):
        p = seleccion()
        if p:
            juego.set(f"{p['juego']} ({p['region']})")
            creditos.set(f"Créditos: {p['creditos']}")
        else:
            juego.set("Seleccioná el BIN original para identificarlo.")
            creditos.set("")
        boton_proyecto.configure(state=("normal" if enlace_valido(p) and not ocupado
                                        else "disabled"))
        boton_aplicar.configure(state=("normal" if p and not ocupado else "disabled"))

    def abrir_proyecto():
        url = enlace_valido(seleccion())
        if url and not webbrowser.open(url):
            messagebox.showinfo("Página del proyecto", url, parent=root)

    def cambiar_ocupado(valor):
        nonlocal ocupado
        ocupado = valor
        boton_elegir.configure(state="disabled" if valor else "normal")
        selector.configure(state="readonly" if len(opciones) > 1 and not valor else "disabled")
        actualizar_ficha()
        if valor:
            progreso.start(12)
        else:
            progreso.stop()

    def finalizar():
        if ocupado:
            messagebox.showinfo("Procesando", "Esperá a que termine el proceso.", parent=root)
        else:
            root.destroy()

    def ejecutar(ruta):
        nonlocal original, opciones
        if ocupado or not ruta:
            return
        original = None
        opciones = []
        selector.set("")
        selector.configure(values=())
        ruta_texto.set(Path(ruta).name)
        estado.set("Identificando el juego...")
        cambiar_ocupado(True)

        def trabajo():
            try:
                resultado = identificar_original(ruta, lambda s: mensajes.put(("estado", s)))
                mensajes.put(("detectado", resultado))
            except Exception as e:
                mensajes.put(("error", str(e)))

        threading.Thread(target=trabajo, daemon=False).start()

    def aplicar_seleccion():
        p = seleccion()
        if ocupado or original is None or p is None:
            return
        ruta = original
        cambiar_ocupado(True)

        def trabajo():
            try:
                # Revalidar tanto el BIN como la entrada elegida antes de escribir.
                resultado = aplicar_parche(
                    ruta, lambda s: mensajes.put(("estado", s)), parche_id=p["id"],
                    entrada_verificada=p)
                mensajes.put(("ok", (resultado, p)))
            except Exception as e:
                mensajes.put(("error", str(e)))

        threading.Thread(target=trabajo, daemon=False).start()

    def recibir():
        nonlocal original, opciones
        try:
            while True:
                clase, contenido = mensajes.get_nowait()
                if clase == "estado":
                    estado.set(contenido)
                elif clase == "detectado":
                    original, opciones = contenido
                    selector.configure(values=[
                        f"{p['idioma']} · {p['version']} · {p['creditos']}"
                        for p in opciones])
                    selector.current(0)
                    cambiar_ocupado(False)
                    if len(opciones) == 1:
                        estado.set("Una traducción compatible encontrada.")
                        aplicar_seleccion()
                    else:
                        estado.set(f"{len(opciones)} traducciones compatibles. Elegí una.")
                elif clase == "ok":
                    (bin_es, cue_es), p = contenido
                    cambiar_ocupado(False)
                    estado.set("¡Traducción aplicada y verificada!")
                    messagebox.showinfo(
                        "Listo",
                        f"{p['juego']} — {p['version']}\nCréditos: {p['creditos']}\n\n"
                        f"Se crearon:\n{bin_es.name}\n{cue_es.name}\n\n"
                        f"Carpeta:\n{bin_es.parent}\n\nAbrí el CUE en tu emulador.",
                        parent=root)
                    root.destroy()
                    return
                elif clase == "error":
                    cambiar_ocupado(False)
                    estado.set("No se pudo completar la operación.")
                    messagebox.showerror("Error", contenido, parent=root)
        except queue.Empty:
            pass
        root.after(100, recibir)

    def elegir():
        ruta = filedialog.askopenfilename(
            title="Elegí el BIN original de PSX",
            filetypes=[("Imagen PS1 BIN", "*.bin"), ("Todos", "*.*")], parent=root)
        ejecutar(ruta)

    boton_elegir.configure(command=elegir)
    boton_aplicar.configure(command=aplicar_seleccion)
    boton_proyecto.configure(command=abrir_proyecto)
    selector.bind("<<ComboboxSelected>>", actualizar_ficha)
    root.protocol("WM_DELETE_WINDOW", finalizar)
    root.after(100, recibir)
    if len(sys.argv) == 2:
        root.after(150, lambda: ejecutar(sys.argv[1]))
    elif len(sys.argv) > 2:
        root.after(150, lambda: messagebox.showerror("Error", "Arrastrá un solo BIN.", parent=root))
    root.mainloop()


if __name__ == "__main__":
    main()
