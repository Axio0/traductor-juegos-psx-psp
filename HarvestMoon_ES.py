#!/usr/bin/env python3
"""Parcheador portátil de Harvest Moon BTN USA — español Beta 7.

Uso: abrir el programa y elegir el BIN original, o arrastrar un único
BIN encima del ejecutable. No modifica el original. Requiere el parche
.xdelta y xdelta3.exe junto al script (o incluidos en el EXE).
"""
import hashlib
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ORIGINAL_SHA256 = "41f81532a5fd70d6f79e7b5750513c35eee732d5e31ba144a1db7e90d84d97de"
RESULTADO_SHA256 = "aeb834c62aa18e57d65ec00e7eff77a1fac3a26a4a26deb0e518a146980d37d0"
TAMANO_BIN = 213954384
NOMBRE_BIN = "Harvest Moon ES Beta 7.bin"
NOMBRE_CUE = "Harvest Moon ES Beta 7.cue"
NOMBRE_PAR = "HarvestMoon_ES_Beta7.xdelta"
CUE = f'FILE "{NOMBRE_BIN}" BINARY\r\n  TRACK 01 MODE2/2352\r\n    INDEX 01 00:00:00\r\n'
RECURSOS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def sha256(ruta):
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def aplicar_parche(original, informar=lambda mensaje: None):
    """Valida y crea archivos nuevos; nunca sobrescribe el BIN original."""
    original = Path(original).resolve(strict=True)
    if not original.is_file() or original.suffix.lower() != ".bin":
        raise ValueError("Seleccioná un archivo BIN original del juego.")
    informar("Comprobando el BIN original...")
    if original.stat().st_size != TAMANO_BIN or sha256(original) != ORIGINAL_SHA256:
        raise ValueError("BIN incompatible. Necesitás la imagen USA original, sin modificar.\n"
                         "No se ha cambiado ningún archivo.")

    xdelta = RECURSOS / "xdelta3.exe"
    parche = RECURSOS / NOMBRE_PAR
    if not xdelta.is_file() or not parche.is_file():
        raise FileNotFoundError("Faltan xdelta3.exe o el parche de la Beta 7.")

    bin_es = original.parent / NOMBRE_BIN
    cue_es = original.parent / NOMBRE_CUE
    if bin_es.exists() or cue_es.exists():
        raise FileExistsError("Ya existe un BIN o CUE de la Beta 7 en esa carpeta.\n"
                              "Movelo a otra carpeta antes de volver a parchear.")

    # Se verifica una copia temporal antes de publicar el resultado.
    # Reserva aproximada: imagen temporal + imagen de salida.
    if shutil.disk_usage(original.parent).free < TAMANO_BIN * 2 + 1024 * 1024:
        raise OSError("No hay espacio libre suficiente. Liberá al menos 430 MB.")

    creados = []
    with tempfile.TemporaryDirectory(prefix=".hm_es_", dir=original.parent) as tmp:
        temporal = Path(tmp) / "resultado.bin"
        informar("Aplicando la traducción...")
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
        if temporal.stat().st_size != TAMANO_BIN or sha256(temporal) != RESULTADO_SHA256:
            raise ValueError("El BIN generado no coincide con la Beta 7 verificada.")
        try:
            informar("Guardando BIN y CUE...")
            # Modo exclusivo: protege incluso si aparece un archivo durante el parcheo.
            with bin_es.open("xb") as dst:
                creados.append(bin_es)
                with temporal.open("rb") as src:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            if sha256(bin_es) != RESULTADO_SHA256:
                raise IOError("Error de escritura del BIN final.")
            with cue_es.open("xb") as f:
                creados.append(cue_es)
                f.write(CUE.encode("ascii"))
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

    root = tk.Tk()
    root.title("Harvest Moon ES — Beta 7")
    root.geometry("470x230")
    root.resizable(False, False)
    marco = ttk.Frame(root, padding=22)
    marco.pack(fill="both", expand=True)
    ttk.Label(marco, text="Harvest Moon ES", font=("Segoe UI", 20, "bold")).pack(anchor="w")
    ttk.Label(marco, text="Parche de traducción • Beta 7 • USA").pack(anchor="w", pady=(0, 14))
    estado = tk.StringVar(value="Seleccioná el BIN original para traducirlo.")
    ttk.Label(marco, textvariable=estado, wraplength=420).pack(anchor="w", pady=(0, 10))
    progreso = ttk.Progressbar(marco, mode="indeterminate")
    progreso.pack(fill="x", pady=(0, 8))
    mensajes = queue.Queue()
    ocupado = False

    def finalizar():
        if ocupado:
            messagebox.showinfo("Parcheando", "Esperá a que termine el proceso.", parent=root)
        else:
            root.destroy()

    def recibir():
        nonlocal ocupado
        try:
            while True:
                clase, contenido = mensajes.get_nowait()
                if clase == "estado":
                    estado.set(contenido)
                else:
                    ocupado = False
                    progreso.stop()
                    boton.configure(state="normal")
                    if clase == "ok":
                        bin_es, cue_es = contenido
                        estado.set("¡Traducción aplicada y verificada!")
                        messagebox.showinfo("Listo",
                            f"Se crearon:\n{bin_es.name}\n{cue_es.name}\n\n"
                            f"Carpeta:\n{bin_es.parent}\n\nAbrí el CUE en tu emulador.",
                            parent=root)
                        root.destroy()
                        return
                    else:
                        estado.set("No se pudo aplicar el parche.")
                        messagebox.showerror("Error", contenido, parent=root)
        except queue.Empty:
            pass
        root.after(100, recibir)

    def ejecutar(ruta):
        nonlocal ocupado
        if ocupado or not ruta:
            return
        ocupado = True
        boton.configure(state="disabled")
        progreso.start(12)

        def trabajo():
            try:
                resultado = aplicar_parche(ruta, lambda s: mensajes.put(("estado", s)))
                mensajes.put(("ok", resultado))
            except Exception as e:
                mensajes.put(("error", str(e)))

        threading.Thread(target=trabajo, daemon=False).start()

    def elegir():
        ruta = filedialog.askopenfilename(title="Elegí el BIN USA original",
                                          filetypes=[("Imagen PS1 BIN", "*.bin"), ("Todos", "*.*")],
                                          parent=root)
        ejecutar(ruta)

    boton = ttk.Button(marco, text="Seleccionar BIN", command=elegir)
    boton.pack(anchor="w")
    root.protocol("WM_DELETE_WINDOW", finalizar)
    root.after(100, recibir)
    if len(sys.argv) == 2:
        root.after(150, lambda: ejecutar(sys.argv[1]))
    elif len(sys.argv) > 2:
        root.after(150, lambda: messagebox.showerror("Error", "Arrastrá un solo BIN.", parent=root))
    root.mainloop()


if __name__ == "__main__":
    main()
