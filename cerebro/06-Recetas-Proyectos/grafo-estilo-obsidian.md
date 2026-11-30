---
tipo: receta
creado: 2026-11-30
etiquetas: [receta, cerebro, obsidian]
---
# Receta: grafo de notas estilo Obsidian (vídeo "segundo cerebro")

## Petición original
> Captura de un vídeo de TikTok ("obsidian claude code") mostrando el grafo de Obsidian: "Quiero que me hagas esto".

## Decisiones tomadas
- El grafo lo dibuja Obsidian solo; el trabajo es que las notas estén enlazadas con `[[...]]`.
- Notas "mapa" en `07-Mapas/` = los centros con muchas líneas.
- `.obsidian/graph.json` y `appearance.json` dejan el grafo con tema oscuro, mapas en blanco y metas en color.

## Pasos exactos
1. Crear `07-Mapas/` con metas, ideas, aprendizajes, personas, diario, finanzas.
2. Cada nota enlaza a su mapa y el mapa a la nota.
3. Configurar `.obsidian/graph.json` y `.obsidian/appearance.json`.
4. Añadir la regla 7 a `cerebro/CLAUDE.md`.
5. El usuario descarga el repositorio, abre `cerebro/` en Obsidian ("Abrir carpeta como bóveda") y pulsa Ctrl/Cmd+G.

## Para repetirlo
"Hazme el grafo estilo Obsidian siguiendo `cerebro/06-Recetas-Proyectos/grafo-estilo-obsidian.md`".
