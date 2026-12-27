# Clips-Generator

Generador de clips virales para TikTok y YouTube Shorts mediante la orquestación de distintos agentes de [Claude Code](https://claude.com/claude-code).

Le das un tema (o la URL de un vídeo de YouTube) y te devuelve un MP4 vertical listo para subir, con su título, descripción y hashtags. En la mitad superior va el clip, con subtítulos palabra a palabra. En la inferior, un juego visual que ayuda a retener a la audiencia: una esfera con tres aperturas en la que, cada vez que se escapa una bola, nacen otras dos.

![Fotogramas del clip de ejemplo: arriba la entrevista con subtítulos, abajo la esfera, que empieza con una bola y se va llenando](clips/2026-12-27_142424/clip_1_revision.jpg)

*Doce fotogramas del [clip de ejemplo](clips/2026-12-27_142424/clip_1.mp4) incluido en el repositorio.*

## Cómo funciona

Tres agentes trabajan en cadena. Cada uno toma las decisiones de su parte y deja el resultado en archivos que lee el siguiente. El trabajo mecánico (buscar, descargar subtítulos, cortar, montar) lo hacen scripts de Python.

```mermaid
flowchart LR
    U["/clip-viral tema"] --> A["cazador-tendencias<br/>elige el vídeo"]
    A --> B["selector-clips<br/>elige el momento y el encuadre"]
    B --> C["editor-retencion<br/>monta y revisa"]
    C --> M["clip_1.mp4<br/>+ textos para publicar"]
```

- **No hacen falta claves de API** ni otros servicios de IA: basta con Claude Code.
- **El vídeo original no se guarda.** ffmpeg lee por red solo los segundos del clip.
- **La publicación es manual.** El programa no sube nada a ninguna plataforma.

## Requisitos

- [Claude Code](https://claude.com/claude-code), con acceso a los modelos Opus, Sonnet y Haiku
- Python 3.10 o superior
- Conexión a internet

El proyecto está pensado para Windows. Los agentes llaman a `python.exe`, así que en Linux o macOS habría que cambiar ese comando en `.claude/`.

No hay que instalar nada más: la primera ejecución crea un entorno aislado en `%LOCALAPPDATA%\faceless\venv` con yt-dlp, ffmpeg, deno, NumPy y Pillow. Tarda uno o dos minutos.

## Cómo ejecutarlo

```bash
git clone https://github.com/100472261/Clips-Generator.git
cd Clips-Generator
claude
```

Dentro de Claude Code:

```text
/clip-viral                                              tema libre, 1 clip
/clip-viral inteligencia artificial                      sobre un tema
/clip-viral inteligencia artificial 3                    3 clips del mismo vídeo
/clip-viral https://www.youtube.com/watch?v=XXXXXXXXXXX  de un vídeo concreto
```

Con una URL se omite la búsqueda de tendencias y se pasa directamente a elegir el momento.

Al terminar, el resultado está en `clips/<fecha>_<hora>/`. Los dos archivos que necesitas para publicar son `clip_1.mp4` y `clip_1_publicacion.md`.

## Los agentes

El comando `/clip-viral` ([SKILL.md](.claude/skills/clip-viral/SKILL.md)) hace de orquestador: lanza los agentes en orden, les pasa las rutas de los archivos y resume el resultado. Si el vídeo elegido no sirve, repite con el suplente. Si el editor detecta un problema en el corte, lo devuelve una vez al selector.

| Agente | Modelo | Qué decide |
|---|---|---|
| [cazador-tendencias](.claude/agents/cazador-tendencias.md) | Sonnet | De qué vídeo sale el clip |
| [selector-clips](.claude/agents/selector-clips.md) | Opus | Qué momento se corta y cómo se encuadra |
| [editor-retencion](.claude/agents/editor-retencion.md) | Haiku | Si el montaje final se puede publicar |

### 1. cazador-tendencias

Busca en YouTube entrevistas, podcasts y debates que estén funcionando ahora mismo, y elige un ganador y un suplente.

- Prepara las búsquedas a partir del tema. Si no hay tema, mira en la web de qué se habla esa semana.
- El script puntúa los vídeos sobre todo por **visitas por hora**. También suma que el vídeo rinda por encima del tamaño de su canal y que YouTube muestre qué partes repite la gente.
- Descarta directos en curso, música, vídeos restringidos por edad, en otro idioma o sin subtítulos.
- Comprueba si el creador permite hacer clips. Si no lo encuentra, lo marca como «sin confirmar».

### 2. selector-clips

Encuentra el mejor momento del vídeo y define el corte exacto.

- Lee solo los tramos más prometedores de la transcripción: los que más repite la audiencia o, si no hay ese dato, los minutos con más cruce de frases.
- Compara al menos tres momentos. Busca que enganche en los dos primeros segundos, que se entienda sin ver el resto y que termine en un remate.
- Ajusta el inicio y el final a palabras concretas, para no cortar a nadie a media frase.
- Mira una lámina con cada plano de cámara y elige su encuadre vertical: `recorte` (una persona), `dividido` (dos personas, una al lado de la otra) o `completo` (el plano entero sobre fondo desenfocado).
- Escribe el título, la descripción y los hashtags.

### 3. editor-retencion

Monta el clip final y lo revisa antes de darlo por bueno.

- Une el clip, los subtítulos y el juego de la esfera en un MP4 de 1080x1920 a 30 fps, con el volumen normalizado.
- El script comprueba la resolución, la duración y el audio.
- El agente revisa 12 fotogramas: que no haya caras cortadas y que los subtítulos no las tapen.
- Si un encuadre falla, lo corrige y vuelve a montar, con un máximo de dos correcciones por clip.

## El juego de la esfera

La animación se dibuja entera por código en [bola.py](scripts/bola.py), sin vídeos ni recursos descargados. Antes de dibujar, el script simula hasta 200 partidas y se queda con una de buen ritmo: la primera bola escapa a los pocos segundos y la esfera acaba llena, con unas 55 bolas, justo al final del clip. Cada clip tiene su propio recorrido y sus propios colores.

## Ejemplo incluido

La carpeta [clips/2026-12-27_142424](clips/2026-12-27_142424) contiene una ejecución real, con lo que produjo cada paso. El clip dura 43 segundos y sale de una entrevista de casi hora y media de *The Wild Project* a Alberto Núñez Feijóo.

| Paso | Archivo | Contenido |
|---|---|---|
| 1. Tendencias | [tendencias.json](clips/2026-12-27_142424/tendencias.json) | 11 candidatos con sus cifras y su puntuación |
| 2. Selección | [transcripcion_1YlGArMx_N4.txt](clips/2026-12-27_142424/transcripcion_1YlGArMx_N4.txt) | Transcripción completa, con el segundo y el «calor» de cada línea |
| | [momentos_1YlGArMx_N4.txt](clips/2026-12-27_142424/momentos_1YlGArMx_N4.txt) | Los 6 tramos más repetidos, lo que lee el agente |
| | [video_1YlGArMx_N4.json](clips/2026-12-27_142424/video_1YlGArMx_N4.json) | Datos del vídeo y tiempo de cada palabra |
| | [clip_1.json](clips/2026-12-27_142424/clip_1.json) | La decisión del agente: corte, textos, motivo y encuadres |
| | [clip_1_corte.json](clips/2026-12-27_142424/clip_1_corte.json) | Corte exacto y cambios de cámara detectados |
| | [clip_1_planos.jpg](clips/2026-12-27_142424/clip_1_planos.jpg) | Lámina de los 4 planos, para elegir el encuadre |
| 3. Edición | [clip_1.mp4](clips/2026-12-27_142424/clip_1.mp4) | **El clip final** |
| | [clip_1_revision.jpg](clips/2026-12-27_142424/clip_1_revision.jpg) | Los 12 fotogramas que revisa el agente |
| | [clip_1_publicacion.md](clips/2026-12-27_142424/clip_1_publicacion.md) | **Título, descripción, hashtags y créditos** |

En esta ejecución, la entrevista utilizada no figura entre los candidatos de `tendencias.json`, que recoge otros vídeos sobre el mismo tema.

La búsqueda de tendencias omite los vídeos que ya tienen un clip en `clips/`. Si quieres empezar de cero, borra la carpeta del ejemplo.

## Configuración

Los ajustes están en [config.json](config.json):

| Ajuste | Valor | Para qué sirve |
|---|---|---|
| `idioma` | `"es"` | Idioma de los vídeos y de los subtítulos |
| `busquedas` | 4 búsquedas | Las que se usan si no se indican otras |
| `dias` | `7` | Antigüedad máxima de los vídeos: `1`, `7` o `30` |
| `duracion_minima_video_min` / `duracion_maxima_video_min` | `10` / `240` | Duración del vídeo original, en minutos |
| `solo_creative_commons` | `false` | Buscar solo vídeos con licencia Creative Commons |
| `clip_segundos_min` / `clip_segundos_max` | `20` / `60` | Duración del clip, en segundos |
| `bola_posicion` | `"inferior"` | Mitad en la que va el juego: `"inferior"` o `"superior"` |
| `bola_altura_px` | `960` | Altura del juego, entre 300 y 1200 (el vídeo mide 1920) |
| `subtitulos` | `true` | Mostrar u ocultar los subtítulos |

El modelo y el esfuerzo de cada agente se cambian en la cabecera de su archivo, en `.claude/agents/`. Reinicia Claude Code después para que se apliquen.

## Uso sin agentes

Los scripts también funcionan desde la terminal, en la raíz del proyecto. En ese caso, las decisiones las tomas tú:

```bash
python.exe scripts/faceless.py tendencias --busqueda "podcast entrevista" --dias 7
python.exe scripts/faceless.py analizar clips/<carpeta> <video_id>
# escribe clips/<carpeta>/clip_1.json con el corte y los textos
python.exe scripts/faceless.py cortar clips/<carpeta>/clip_1.json
# mira clip_1_planos.jpg y añade los encuadres ("planos") a clip_1.json
python.exe scripts/faceless.py montar clips/<carpeta>/clip_1.json
```

El formato de `clip_1.json` está explicado en [selector-clips.md](.claude/agents/selector-clips.md). Con `--cc`, `tendencias` busca solo vídeos Creative Commons.

## Estructura del proyecto

```text
.claude/
  skills/clip-viral/SKILL.md   orquestador (/clip-viral)
  agents/                      instrucciones de los tres agentes
scripts/
  faceless.py                  punto de entrada; crea el entorno
  youtube.py                   tendencias, transcripción y momentos
  montaje.py                   corte, encuadre, subtítulos y montaje
  bola.py                      juego de la esfera
  comun.py                     configuración y acceso a YouTube
clips/                         resultados, con un ejemplo
config.json                    ajustes
CLAUDE.md                      instrucciones del proyecto para Claude Code
```

## Problemas frecuentes

- **YouTube falla en todos los vídeos.** Suele bastar con actualizar yt-dlp: `python.exe scripts/faceless.py actualizar`.
- **Ningún candidato pasa los filtros.** Prueba con otras palabras o con más días (`--dias 30`).
- **«Has cambiado inicio o fin».** Al modificar el corte hay que repetir `cortar` antes de `montar`.

## Derechos de autor

Los clips salen de vídeos de otras personas. Que un vídeo sea público no da permiso para reutilizarlo: publicar un clip sin autorización puede acabar en una reclamación o en un aviso de copyright. Cada `clip_N_publicacion.md` incluye los créditos y lo que se sabe de la licencia. Compruébalo antes de publicar o usa solo vídeos Creative Commons (`"solo_creative_commons": true`).

El clip de ejemplo se incluye únicamente para mostrar cómo funciona el programa. Su licencia consta como «sin confirmar», y los derechos de la entrevista pertenecen a sus autores.
