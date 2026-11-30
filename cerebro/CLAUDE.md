# Cerebro de información — instrucciones para Claude

Bóveda Markdown personal (compatible con Obsidian). Al trabajar aquí:

## Estructura
| Carpeta | Qué va |
|---|---|
| `00-Inbox/` | Capturas rápidas sin clasificar. Vaciar periódicamente. |
| `01-Diario/` | Una nota por día: `AAAA-MM-DD.md` (plantilla `diario`). |
| `02-Ideas/` | Ideas sueltas, una por nota. |
| `03-Aprendizajes/` | Lo aprendido de libros, cursos, experiencias. |
| `04-Personas/` | Una nota por contacto. |
| `05-Metas/` | Objetivos con estado y próximos pasos. |
| `06-Recetas-Proyectos/` | Cómo se hizo cada proyecto, paso a paso, para repetirlo igual. |
| `07-Mapas/` | Notas centrales (hubs) que agrupan temas; son las "estrellas" del grafo. |
| `08-Inversiones/` | Una nota por inversión (plantilla `inversion`) + `resumen.md`. |
| `99-Plantillas/` | Plantillas. No editar sin pedirlo. |

## Reglas
1. Nombres de archivo en minúsculas-con-guiones, excepto el diario (fecha).
2. Toda nota empieza con frontmatter YAML: `tipo`, `creado` (AAAA-MM-DD), `etiquetas`.
3. Enlaza notas relacionadas con `[[nombre-nota]]`.
4. Si no sabes dónde va algo → `00-Inbox/`.
5. Al terminar cualquier proyecto con el usuario, crea/actualiza su receta en `06-Recetas-Proyectos/` con la plantilla `receta-proyecto`.
6. Actualiza `INDICE.md` al crear notas nuevas.
7. Toda nota nueva debe enlazar al menos a un mapa de `07-Mapas/` (y el mapa a ella). Así crece el grafo de Obsidian. Crea mapas nuevos cuando aparezca un tema recurrente.
8. Al actualizar precios: rellena `precio-actual` y `actualizado` en cada nota de `08-Inversiones/` y recalcula `resumen.md`.
