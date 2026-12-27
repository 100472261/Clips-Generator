# Proyecto Faceless

Genera clips verticales (TikTok / YouTube Shorts) a partir de videos virales de YouTube, con el clip en la mitad superior y, en la inferior, un juego visual para retener a la audiencia: una esfera hueca con 3 aperturas donde cada bola que escapa hace nacer dos. La orquestacion y las decisiones son de Claude Code; no hay otras IA ni claves de API.

- Lanzar el flujo: `/clip-viral [tema o URL] [numero de clips]`
- Orquestador: `.claude/skills/clip-viral/SKILL.md`
- Agentes: `.claude/agents/` (cazador-tendencias -> selector-clips -> editor-retencion)
- Motor: `python.exe scripts/faceless.py {tendencias|analizar|cortar|montar|actualizar}`
- Ajustes: `config.json`. Resultados: `clips/<fecha>/`

## Reglas

- El video original no se guarda nunca: ffmpeg lee por red solo los segundos del clip. No anadas descargas completas.
- El entorno (yt-dlp, ffmpeg, deno) vive en `%LOCALAPPDATA%\faceless\venv`, fuera de OneDrive, y se crea solo.
- Los comandos se ejecutan desde la raiz del proyecto.
- Si YouTube empieza a fallar en todos los videos, lo primero es `python.exe scripts/faceless.py actualizar`.
- Los agentes se comunican por archivos: `tendencias.json`, `momentos_<id>.txt`, `clip_N.json`, `clip_N_corte.json`.
- La publicacion es manual.

## Modelos y gasto de tokens

| Agente | Modelo | Esfuerzo | Color | Por que |
|---|---|---|---|---|
| cazador-tendencias | sonnet | medium | cyan | el script ya ordena por cifras; falta criterio para elegir |
| selector-clips | opus | high | purple | elegir el momento decide si el clip funciona |
| editor-retencion | haiku | medium | green | ejecuta un comando y revisa una lamina |

- Se cambian en la cabecera de `.claude/agents/*.md` (`model`, `effort`, `color`). El proyecto esta en `/mnt/c`: tras editar un agente hay que reiniciar Claude Code para que se aplique.
- El script filtra y los agentes leen solo ese resultado. Si a un agente le falta un dato, anadelo a la salida del script en vez de hacerle leer codigo o archivos grandes.
- Los agentes no cargan este archivo (`omitClaudeMd`): lo que necesiten saber va en su propio `.md`.
