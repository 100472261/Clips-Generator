"""Agente 1 (tendencias) y primera mitad del agente 2 (analisis del video)."""
import base64
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import quote_plus

from comun import CLIPS, ErrorFaceless, config, escribir_json, extraer, leer_json, ydl

MAX_CANDIDATOS = 20
LICENCIA_CC = "Creative Commons (segun el filtro de YouTube)"
DERECHOS = re.compile(r"creative commons|copyright|derechos|licencia|permiso|reutiliz|\bclips?\b|clipper", re.I)
LICENCIA_DESCONOCIDA = "sin confirmar: asume licencia estandar, requiere permiso del autor"


# ---------------------------------------------------------------- tendencias
def _filtro(dias, larga, cc):
    """Filtro 'sp' de la busqueda de YouTube: orden por visitas + fecha + video."""
    f = bytes([0x08, {1: 2, 7: 3, 30: 4}[dias], 0x10, 1])
    if larga:
        f += bytes([0x18, 2])  # mas de 20 minutos
    if cc:
        f += bytes([0x30, 1])
    return quote_plus(base64.b64encode(bytes([0x08, 3, 0x12, len(f)]) + f).decode())


def _buscar(arg):
    texto, sp = arg
    url = f"https://www.youtube.com/results?search_query={quote_plus(texto)}&sp={sp}"
    try:
        with ydl(extract_flat=True, playlistend=20) as y:
            return [e for e in y.extract_info(url, download=False)["entries"] if e]
    except Exception as e:
        print(f"  aviso: la busqueda '{texto}' ha fallado ({str(e)[:120]})")
        return []


def _ficha(video_id):
    try:
        return extraer(video_id, ignore_no_formats_error=True)
    except ErrorFaceless:
        return None


def pista_subtitulos(d):
    """Devuelve (url json3, es_automatica) en el idioma original, o (None, None)."""
    idioma = (d.get("language") or config()["idioma"]).split("-")[0]
    auto = d.get("automatic_captions") or {}
    manual = d.get("subtitles") or {}
    # Las automaticas originales van primero: traen el tiempo de cada palabra.
    opciones = [(auto, k, True) for k in auto if re.fullmatch(rf"{idioma}(-\w+)?-orig", k)]
    if not any(k.endswith("-orig") for k in auto):
        opciones += [(auto, idioma, True)]
    opciones += [(manual, k, False) for k in manual if k.split("-")[0] == idioma]
    for origen, clave, automatica in opciones:
        for f in origen.get(clave) or []:
            if f.get("ext") == "json3":
                return f["url"], automatica
    return None, None


def _ya_usados():
    usados = set()
    for ruta in CLIPS.glob("*/clip_*.mp4"):
        try:
            usados.add(leer_json(ruta.with_suffix(".json")).get("video_id"))
        except ErrorFaceless:
            pass
    return usados


def tendencias(busquedas, dias, cc):
    cfg = config()
    busquedas = busquedas or cfg["busquedas"]
    dias = dias or cfg["dias"]
    cc = cc or cfg["solo_creative_commons"]
    minimo, maximo = cfg["duracion_minima_video_min"] * 60, cfg["duracion_maxima_video_min"] * 60

    sp = _filtro(dias, minimo >= 1200, cc)
    with ThreadPoolExecutor(4) as ex:
        listas = list(ex.map(_buscar, [(b, sp) for b in busquedas]))
    if not any(listas):
        raise ErrorFaceless("Ninguna busqueda ha dado resultados. Prueba otras palabras, mas dias "
                            "o 'python.exe scripts/faceless.py actualizar'.")
    usados, vistos = _ya_usados(), {}
    for e in (e for lista in listas for e in lista):
        if e["id"] not in usados and minimo <= (e.get("duration") or 0) <= maximo:
            vistos[e["id"]] = e
    previos = sorted(vistos.values(), key=lambda e: -(e.get("view_count") or 0))[:MAX_CANDIDATOS]

    with ThreadPoolExecutor(6) as ex:
        fichas = [f for f in ex.map(_ficha, [e["id"] for e in previos]) if f]

    filas, descartes = [], []
    for d in fichas:
        motivo = None
        idioma = (d.get("language") or "").split("-")[0]
        if d.get("is_live") or d.get("live_status") in ("is_live", "is_upcoming"):
            motivo = "directo en curso"
        elif d.get("age_limit"):
            motivo = "restringido por edad"
        elif idioma and idioma != cfg["idioma"]:
            motivo = f"idioma {idioma}"
        elif "Music" in (d.get("categories") or []):
            motivo = "musica (Content ID casi seguro)"
        elif not pista_subtitulos(d)[0]:
            motivo = "sin subtitulos"
        if motivo:
            descartes.append(f"{d['title'][:60]} -> {motivo}")
            continue
        visitas = d.get("view_count") or 0
        horas = max(1, (time.time() - (d.get("timestamp") or time.time())) / 3600)
        seguidores = d.get("channel_follower_count") or 0
        ratio = visitas / seguidores if seguidores else 0
        puntos = (math.log10(max(1, visitas / horas))      # velocidad: manda
                  + 0.5 * min(ratio, 3) / 3                # rinde por encima de su canal
                  + (0.5 if d.get("heatmap") else 0))      # hay datos de lo mas repetido
        filas.append({
            "video_id": d["id"], "titulo": d["title"], "canal": d.get("channel"),
            "url": d["webpage_url"], "puntuacion": round(puntos, 2), "visitas": visitas,
            "visitas_por_hora": round(visitas / horas), "horas_publicado": round(horas),
            "visitas_por_suscriptor": round(ratio, 2), "me_gusta": d.get("like_count"),
            "comentarios": d.get("comment_count"), "duracion_min": round(d["duration"] / 60),
            "mapa_de_repeticiones": bool(d.get("heatmap")), "categoria": d.get("categories"),
            "licencia": LICENCIA_CC if cc else d.get("license") or LICENCIA_DESCONOCIDA,
            "menciones_derechos": [x.strip()[:200] for x in (d.get("description") or "").splitlines()
                                   if DERECHOS.search(x)][:3],
            "descripcion": (d.get("description") or "")[:500]})
    filas.sort(key=lambda f: -f["puntuacion"])

    carpeta = CLIPS / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    carpeta.mkdir(parents=True)
    escribir_json(carpeta / "tendencias.json", {"busquedas": busquedas, "dias": dias, "videos": filas})
    print(f"CARPETA: {carpeta.relative_to(CLIPS.parent).as_posix()}")
    for i, f in enumerate(filas, 1):
        print(f"{i:2}. [{f['video_id']}] {f['puntuacion']:.2f} pts | {f['visitas']:,} visitas | "
              f"{f['visitas_por_hora']:,}/h | {f['duracion_min']} min | "
              f"repeticiones: {'si' if f['mapa_de_repeticiones'] else 'no'} | "
              f"{'CC' if 'Creative' in f['licencia'] else 'licencia sin confirmar'} | {f['canal']} | {f['titulo']}")
        for x in f["menciones_derechos"]:
            print(f"      la descripcion dice: {x}")
    for d in descartes:
        print("  descartado:", d)
    if not filas:
        raise ErrorFaceless("Ningun candidato ha pasado los filtros; cambia las busquedas o los dias.")


# ------------------------------------------------------------------ analisis
def palabras_json3(datos):
    """[(inicio, fin, palabra)] a partir de subtitulos json3 de YouTube."""
    crudas = []
    for ev in datos.get("events", []):
        base, dur = ev.get("tStartMs", 0), ev.get("dDurationMs", 0)
        if ev.get("aAppend"):
            continue
        segs = [s for s in ev.get("segs") or [] if s.get("utf8", "").strip()]
        con_tiempos = any("tOffsetMs" in s for s in segs)
        trozos = []
        if con_tiempos or (len(segs) == 1 and len(segs[0]["utf8"].split()) == 1):
            for s in segs:
                trozos += [(base + s.get("tOffsetMs", 0), w) for w in s["utf8"].split()]
        else:  # subtitulo manual: se reparte la frase segun la longitud de cada palabra
            ws = " ".join(s["utf8"] for s in segs).split()
            total, acum = sum(map(len, ws)) or 1, 0
            for w in ws:
                trozos.append((base + dur * acum / total, w))
                acum += len(w)
        crudas += [(t, base + dur, w) for t, w in trozos]
    crudas.sort(key=lambda x: x[0])

    limpias = []
    for i, (t, tope, w) in enumerate(crudas):
        w = w.replace(">>", "").replace("__", "***").strip()  # "__": palabrota censurada
        if not w or w[0] in "[(♪" or w[-1] in "])♪":  # [Musica], (risas)...
            continue
        sig = crudas[i + 1][0] if i + 1 < len(crudas) else tope
        fin = min(max(sig, t + 60), t + 900)
        limpias.append((round(t / 1000, 3), round(fin / 1000, 3), w))
    return limpias


def _calor(mapa, t):
    for h in mapa:
        if h["start_time"] <= t < h["end_time"]:
            return h["value"]
    return 0


def _picos_de_dialogo(palabras, desde):
    """Sin mapa de repeticiones: minutos con mas frases cortas, senal de replica y contrarreplica."""
    cierres = [p[0] for p in palabras if p[2][-1] in ".?!" and p[0] >= desde]
    if len(cierres) < len(palabras) / 60:      # subtitulos sin puntuacion: la senal no vale
        return []
    ventanas = [(sum(t <= c < t + 60 for c in cierres), t)
                for t in range(int(desde), int(palabras[-1][0]), 30)]
    elegidos = []
    for n, t in sorted(ventanas, key=lambda v: (-v[0], v[1])):
        if all(abs(t - e[1]) >= 120 for e in elegidos):
            elegidos.append((n, t))
        if len(elegidos) == 8:
            break
    return elegidos


def _extracto(lineas, tramos, capitulos):
    """Solo las lineas de los tramos [(desde, hasta, nota)], uniendo los que se pisan."""
    unidos = []
    for a, b, nota in sorted(tramos):
        if unidos and a <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(b, unidos[-1][1]), f"{unidos[-1][2]}; {nota}")
        else:
            unidos.append((a, b, nota))
    bloques = []
    for a, b, nota in unidos:
        cap = [c["title"] for c in capitulos if c["start_time"] <= b][-1:]
        bloques.append(f"=== {max(0, a):.0f}-{b:.0f} s | {nota}{' | capitulo: ' + cap[0] if cap else ''}\n"
                       + "\n".join(x for t, x in lineas if a <= t <= b))
    return "\n\n".join(bloques)


def analizar(carpeta, video_id):
    if not carpeta.is_dir():
        raise ErrorFaceless(f"No existe la carpeta {carpeta}")
    d = extraer(video_id, ignore_no_formats_error=True)
    url, automatica = pista_subtitulos(d)
    if not url:
        raise ErrorFaceless("El video no tiene subtitulos; elige otro candidato.")
    try:
        with ydl() as y:
            palabras = palabras_json3(json.loads(y.urlopen(url).read()))
    except Exception as e:
        raise ErrorFaceless(f"No se han podido leer los subtitulos ({str(e)[:150]}). "
                            "Espera un minuto o elige otro candidato.")
    if len(palabras) < 50:
        raise ErrorFaceless("El video casi no tiene dialogo; elige otro candidato.")
    mapa = d.get("heatmap") or []
    licencia = d.get("license") or LICENCIA_DESCONOCIDA
    if (carpeta / "tendencias.json").exists():
        for v in leer_json(carpeta / "tendencias.json")["videos"]:
            if v["video_id"] == video_id:
                licencia = v["licencia"]

    escribir_json(carpeta / f"video_{video_id}.json", {
        "video_id": video_id, "titulo": d["title"], "canal": d.get("channel"),
        "url": d["webpage_url"], "duracion": d["duration"],
        "licencia": licencia,
        "capitulos": [{"inicio": c["start_time"], "titulo": c["title"]} for c in d.get("chapters") or []],
        "palabras": palabras})

    lineas, actual = [], []
    for w in palabras:
        if actual and (w[0] - actual[0][0] > 8 or w[0] - actual[-1][1] > 1.2):
            lineas.append(actual)
            actual = []
        actual.append(w)
    lineas.append(actual)
    lineas = [(l[0][0], f"[{l[0][0]:.1f}{f' calor={_calor(mapa, l[0][0]):.2f}' if mapa else ''}] "
                        f"{' '.join(w[2] for w in l)}") for l in lineas]
    texto = "\n".join(x for _, x in lineas)
    salida = carpeta / f"transcripcion_{video_id}.txt"
    salida.write_text(texto, encoding="utf-8")

    print(f"{d['title']} | {d.get('channel')} | {d['duration']} s")
    cfg, capitulos = config(), d.get("chapters") or []
    print(f"Duracion permitida del clip: {cfg['clip_segundos_min']}-{cfg['clip_segundos_max']} s")
    if capitulos:
        print("Capitulos:", " | ".join(f"{c['start_time']:.0f} {c['title']}" for c in capitulos))
    # Se ignora el arranque: siempre sale alto porque todo el mundo empieza ahi.
    desde = max(30, d["duration"] * 0.03)
    if mapa:
        util = [h for h in mapa if h["start_time"] > desde]
        picos = [h for i, h in enumerate(util)
                 if h["value"] >= max(x["value"] for x in util[max(0, i - 2):i + 3])]
        tramos = [(h["start_time"] - 90, h["end_time"] + 60,
                   f"pico {h['start_time']:.0f} s calor={h['value']:.2f}")
                  for h in sorted(picos, key=lambda h: -h["value"])[:6]]
        criterio = "lo mas repetido por la audiencia"
    else:
        tramos = [(t - 30, t + 150, f"{n} frases/min") for n, t in _picos_de_dialogo(palabras, desde)]
        criterio = "sin mapa de repeticiones: minutos con mas cruce de frases"
    print(f"TRANSCRIPCION COMPLETA ({len(texto)} caracteres, subtitulos "
          f"{'automaticos' if automatica else 'manuales'}): {salida.as_posix()}")
    if not tramos:
        print("Sin tramos destacados: elige 3-4 capitulos o zonas y lee solo esas de la transcripcion.")
        return
    momentos = carpeta / f"momentos_{video_id}.txt"
    momentos.write_text(_extracto(lineas, tramos, capitulos), encoding="utf-8")
    print(f"LEE ESTO ({momentos.stat().st_size} bytes, {criterio}): {momentos.as_posix()}")
