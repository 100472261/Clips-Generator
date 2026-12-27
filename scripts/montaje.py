"""Segunda mitad del agente 2 (cortar) y agente 3 (montar).

ffmpeg lee por red unicamente los segundos del clip; el video original nunca se
guarda en disco. Lo unico que se escribe es el clip final y laminas de revision.
"""
import re
import subprocess
import tempfile
import textwrap
import unicodedata
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from bola import fotogramas
from comun import FFMPEG, ErrorFaceless, config, escribir_json, extraer, leer_json

W, H, FPS = 1080, 1920, 30
PW, PH = 480, 270               # tamano de analisis de planos
PROTOCOLOS = ("[protocol^=m3u8]", "[protocol=https]")
MODOS = ("recorte", "completo", "dividido")


# ------------------------------------------------------------------ utilidades
def _clip(ruta):
    if not re.fullmatch(r"clip_\d+", ruta.stem):
        raise ErrorFaceless("El archivo debe llamarse clip_1.json, clip_2.json...")
    c = leer_json(ruta)
    faltan = [k for k in ("video_id", "inicio", "fin", "titulo", "descripcion", "hashtags") if k not in c]
    if faltan:
        raise ErrorFaceless(f"Faltan campos en {ruta.name}: {', '.join(faltan)}")
    return c, leer_json(ruta.with_name(f"video_{c['video_id']}.json"))


def _entradas(video_id, altura, protocolo, inicio, dur, audio):
    """Argumentos -i de ffmpeg apuntando directamente a la emision de YouTube."""
    v = f"bv[height<={altura}][vcodec^=avc1]{protocolo}/bv[height<={altura}]{protocolo}"
    d = extraer(video_id, format=f"({v})+(ba{protocolo}/ba)" if audio else v)
    args = []
    for f in d.get("requested_formats") or [d]:
        cab = "".join(f"{k}: {x}\r\n" for k, x in (f.get("http_headers") or {}).items())
        args += ["-headers", cab, "-ss", f"{inicio:.3f}", "-t", f"{dur + 0.5:.3f}", "-i", f["url"]]
    return args


def _sin_urls(texto):
    return re.sub(r"https?://\S+", "<url>", texto)[-700:]


def _lamina(imagenes, columnas, ruta):
    w, h = imagenes[0].size
    filas = -(-len(imagenes) // columnas)
    hoja = Image.new("RGB", (columnas * w, filas * h), (20, 20, 20))
    for i, im in enumerate(imagenes):
        hoja.paste(im, (i % columnas * w, i // columnas * h))
    hoja.save(ruta, quality=85)


# --------------------------------------------------------------------- cortar
def _norma(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    return re.sub(r"[^\w*]", "", "".join(x for x in s if not unicodedata.combining(x)))


def _localizar(palabras, frase, cerca, final):
    """Segundo exacto en que empieza (o acaba) `frase`, buscando a +-20 s de `cerca`."""
    busca = [n for n in map(_norma, str(frase).split()) if n]
    zona = [p for p in palabras if abs(p[0] - cerca) <= 20 and _norma(p[2])]
    textos = [_norma(p[2]) for p in zona]
    aciertos = [i for i in range(len(zona) - len(busca) + 1) if textos[i:i + len(busca)] == busca] if busca else []
    if not aciertos:
        raise ErrorFaceless(f"No encuentro '{frase}' cerca del segundo {cerca:.0f}. Copia las palabras "
                            "tal cual salen en la transcripcion.")
    i = min(aciertos, key=lambda i: abs(zona[i][0] - cerca))
    return zona[i + len(busca) - 1][0] + 0.06 if final else zona[i][0]


def _ajustar(c, video, cfg):
    """Encaja el corte en limites de palabra para no empezar ni acabar a medias."""
    try:
        inicio, fin = float(c["inicio"]), float(c["fin"])
    except (TypeError, ValueError):
        raise ErrorFaceless("inicio y fin deben ser segundos (numeros).")
    if c.get("primeras_palabras"):
        inicio = _localizar(video["palabras"], c["primeras_palabras"], inicio, False)
    if c.get("ultimas_palabras"):
        fin = _localizar(video["palabras"], c["ultimas_palabras"], fin, True)
    dentro = [p for p in video["palabras"] if p[0] >= inicio - 0.01 and p[0] < fin - 0.05]
    if not dentro:
        raise ErrorFaceless("No hay dialogo entre inicio y fin.")
    antes = [p for p in video["palabras"] if p[0] < dentro[0][0]]
    despues = [p for p in video["palabras"] if p[0] > dentro[-1][0]]
    inicio = max(0, dentro[0][0] - 0.12, antes[-1][1] - 0.05 if antes else 0)
    fin = min(video["duracion"], dentro[-1][1] + 0.35, despues[0][0] if despues else 1e9)
    fin = max(fin, dentro[-1][0] + 0.2)
    dur = fin - inicio
    if not cfg["clip_segundos_min"] <= dur <= cfg["clip_segundos_max"]:
        raise ErrorFaceless(f"El corte dura {dur:.1f} s y debe durar entre {cfg['clip_segundos_min']} "
                            f"y {cfg['clip_segundos_max']} s. Cambia inicio o fin.")
    arreglos = {_norma(k): v for k, v in (c.get("correcciones") or {}).items()}
    corregidas = []
    for a, b, w in dentro:
        nuevo = arreglos.get(_norma(w), w)
        if nuevo != w and w[-1] in ".,?!" and nuevo[-1:] not in ".,?!":
            nuevo += w[-1]
        if nuevo.strip(".,?! "):      # correccion vacia = quitar la palabra
            corregidas.append((a, b, nuevo))
    return round(inicio, 3), round(fin, 3), corregidas


def _planos(video_id, inicio, dur):
    """Detecta cambios de camara y agrupa los que son el mismo encuadre (A, B, C...)."""
    error = ""
    for protocolo in PROTOCOLOS:
        entradas = _entradas(video_id, 360, protocolo, inicio, dur, audio=False)
        with tempfile.TemporaryFile() as log:
            p = subprocess.Popen(
                [FFMPEG, "-hide_banner", "-loglevel", "error", *entradas, "-t", f"{dur:.3f}", "-an", "-vf",
                 f"fps={FPS},scale={PW}:{PH}:force_original_aspect_ratio=decrease,pad={PW}:{PH}:-1:-1",
                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=log)
            escenas, previa, n = [], None, 0
            while len(datos := p.stdout.read(PW * PH * 3)) == PW * PH * 3:
                cuadro = np.frombuffer(datos, np.uint8).reshape(PH, PW, 3)
                mini = cuadro[::10, ::10].astype(np.int16)
                if previa is None or (np.abs(mini - previa).mean() > 16 and n - escenas[-1]["n"] >= 6):
                    escenas.append({"n": n, "mini": mini, "img": cuadro})
                elif n - escenas[-1]["n"] == 12:      # ya asentada la imagen
                    escenas[-1].update(mini=mini, img=cuadro)
                previa, n = mini, n + 1
            p.wait()
            log.seek(0)
            error = _sin_urls(log.read().decode("utf-8", "replace"))
        if n >= dur * FPS * 0.9:
            break
    else:
        raise ErrorFaceless(f"No se ha podido leer el fragmento: {error}")

    grupos = []
    for e in escenas:
        for g in grupos:
            if np.abs(e["mini"] - g["mini"]).mean() < 20:
                e["plano"] = g["plano"]
                break
        else:
            e["plano"] = chr(65 + len(grupos)) if len(grupos) < 26 else "Z"
            if len(grupos) < 26:
                grupos.append(e)
    return escenas, grupos


def cortar(ruta):
    cfg = config()
    c, video = _clip(ruta)
    inicio, fin, dentro = _ajustar(c, video, cfg)
    escenas, grupos = _planos(c["video_id"], inicio, fin - inicio)
    corte = {"inicio": inicio, "fin": fin,
             "escenas": [{"desde": e["n"] / FPS, "plano": e["plano"]} for e in escenas]}
    ruta_corte = ruta.with_name(f"{ruta.stem}_corte.json")
    if c.get("planos") and (not ruta_corte.exists() or leer_json(ruta_corte) != corte):
        del c["planos"]          # las letras ya no significan lo mismo
        escribir_json(ruta, c)
        print("AVISO: el corte ha cambiado; se han borrado los 'planos' anteriores del JSON.")
    escribir_json(ruta_corte, corte)

    fuente = ImageFont.load_default(34)
    vistas = []
    for g in grupos:
        im = Image.fromarray(g["img"]).resize((PW * 2, PH * 2))
        d = ImageDraw.Draw(im)
        for k in range(1, 10):
            x = PW * 2 * k // 10
            d.line([x, 0, x, PH * 2], fill=(255, 255, 0) if k == 5 else (170, 170, 170), width=1)
            d.text((x + 3, PH * 2 - 28), f"0.{k}", font=ImageFont.load_default(20), fill="yellow")
        d.rectangle([0, 0, 150, 44], fill="black")
        d.text((8, 2), f"Plano {g['plano']}", font=fuente, fill="yellow")
        vistas.append(im)
    lamina = ruta.with_name(f"{ruta.stem}_planos.jpg")
    _lamina(vistas, 1 if len(vistas) == 1 else 2, lamina)

    print(f"CORTE: {inicio:.2f} -> {fin:.2f} s ({fin - inicio:.1f} s)")
    print("TEXTO EXACTO:", " ".join(p[2] for p in dentro))
    print(f"PLANOS: {', '.join(g['plano'] for g in grupos)} ({len(escenas)} escenas) -> {lamina.as_posix()}")
    print("Mira la lamina y rellena 'planos' en el JSON con un encuadre para cada letra.")


# --------------------------------------------------------------------- montar
def _asseg(t):
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def _limpio(s):
    return str(s).replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def _subtitulos(palabras, inicio, dur, y0, alto_video, cfg):
    y_sub = y0 + int(alto_video * 0.86)
    lineas = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Sub,Arial Black,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,3,5,40,40,40,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    def evento(a, b, estilo, texto):
        lineas.append(f"Dialogue: 0,{_asseg(a)},{_asseg(b)},{estilo},,0,0,0,,{texto}")

    if cfg["subtitulos"]:
        grupos, g = [], []
        for p in palabras:
            if g and (len(g) == 3 or p[0] - g[-1][1] > 0.6 or len(" ".join(q[2] for q in g + [p])) > 17
                      or g[-1][2][-1] in ".?!"):
                grupos.append(g)
                g = []
            g.append(p)
        grupos.append(g)
        for k, g in enumerate(grupos):
            sig = grupos[k + 1][0][0] if k + 1 < len(grupos) else inicio + dur
            for i, p in enumerate(g):
                a = p[0] - inicio
                b = (g[i + 1][0] if i + 1 < len(g) else min(sig, p[1] + 0.25)) - inicio
                texto = " ".join((r"{\c&H00E5FF&\fscx108\fscy108}%s{\r}" if j == i else "%s")
                                 % _limpio(q[2]).upper() for j, q in enumerate(g))
                if b > a:
                    evento(a, min(b, dur), "Sub", rf"{{\pos({W // 2},{y_sub})}}{texto}")
    return "\n".join(lineas)


def _encuadres(c, corte):
    """Valida c['planos'] y devuelve [(desde, hasta, encuadre)] cubriendo todo el clip."""
    planos, tramos = c.get("planos") or {}, []
    dur = corte["fin"] - corte["inicio"]
    for letra in sorted({e["plano"] for e in corte["escenas"]}):
        p = planos.get(letra)
        if not isinstance(p, dict) or p.get("modo") not in MODOS:
            raise ErrorFaceless(f"Falta el encuadre del plano {letra} en 'planos' (modo: {', '.join(MODOS)}).")
        if "arriba" in p and "abajo" in p:      # nombres de los clips antiguos
            p = planos[letra] = {"izquierda": p["arriba"], "derecha": p["abajo"], **p}
        for k in {"recorte": ["centro"], "completo": [], "dividido": ["izquierda", "derecha"]}[p["modo"]]:
            if not isinstance(p.get(k), (int, float)) or not 0 <= p[k] <= 1:
                raise ErrorFaceless(f"El plano {letra} necesita '{k}' entre 0 y 1.")
    for i, e in enumerate(corte["escenas"]):
        hasta = corte["escenas"][i + 1]["desde"] if i + 1 < len(corte["escenas"]) else dur + 1
        tramos.append((e["desde"], hasta, planos[e["plano"]]))
    return tramos


def _filtro_video(tramos, alto):
    """Una capa por modo usado; cada una se activa solo en sus tramos."""
    medio = 0.5 / FPS     # margen de medio fotograma: el cambio cae justo en el corte

    def recorte(nombre, modo, campo, ancho):
        expr = "0.5"
        for a, _, p in tramos:       # el ultimo tramo iniciado es el que manda
            if p["modo"] == modo:
                expr = f"if(gte(t,{a - medio:.4f}),{p[campo]},{expr})"
        return (f"[{nombre}]scale={ancho}:{alto}:force_original_aspect_ratio=increase,"
                f"crop={ancho}:{alto}:'min(max(iw*({expr})-ow/2,0),iw-ow)':'(ih-oh)*0.4',setsar=1")

    usados = [m for m in ("completo", "recorte", "dividido") if any(p["modo"] == m for _, _, p in tramos)]
    f = [f"[0:v]setpts=PTS-STARTPTS,fps={FPS},split={len(usados)}" + "".join(f"[e_{m}]" for m in usados)]
    if "completo" in usados:
        f += ["[e_completo]split[c1][c2]",
              f"[c1]scale=270:{alto // 4 // 2 * 2}:force_original_aspect_ratio=increase,crop=270:{alto // 4 // 2 * 2},"
              f"gblur=sigma=9,scale={W}:{alto},eq=brightness=-0.12,setsar=1[cf]",
              f"[c2]scale={W}:{alto}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[cv]",
              "[cf][cv]overlay=(W-w)/2:(H-h)/2[k_completo]"]
    if "recorte" in usados:
        f.append(recorte("e_recorte", "recorte", "centro", W) + "[k_recorte]")
    if "dividido" in usados:
        f += ["[e_dividido]split[d1][d2]",
              recorte("d1", "dividido", "izquierda", W // 2) + "[da]",
              recorte("d2", "dividido", "derecha", W // 2) + "[db]",
              f"[da][db]hstack,drawbox={W // 2 - 2}:0:4:{alto}:color=white@0.85:t=fill[k_dividido]"]
    actual = f"k_{usados[0]}"
    for m in usados[1:]:
        cuando = "+".join(f"between(t,{a - medio:.4f},{b - medio:.4f})" for a, b, p in tramos if p["modo"] == m)
        f.append(f"[{actual}][k_{m}]overlay=0:0:enable='{cuando}'[m_{m}]")
        actual = f"m_{m}"
    return f, actual


@lru_cache(None)
def _codificador():
    prueba = subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "color=s=640x640:d=0.2",
                             "-pix_fmt", "yuv420p", "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
    if prueba.returncode == 0:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def montar(ruta):
    cfg = config()
    c, video = _clip(ruta)
    corte = leer_json(ruta.with_name(f"{ruta.stem}_corte.json"))
    inicio, fin, palabras = _ajustar(c, video, cfg)
    if abs(inicio - corte["inicio"]) > 0.01 or abs(fin - corte["fin"]) > 0.01:
        raise ErrorFaceless("Has cambiado inicio o fin: vuelve a ejecutar 'cortar' antes de 'montar'.")
    dur = fin - inicio
    tramos = _encuadres(c, corte)

    alto_bola = int(cfg["bola_altura_px"]) // 4 * 4
    if not 300 <= alto_bola <= 1200:
        raise ErrorFaceless("bola_altura_px debe estar entre 300 y 1200.")
    if cfg["bola_posicion"] not in ("inferior", "superior"):
        raise ErrorFaceless("bola_posicion debe ser 'inferior' o 'superior'.")
    alto_video = H - alto_bola
    arriba = cfg["bola_posicion"] == "superior"

    filtros, final = _filtro_video(tramos, alto_video)
    pila = f"[2:v][{final}]" if arriba else f"[{final}][2:v]"
    linea = alto_bola if arriba else alto_video
    filtros += [f"{pila}vstack,drawbox=0:{linea - 3}:{W}:6:color=white@0.85:t=fill,ass=subs.ass,format=yuv420p[v]",
                "[1:a]asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,"
                f"afade=t=out:st={max(0, dur - 0.25):.3f}:d=0.25[a]"]

    destino = ruta.with_suffix(".mp4")
    total = int(np.ceil(dur * FPS)) + 2
    semilla = zlib.crc32(f"{c['video_id']}{inicio}".encode())
    with tempfile.TemporaryDirectory(prefix="faceless_") as tmp:
        tmp = Path(tmp)
        (tmp / "subs.ass").write_text(
            _subtitulos(palabras, inicio, dur, alto_bola if arriba else 0, alto_video, cfg), encoding="utf-8")
        for protocolo in PROTOCOLOS:
            animacion = fotogramas(total, W, alto_bola, FPS, semilla)     # antes de abrir la red: tarda unos segundos
            orden = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                     *_entradas(c["video_id"], 1080, protocolo, inicio, dur, audio=True),
                     "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{alto_bola}", "-r", str(FPS), "-i", "-",
                     "-filter_complex", ";".join(filtros), "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
                     "-r", str(FPS), *_codificador(), "-c:a", "aac", "-b:a", "192k",
                     "-movflags", "+faststart", "clip.mp4"]
            with open(tmp / "log.txt", "wb") as log:
                p = subprocess.Popen(orden, stdin=subprocess.PIPE, stderr=log, cwd=tmp)
                try:
                    for cuadro in animacion:
                        p.stdin.write(cuadro)
                    p.stdin.close()
                except OSError:      # ffmpeg ya ha terminado (con error o por llegar a -t)
                    pass
                p.wait()
            error = _sin_urls((tmp / "log.txt").read_text("utf-8", "replace"))
            if p.returncode == 0:
                break
        else:
            raise ErrorFaceless(f"ffmpeg ha fallado: {error}")
        informe = _verificar(tmp / "clip.mp4", dur, corte["escenas"],
                             (alto_bola if arriba else 0, alto_video), ruta.with_name(f"{ruta.stem}_revision.jpg"))
        destino.write_bytes((tmp / "clip.mp4").read_bytes())

    etiquetas = " ".join("#" + re.sub(r"\W", "", str(h)) for h in c["hashtags"])
    credito = f"Fuente: {video['canal']} - {video['titulo']} ({video['url']})"
    ruta.with_name(f"{ruta.stem}_publicacion.md").write_text(textwrap.dedent("""\
        # Textos para publicar

        ## YouTube Shorts
        **Titulo:** {titulo}

        **Descripcion:**
        {descripcion}

        {credito}

        {etiquetas}

        ## TikTok
        {titulo} {etiquetas}
        Creditos: {canal}

        ## Derechos
        Licencia del original: {licencia}
        """).format(titulo=c["titulo"], descripcion=c["descripcion"], credito=credito, etiquetas=etiquetas,
                    canal=video["canal"], licencia=video["licencia"]), encoding="utf-8")
    print(f"CLIP: {destino.as_posix()} ({destino.stat().st_size / 1e6:.1f} MB)")
    print(informe)


def _verificar(mp4, dur, escenas, zona, lamina):
    """Comprueba el archivo final decodificandolo entero, no solo leyendo la cabecera."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(mp4), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    cuadros = [int(x) for x in re.findall(r"frame=\s*(\d+)", r)]
    volumen = re.search(r"mean_volume: (-?[\d.]+|-inf)", r)
    fallos = []
    if f"{W}x{H}" not in r:
        fallos.append("resolucion incorrecta")
    if not cuadros or abs(cuadros[-1] - dur * FPS) > 5:
        fallos.append(f"faltan fotogramas ({cuadros[-1] if cuadros else 0} de {dur * FPS:.0f})")
    if not volumen or volumen[1] == "-inf" or float(volumen[1]) < -40:
        fallos.append("sin audio audible")
    if fallos:
        raise ErrorFaceless("El clip no pasa la verificacion: " + "; ".join(fallos))

    # Lamina: 12 fotogramas repartidos entre los planos y, dentro de cada plano, los mas distintos
    # entre si. Asi salen los gestos extremos, que es cuando una cara se sale del encuadre.
    w, h, ritmo = 300, 534, 4
    crudo = subprocess.run([FFMPEG, "-loglevel", "error", "-i", str(mp4), "-vf", f"fps={ritmo},scale={w}:{h}",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    todos = np.frombuffer(crudo, np.uint8).reshape(-1, h, w, 3)
    a, b = int(zona[0] * h / H), int((zona[0] + zona[1] * 0.55) * h / H)     # altura de las cabezas
    minis = todos[:, a:b:4, ::4].astype(np.int16)
    letras = [[e["plano"] for e in escenas if e["desde"] <= (k + 0.55) / ritmo][-1] for k in range(len(todos))]
    elegidos, cola = [], {}
    for letra in dict.fromkeys(letras):
        quedan = [k for k in range(len(todos)) if letras[k] == letra]
        orden, lejos = [quedan[min(2, len(quedan) - 1)]], np.full(len(quedan), np.inf)
        while len(orden) < min(12, len(quedan)):
            lejos = np.minimum(lejos, np.abs(minis[quedan] - minis[orden[-1]]).mean(axis=(1, 2, 3)))
            orden.append(quedan[int(lejos.argmax())])
        cola[letra] = orden
    while len(elegidos) < 12 and any(cola.values()):      # por turnos: uno de cada plano
        elegidos += [orden.pop(0) for orden in cola.values() if orden][:12 - len(elegidos)]
    vistas = []
    for k in sorted(elegidos):
        t, plano = k / ritmo, letras[k]
        im = Image.fromarray(todos[k])
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 92, 26], fill="black")
        d.text((5, 1), f"{plano} {t:.1f}s", font=ImageFont.load_default(20), fill="yellow")
        vistas.append(im)
    _lamina(vistas, 6, lamina)
    return (f"VERIFICADO: {W}x{H}, {cuadros[-1]} fotogramas, {dur:.1f} s, volumen medio {volumen[1]} dB\n"
            f"REVISION: {lamina.as_posix()}")
