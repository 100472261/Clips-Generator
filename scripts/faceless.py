"""Punto de entrada unico del proyecto.

    python.exe scripts/faceless.py tendencias [--busqueda "..."]... [--dias 7] [--cc]
    python.exe scripts/faceless.py analizar <carpeta> <video_id>
    python.exe scripts/faceless.py cortar   <carpeta>/clip_1.json
    python.exe scripts/faceless.py montar   <carpeta>/clip_1.json
    python.exe scripts/faceless.py actualizar

Se puede lanzar con cualquier Python 3.10+: la primera vez crea un entorno
aislado (fuera de OneDrive) con yt-dlp, ffmpeg y deno, y se relanza dentro de el.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

VENV = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "faceless" / "venv"
BIN = VENV / ("Scripts" if os.name == "nt" else "bin")
PY = BIN / ("python.exe" if os.name == "nt" else "python")
PAQUETES = ["yt-dlp[default]", "deno", "imageio-ffmpeg", "numpy", "pillow"]
MARCA = VENV / "faceless_ok"


def instalar(actualizar=False):
    if not PY.exists():
        print("Preparando el entorno (solo la primera vez, 1-2 min)...", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    orden = [str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    subprocess.run(orden + (["-U"] if actualizar else []) + PAQUETES, check=True)
    MARCA.write_text("ok")


def main():
    if Path(sys.prefix).resolve() != VENV.resolve():
        if not MARCA.exists():
            instalar()
        entorno = {**os.environ, "PYTHONUTF8": "1",
                   "PATH": f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}"}
        sys.exit(subprocess.run([str(PY), __file__, *sys.argv[1:]], env=entorno).returncode)

    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="orden", required=True)
    t = sub.add_parser("tendencias", help="busca videos con muchas visitas recientes")
    t.add_argument("--busqueda", action="append", help="repetible; por defecto, config.json")
    t.add_argument("--dias", type=int, choices=[1, 7, 30])
    t.add_argument("--cc", action="store_true", help="solo licencia Creative Commons")
    a = sub.add_parser("analizar", help="transcripcion y momentos mas repetidos")
    a.add_argument("carpeta")
    a.add_argument("video_id")
    for nombre in ("cortar", "montar"):
        s = sub.add_parser(nombre)
        s.add_argument("clip_json")
    sub.add_parser("actualizar", help="actualiza yt-dlp (primer remedio si YouTube falla)")
    args = p.parse_args()

    if args.orden == "actualizar":
        return instalar(actualizar=True)

    from comun import ErrorFaceless
    try:
        if args.orden == "tendencias":
            from youtube import tendencias
            tendencias(args.busqueda, args.dias, args.cc)
        elif args.orden == "analizar":
            from youtube import analizar
            analizar(Path(args.carpeta), args.video_id)
        else:
            import montaje
            getattr(montaje, args.orden)(Path(args.clip_json))
    except ErrorFaceless as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
