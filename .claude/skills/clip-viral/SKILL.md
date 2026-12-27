---
name: clip-viral
description: Orquesta los tres agentes (tendencias, seleccion y edicion) para generar un clip vertical con el juego de la esfera y las bolas a partir de un video viral de YouTube. Usalo cuando el usuario pida generar un clip, un short o lanzar el flujo.
argument-hint: "[tema o URL de YouTube] [numero de clips]"
---

# Flujo de clip viral

Peticion del usuario: $ARGUMENTS

Eres el orquestador. Lanza los agentes con la herramienta Agent, uno detras de otro, porque cada uno necesita lo que produce el anterior. No hagas tu su trabajo. Cuenta al usuario en una linea que ha decidido cada uno.

## Gasto de tokens

- El modelo, el esfuerzo y el color de cada agente estan en su archivo. No pases `model` ni `effort` al lanzarlos.
- El prompt de cada agente es exactamente la plantilla de su paso, rellena. Ya conocen su trabajo, el proyecto y los comandos: no anadas consejos, contexto ni el informe del agente anterior. Anade una linea solo si el usuario ha pedido algo que afecte a ese agente.
- Los datos pasan por archivos. No abras transcripciones, laminas, JSON ni codigo.

## Pasos

1. **cazador-tendencias**
   ```
   Tema: <tema o "libre">
   Solo Creative Commons: <si/no>
   Fecha: <hoy>
   ```
   Devuelve CARPETA, GANADOR y SUPLENTE. Si el usuario ha dado una URL, salta este paso: crea la carpeta `clips/AAAA-MM-DD_HHMMSS` y usa el id de esa URL.
2. **selector-clips**
   ```
   CARPETA: <ruta>
   video_id: <id>
   Clips: <N, 1 por defecto>
   ```
   Si responde NO SIRVE, relanzalo con el SUPLENTE.
3. **editor-retencion**
   ```
   <ruta de cada clip_N.json, una por linea>
   ```
   Si avisa de un problema en el corte, vuelve una sola vez al paso 2 con esa linea anadida.

## Cierre

Comprueba con un solo `ls` que cada MP4 y su `clip_N_publicacion.md` existen. Entrega al usuario:

- enlace al MP4 y a su `clip_N_publicacion.md`
- video de origen, con visitas y visitas por hora, y por que se eligio ese momento
- estado de los derechos segun el agente 1. Si es "sin confirmar", dilo claramente: publicarlo puede acabar en reclamacion o aviso de copyright
- DUDAS del selector y DEFECTOS del editor, si los hay

La subida a TikTok y YouTube la hace el usuario a mano: no publiques nada.
