"""Configuracion, lectura/escritura de JSON y acceso a YouTube compartidos."""
import json
from pathlib import Path

import imageio_ffmpeg
import yt_dlp

RAIZ = Path(__file__).resolve().parent.parent
CLIPS = RAIZ / "clips"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


class ErrorFaceless(Exception):
    """Error esperable, con un mensaje que el agente puede entender y corregir."""


def leer_json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ErrorFaceless(f"No existe {ruta}")
    except json.JSONDecodeError as e:
        raise ErrorFaceless(f"{ruta} no es un JSON valido: {e}")


def escribir_json(ruta, datos):
    Path(ruta).write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def config():
    return leer_json(RAIZ / "config.json")


class _Silencio:
    def debug(self, _): pass
    info = warning = error = debug


def ydl(**opciones):
    return yt_dlp.YoutubeDL({
        "quiet": True, "no_warnings": True, "skip_download": True, "logger": _Silencio(),
        "ffmpeg_location": FFMPEG, "socket_timeout": 20,
        "extractor_args": {"youtube": {"lang": [config()["idioma"]]}}, **opciones})


def extraer(video_id, **opciones):
    try:
        with ydl(**opciones) as y:
            return y.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    except yt_dlp.utils.DownloadError as e:
        raise ErrorFaceless(f"YouTube no deja leer {video_id}: {e}. Si pasa con todos los videos, "
                            "ejecuta 'python.exe scripts/faceless.py actualizar'.")
