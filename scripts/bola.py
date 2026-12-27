"""Animacion original de retencion: una esfera hueca con 3 aperturas que gira.

Dentro salta una bola. Cada vez que una bola cruza una apertura desaparece y nacen dos
en el centro, asi que la esfera se va llenando hasta el final del clip. Todas las bolas
miden siempre lo mismo. Fondo negro liso, sin estelas, y nada se mueve fuera de la esfera.
Bolas y pared son de colores neon.

Cada bote sale con un angulo y una fuerza al azar. El ritmo no depende solo de lo que mida
la apertura: se regula con `soltura`, la probabilidad de aceptar un bote tal como sale; el
resto de veces se sortea otro que no acabe en una apertura.

Todo se dibuja por codigo (nada descargado). Cada semilla da un recorrido y unos
colores distintos. Primero se simula el clip entero varias veces y se elige la
partida con mejor ritmo: primera fuga pronto y esfera llena, sin colapsar, al final.
"""
import math
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

HUECOS = 3
APERTURA = 30         # grados que mide cada apertura
BOLA = 24             # radio de todas las bolas, para una esfera de radio 360
BOTE_ANGULO = 60      # desvio maximo del bote respecto a la perpendicular, en grados
BOTE_FUERZA = (0.8, 1.3)           # energia de cada bote respecto a la normal
PASOS = 4             # pasos de fisica por fotograma
OBJETIVO = 55         # bolas dentro al acabar el clip: cuantas menos, mas cuesta cada fuga
MAXIMO = 170          # tope de seguridad
INTENTOS = 200       # casi todos se descartan en los primeros segundos
PRIMERA_FUGA = (2.0, 5.0)          # segundos en los que debe escapar la primera bola
MARGEN = 125          # espacio libre por encima y por debajo de la esfera
HALO = 2.4            # tamano del resplandor de una bola respecto a su radio
HILOS = 6             # fotogramas que se dibujan a la vez


# Ordenados por tono, para que la pared pase de uno a otro sin apagarse
NEON = np.array([(255, 30, 70), (255, 95, 0), (255, 235, 0), (57, 255, 20), (0, 255, 170),
                 (0, 225, 255), (40, 110, 255), (170, 40, 255), (255, 20, 220)], float)


def _neon(t, blanco=0.0):
    """Color neon para `t` (ciclico, 0-1), aclarado hacia el blanco en la proporcion `blanco`."""
    x = t % 1 * len(NEON)
    i, k = int(x) % len(NEON), x % 1
    c = NEON[i] * (1 - k) + NEON[(i + 1) % len(NEON)] * k
    return tuple(int(v) for v in c + (255 - c) * blanco)


# ------------------------------------------------------------------ simulacion
def _simular(total, fps, radio, rng, soltura, descartar=True):
    """Una partida completa, con posiciones relativas al centro de la esfera.

    `soltura` va de 0 a 1. Con `descartar` se corta en cuanto se ve que el ritmo no sirve."""
    e = radio / 360
    g, grosor, dt = 950 * e, 16 * e, 1 / fps / PASOS
    medio = math.radians(APERTURA) / 2
    giro = rng.choice([-1, 1]) * rng.uniform(0.35, 0.6)
    fase = rng.uniform(0, 2 * math.pi)
    paso = 2 * math.pi / HUECOS

    pos, vel = np.zeros((0, 2)), np.zeros((0, 2))
    r, tono, energia = (np.zeros(0) for _ in range(3))
    cuadros, sucesos, dentro = [], [], 0

    ts = np.linspace(0.02, 1.8, 60)[:, None]

    def rumbo(p, v, q, eje, abanico):
        """Angulo de salida al azar en `eje` +- `abanico` para una bola en `p` con rapidez `v`."""
        a = eje + rng.uniform(-abanico, abanico, 16)
        if rng.random() < soltura:
            return a[0]
        x, y = p[0] + v * np.cos(a) * ts, p[1] + v * np.sin(a) * ts + g * ts * ts / 2
        fuera = np.hypot(x, y) >= radio - q - grosor / 2
        fuera &= np.maximum.accumulate(~fuera, axis=0)     # solo cuenta tras haber entrado
        i, j = fuera.argmax(0), np.arange(len(a))
        desvio = np.arctan2(y[i, j], x[i, j]) - fase - giro * ts[i, 0]
        desvio -= np.round(desvio / paso) * paso
        return a[np.abs(desvio).argmax() if (np.abs(desvio) < medio).all() else (np.abs(desvio) >= medio).argmax()]

    def nacer(cuantas, tono_madre):
        nonlocal pos, vel, r, tono, energia, dentro
        otros = rng.permutation(np.arange(1, len(NEON)))    # colores distintos al de la madre
        for k in range(cuantas):
            v = rng.uniform(820, 960) * e                  # suficiente para llegar arriba
            dentro += 1
            a = rumbo((0, 0), v, BOLA * e, 0, math.pi)
            pos = np.vstack([pos, [0, 0]])
            vel = np.vstack([vel, [v * math.cos(a), v * math.sin(a)]])
            r = np.append(r, BOLA * e)
            tono = np.append(tono, (tono_madre + otros[k] / len(NEON)) % 1)
            energia = np.append(energia, v * v / 2)

    nacer(1, rng.integers(len(NEON)) / len(NEON))
    for n in range(total):
        cuadros.append((fase, pos.copy(), r.copy(), tono.copy()))
        for _ in range(PASOS):
            fase += giro * dt
            vel[:, 1] += g * dt
            pos += vel * dt

            # Punto de la pared mas cercano: radial, o el canto si la bola esta ante una apertura
            d, ang = np.hypot(*pos.T), np.arctan2(pos[:, 1], pos[:, 0])
            k = np.round((ang - fase) / paso)
            desvio = ang - fase - k * paso
            canto = fase + k * paso + np.where(desvio < 0, -medio, medio)
            ap = np.where(np.abs(desvio) < medio, canto, ang)
            dif = pos - radio * np.stack([np.cos(ap), np.sin(ap)], 1)
            lejos = np.maximum(np.hypot(*dif.T), 1e-6)
            normal = dif / lejos[:, None]
            entra = r + grosor / 2 - lejos
            vn = (vel * normal).sum(1)
            toca = entra > 0
            pos[toca] += (normal * entra[:, None])[toca]
            bota = toca & (vn < 0)
            # Bote al azar: angulo y fuerza nuevos cada vez, sin que ninguna llegue a pararse
            for i in np.flatnonzero(bota):
                empuje = energia[i] * rng.uniform(*BOTE_FUERZA) + g * pos[i, 1]
                v = math.sqrt(2 * max(empuje, energia[i] * 0.08))
                a = rumbo(pos[i], v, r[i], math.atan2(normal[i, 1], normal[i, 0]), math.radians(BOTE_ANGULO))
                vel[i] = v * math.cos(a), v * math.sin(a)

            # La que ha cruzado del todo una apertura desaparece y nacen dos
            idas = np.flatnonzero(d > radio + r + grosor / 2)
            for i in idas:
                dentro -= 1
                sucesos.append((n + 1, tono[i]))
                nacer(2 if dentro < MAXIMO else 1, tono[i])
            if len(idas):
                pos, vel, r, tono, energia = (
                    np.delete(x, idas, 0) for x in (pos, vel, r, tono, energia))
        if descartar:
            if (not sucesos and n > PRIMERA_FUGA[1] * fps) or (sucesos and sucesos[0][0] < PRIMERA_FUGA[0] * fps):
                break
            if dentro >= MAXIMO or (n > total * 0.6 and dentro < 4):
                break
    return {"medio": medio, "grosor": grosor, "cuadros": cuadros, "sucesos": sucesos, "dentro": dentro}


def _mejor_partida(total, fps, radio, semilla):
    mejor, nota_mejor, soltura = None, math.inf, 0.3
    ideal = math.log(OBJETIVO) / total
    for i in range(INTENTOS):
        s = _simular(total, fps, radio, np.random.default_rng([semilla, i]), soltura)
        n = len(s["cuadros"])
        if n == total and s["dentro"] < MAXIMO:
            nota = abs(math.log(s["dentro"] / OBJETIVO))
            if nota < nota_mejor:
                mejor, nota_mejor = s, nota
            if nota < 0.45:
                break
        if n > total * 0.6 or s["dentro"] >= MAXIMO:
            # Se lleno pronto: menos soltura. Se quedo corta: mas.
            ritmo = math.log(s["dentro"] + 0.5) / n
            soltura = min(1.0, max(0.02, soltura * min(1.5, max(0.6, (ideal / ritmo) ** 0.8))))
    return mejor or _simular(total, fps, radio, np.random.default_rng(semilla), soltura, descartar=False)


# ---------------------------------------------------------------------- dibujo
@lru_cache(4096)
def _bola(tono, r):
    """Bola neon de radio `r`: centro casi blanco, borde saturado y resplandor alrededor."""
    m = math.ceil(r * HALO)
    y, x = np.mgrid[-m:m, -m:m] + 0.5
    d = np.hypot(x, y) / r
    blanco = np.clip(1 - d / 0.85, 0, 1)[..., None] ** 0.8 * 0.85
    color = np.array(_neon(tono), float)
    halo = np.clip((HALO - d) / (HALO - 1), 0, 1) ** 2.2 * 0.6
    borde = np.clip((1 - d) * r + 0.5, 0, 1)               # canto suave de un pixel
    px = np.dstack([color + (255 - color) * blanco, (borde + (1 - borde) * halo) * 255])
    return Image.fromarray(px.astype(np.uint8), "RGBA")


def _anillo(radio, grosor, medio):
    """Dos mascaras de la pared con sus aperturas (una centrada en el angulo 0): el tubo de
    color con su resplandor, y el filamento casi blanco que lleva dentro."""
    lado = int(radio + MARGEN - 10) * 2
    c, paso, abre = lado, 360 / HUECOS, math.degrees(medio)

    def arcos(g):
        m = Image.new("L", (lado * 2, lado * 2))
        d, ext = ImageDraw.Draw(m), (radio + g / 2) * 2
        for k in range(HUECOS):
            a, b = k * paso + abre, (k + 1) * paso - abre
            d.arc([c - ext, c - ext, c + ext, c + ext], a, b, fill=255, width=int(g * 2))
            for x in (a, b):                               # cantos redondeados
                px, py = c + radio * 2 * math.cos(math.radians(x)), c + radio * 2 * math.sin(math.radians(x))
                d.ellipse([px - g, py - g, px + g, py + g], fill=255)
        return m.resize((lado, lado), Image.LANCZOS)

    tubo = arcos(grosor)
    luz = ImageChops.add(tubo.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.7)),
                         tubo.filter(ImageFilter.GaussianBlur(32)).point(lambda v: int(v * 0.9)))
    return ImageChops.lighter(tubo, luz), arcos(grosor * 0.4).filter(ImageFilter.GaussianBlur(1.5))


def _disco(ancho, alto, cx, cy, radio):
    """Mascara del interior de la esfera: lo que asoma por una apertura no se dibuja."""
    m = Image.new("L", (ancho * 2, alto * 2))
    ImageDraw.Draw(m).ellipse([(cx - radio) * 2, (cy - radio) * 2, (cx + radio) * 2, (cy + radio) * 2], fill=255)
    return m.resize((ancho, alto), Image.LANCZOS)


def fotogramas(total, ancho, alto, fps, semilla):
    """Simula ya la partida y devuelve un generador de `total` fotogramas RGB de ancho x alto."""
    radio = min(alto / 2 - MARGEN, ancho * 0.42)
    return _dibujar(_mejor_partida(total, fps, radio, semilla), ancho, alto, fps, radio)


def _dibujar(s, ancho, alto, fps, radio):
    cx, cy, e = ancho / 2, alto / 2, radio / 360
    tono0 = s["cuadros"][0][3][0] + 0.5
    tubo, filamento = _anillo(radio, s["grosor"], s["medio"])
    disco = _disco(ancho, alto, cx, cy, radio + s["grosor"] / 2)

    def cuadro(n):
        fase, pos, r, tono = s["cuadros"][n]
        esfera = Image.new("RGB", (ancho, alto))
        for mascara, blanco in ((tubo, 0), (filamento, 0.8)):
            giro = mascara.rotate(-math.degrees(fase), Image.BILINEAR)
            esfera.paste(_neon(tono0 + n / fps * 0.02, blanco), (int(cx - giro.width / 2), int(cy - giro.height / 2)), giro)

        im = esfera.copy()
        d = ImageDraw.Draw(im)
        for inicio, t in s["sucesos"]:                     # onda en el centro con cada nacimiento
            edad = (n - inicio) / fps
            if 0 <= edad < 0.35:
                k = edad / 0.35
                q = (20 + 75 * k) * e
                d.ellipse([cx - q, cy - q, cx + q, cy + q], outline=_neon(t, 0.2), width=max(1, int(9 * e * (1 - k))))

        for (x, y), q, t in zip(pos, r, tono):
            q = max(2, round(q))
            sprite = _bola(t, q)
            m = sprite.width // 2
            im.paste(sprite, (round(cx + x - m), round(cy + y - m)), sprite)
        return Image.composite(im, esfera, disco).tobytes()

    with ThreadPoolExecutor(HILOS) as hilos:               # en orden y con pocos en espera, por la memoria
        cola = deque()
        for n in range(len(s["cuadros"])):
            cola.append(hilos.submit(cuadro, n))
            if len(cola) > HILOS * 3:
                yield cola.popleft().result()
        while cola:
            yield cola.popleft().result()
