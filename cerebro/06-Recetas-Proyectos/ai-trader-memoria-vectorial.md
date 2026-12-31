---
tipo: receta
creado: 2026-12-15
etiquetas: [receta, cripto, ia, trading, python]
---
# Receta: AI trader de criptomonedas con memoria vectorial (paper trading)

Mapas: [[inversiones]] · [[aprendizajes]]

## Petición original
> Construir un AI trader que, antes de comprar un token, recupere de una BD vectorial las operaciones pasadas más parecidas (ganadoras Y perdedoras) y decida con un score determinista. Solo paper trading, reglas de riesgo en código, backtest sin lookahead, CLI, tests, README en español y demo offline.

## Decisiones tomadas
- Código en `ai-trader/` (raíz del repo), paquete `memtrader`. Solo librería estándar de Python 3.11+ (sqlite3, tomllib, urllib), así funciona offline.
- Embedder local por *feature hashing* (tokens de narrativa/social) + features numéricas normalizadas. Interfaces `Embedder` y `MemoryStore` para cambiar a un modelo real o a pgvector/Qdrant.
- Score = media del resultado de los vecinos ponderada por similitud, recortada a [-100, +200]%. Si hay menos de 3 vecinos con similitud ≥ 0,80 → SKIP.
- Riesgo en código: 2%/operación, kill-switch −5% diario, máx. 3 abiertas, máx. 5/día y flags duros (liquidez, top10, holders, ventas del dev).
- Solo `PaperExecutor`. `make_executor("live")` lanza un error.
- El LLM (Claude) es opcional y solo redacta. La decisión ya está fijada por código.
- Datos de ejemplo sintéticos con semilla fija, con 4 arquetipos y un outlier x100.

## Pasos exactos
1. Explorar el repo (no había código; el repo es la bóveda del cerebro).
2. Fase 1: `config.py` + `config.toml`, `models.py`, `embedding.py`, `memory.py` + tests de recuperación y anti-lookahead.
3. Fase 2: `decision.py`, `risk.py`, `execution.py`, `journal.py` + tests de score, outliers, umbral, límites y kill-switch.
4. Fase 3: `ingestion/` (Dexscreener, Birdeye, X, CEX stub, mocks), `sample_data.py`, `narrator.py`, `agent.py`, `backtest.py`, `cli.py` + tests de agente, backtest y CLI.
5. Ejecutar `python -m pytest -q` (21 tests) y `python -m memtrader demo`.
6. README en español con arquitectura, uso, histórico real, riesgos y siguientes pasos.

## Resultado / archivos
- `ai-trader/`: código, `config.toml`, `.env.example`, `README.md`, `tests/`, `data/`.
- Demo: AGENTX → PAPER_BUY; AGENTWHALE → WATCH (flag top10); WOOFMOON → SKIP (el x100 queda recortado); QTOAST → SKIP (sin memoria).
- Backtest sintético: 13 operaciones, 69% win rate, +89 € frente a −104,50 € comprando todo. No es evidencia real.
- Conectados y verificados con las APIs reales: Dexscreener (mercado) y RugCheck (holders, concentración sin pools, mint/freeze authority, rugged). Los dos son gratis y sin clave. Birdeye y X están preparados pero pendientes de clave.

## Conectar APIs reales (15-12-2026)
1. El entorno Default bloquea esos hosts. Se creó el entorno personal `phi.bet`, que permite api.dexscreener.com, public-api.birdeye.so, api.x.com y api.anthropic.com.
2. Dexscreener no necesita clave. Las claves de Birdeye (gratis en bds.birdeye.so, header `X-API-KEY`) y X (Bearer, de pago) se guardan como secretos del entorno, nunca en el código ni en el chat.
3. Birdeye dio "Something went wrong" al registrarse (fallo de su web). Alternativa: el RPC público de Solana, que bloquea `getTokenLargestAccounts` (429). Solución final: RugCheck (api.rugcheck.xyz), sin clave.
4. Al calcular el top10 hay que excluir el pool/AMM (el par de Dexscreener, y `markets`/`knownAccounts` de RugCheck). Si no, sale ~76% falso.
5. Arranque en frío: sin recuerdos no compra, así que la memoria nunca crecería. Solución: modo observación. `scan` anota todos los candidatos y `review` los convierte en recuerdos `observed` con su resultado real neto de costes.
6. Uso: no ejecutar `seed`; `scan` cada hora y `review --hold-hours 24` diario.

## Tarea programada (15-12-2026)
- Tarea "AI trader: escaneo y revisión en papel": cada 4 h, en el entorno `phi.bet`, con una sesión nueva en cada ejecución.
- Pasos: `review --hold-hours 24` → `scan --limit 30` → `metrics` sobre `ai-trader/data/live/memtrader.db`, y después commit + push de la copia comprimida `memtrader.db.gz` a la rama del proyecto.
- La BD se guarda en git porque el contenedor se borra entre sesiones. No usa conectores. Nunca `seed`.
- Gestión: https://claude.ai/code/routines/trig_01FRrJfQhwadyGBh7sBZUU5A

## Reglas de trader (15-12-2026)
- Petición: "haz lo que dé mejores resultados, lo que les funciona a traders que ganan". Respuesta honesta: no existe estrategia garantizada; se implementan prácticas de gestión de riesgo extendidas y se miden en papel.
- Entradas: LP bloqueada ≥90%, sin mint/freeze authority, insiders ≤10 redes, mcap/liq ≤30x, no caída >50% en 1 h, ≥40% compras en 1 h.
- Salidas: SL −30%, TP +100%, 24 h máx., evaluadas en cada `review` con marcas de precio.
- Nuevas features en el embedding (flujo de órdenes, momentum, LP lock, insiders).
- Bug corregido: el mismo token se anotaba varias veces → deduplicado por dirección.

## Presentación para amigos (15-12-2026)
- Presentación del tipo Slides, 15 diapositivas con animación de entrada: https://claude.ai/artifact/B4qVa9qp6qdwHqxxZBaagQ
- Logo: oveja negra en SVG dibujada a mano, en el pie de cada diapositiva junto a «Oveja Negra · Alvaro Vila Gil» y el número de página.
- Estilo: negro #17181C, lana #F4F1E8, acento ámbar #F2A93B; Space Grotesk + Inter.
- Contenido: idea, ganadoras y perdedoras, flujo de 7 pasos, decisiones, riesgo, filtros, modo observación, demo, cuentas necesarias, montaje, prompts 1–4 y riesgos.
- Las diapositivas se generan con un script Python (gen.py) para que el pie sea idéntico en todas.

## Repositorio para compartir (15-12-2026)
- https://github.com/AI-PHI-DESIGN/oveja-negra (privado; el usuario decide si lo hace público o invita a amigos).
- Desde aquí no se pudo crear el repositorio (403/404 de la app de GitHub): lo creó el usuario vacío con https://github.com/new?name=oveja-negra&visibility=private y después se conectó con add_repo.
- Contenido: código (sin data/live ni el cerebro), README con logo, docs/GUIA.md (cuentas, Claude Code, entorno, tarea), docs/PROMPTS.md (prompts 1–5), docs/ARQUITECTURA.md, CLAUDE.md, licencia MIT y assets/oveja-negra.svg.

## Compartir recuerdos (15-12-2026)
- `export-memories --out f.jsonl --alias X` / `import-memories f.jsonl...` (memtrader/sharing.py), formato `oveja-negra/memories/v1`.
- Solo datos de mercado. Deduplicación por dirección del token; se descartan los sintéticos y los inválidos; se conserva `exit_time` (sin lookahead).
- Ahora los recuerdos guardan `meta.address` (observados y en papel) para poder deduplicar.
- En el repo compartido, la carpeta `compartido/<alias>.jsonl`; guía en docs/GUIA.md §8 y prompt 4b.

- Alias del usuario: «mi oveja» → `compartido/mi-oveja.jsonl`. La tarea programada exporta e importa en cada ejecución (paso 5 del prompt) y hace push solo de ese archivo a `main` de oveja-negra.

## Organización del equipo (15-12-2026)
- Presentación «Oveja Negra: cómo nos organizamos» (13 diapositivas, mismo estilo y pie): https://claude.ai/artifact/RUXXvWWfspWv63PE9fQMdm
- Modelo: `oveja-negra` = código común + `compartido/<alias>.jsonl`; cada amigo, una copia privada (Use this template) con su memoria y su tarea.
- Añadidos al repo: CONTRIBUTING.md (normas) y compartido/MIEMBROS.md (lista de alias).
- Decisión: repositorio PÚBLICO (opción B), con los aportes por fork + pull request. GitHub no tiene enlace de invitación para repos privados.
- Añadido: `validate-shared` (CLI), workflow `.github/workflows/comprobar.yml` (tests + validación de compartido/ en cada PR) y plantilla de PR.
- El proxy de GitHub no permite cambiar ajustes del repo: la visibilidad pública y «Template repository» los activa el usuario a mano.

## Dinero real: criterios (15-12-2026)
- Decisión: nada de dinero real hasta cumplir en papel: >100 operaciones cerradas, PnL positivo con costes, mejor que comprar todo y que no hacer nada, estable (mayoría de semanas positivas, ninguna operación >50% del beneficio) y drawdown tolerable.
- Fase 2, solo si se cumplen: cartera Solana dedicada y pequeña, Jupiter con límite de slippage, clave fuera del repo, límites duros, kill-switch, modo semiautomático, en un repo privado. Las ganancias tributan en la renta (España).
- Plan detallado de la fase 2 (documentado en oveja-negra `docs/DINERO-REAL.md`): cartera nueva con 50–100 €, repo privado aparte, clave nunca en código/GitHub/chat, modo semiautomático (confirmas cada compra), Jupiter con límite de slippage, límites duros (2 %, −5 % diario, tope diario y tope total), primer mes comparando real vs papel cada semana y parar si sale mucho peor. Entre amigos: cada uno su cartera y su dinero, nada de fondo común; solo se comparte la memoria.
- La revisión del 22-12-2026 (send_later) incluye la tabla de criterios.
- Aviso diario de nuevos miembros: tarea trig_01UVPdFc8LeZHDeBUNJTnRsj, 20:47 Madrid, notificación push, solo lectura.

## Más datos y tareas que sí guardan (15-12-2026)
- Escaneo cada 30 min: las tareas programadas no bajan de 1 h, así que son dos tareas horarias desfasadas (:09 y :39).
- **Lección clave:** una tarea con «sesión nueva en cada ejecución» NO tiene los repos autorizados → push 403 y todo lo aprendido se pierde (y add_repo no está disponible ahí). Solución: crear una **sesión trabajadora fija** (create_session con el repo como fuente + add_repo del otro repo) y atar las tareas a ella con `persistent_session_id`. Comprobar siempre que la primera ejecución hace push de verdad.
- GeckoTerminal (`api.geckoterminal.com`, sin clave) como segunda fuente: `scan --source todas` (Dexscreener + GeckoTerminal). Gratis solo da los pools de los últimos minutos y unas ~10 peticiones/min (429 si te pasas): pausas de 6 s y saltar si falla. Filtrar pools de >72 h para quitar tokens grandes (WETH, RAY...).
- NO rellenar memoria con historial: lo que sigue activo días después son supervivientes → sesgo de supervivencia, memoria demasiado optimista.

## Todo automatizado con un script (16-12-2026)
- `ai-trader/scripts/ciclo.sh` hace el ciclo entero: pull → review → scan (reintenta una vez tras 30 s si una API falla) → export/import con oveja-negra → metrics → commit y push de los dos repos (hasta 3 intentos; si hay conflicto en la BD, se queda la versión local). Al final imprime un RESUMEN corto y sale con 1 si algo falló.
- Las tareas :09 y :39 (trig_01UtkZjyQr54gW53t2tByxn4 y trig_01NdpVCeErG9VGGKDf3JKpfU) ahora solo ejecutan el script y resumen. Si falta el clon de oveja-negra, lo vuelven a añadir con add_repo.
- **Lección: precios de Dexscreener con liquidez 0.** Muchos pares de pumpswap salen con liquidez 0; su precio suele estar bien, pero a veces es absurdo (+150.000 % en 30 min). Descartarlos todos dejó sin precio a 89 de 120 observaciones y dio 89 falsos −100 % (deshecho enseguida). Regla final: se usa el precio salvo que se aleje más de 100 veces del de entrada; entonces es «no fiable», no se cierra con él, y pasado el doble del tiempo máximo se descarta sin crear recuerdo. Se borraron 5 recuerdos absurdos (Bella, MCM, GEN, CATANA, tetsuo).
- Comprobar siempre un cambio de datos con una ejecución real antes de dejarlo en automático.
- Pendiente: la revisión del 22-12 (trig_01DH9fYVmqjwHTJmMkCB5dS1) vigila las tareas antiguas apagadas; solo se puede cambiar desde su propia conversación.

## Panel en vivo (16-12-2026)
- Panel «Oveja Negra en vivo» (artifact de tipo Data/Dashboard): https://claude.ai/artifact/8ZTQvM5ie1zjAXjZisHwxC
- Muestra: titular del último escaneo, recuerdos reales, % ganadores, tokens en observación, posiciones en papel, resultado en papel, «lo que se mueve ahora» (variación de cada token abierto), últimas decisiones con su motivo, crecimiento de la memoria, filtros que más descartan (24 h) y últimos resultados.
- Datos: `memtrader panel --out f.json` (memtrader/panel.py, solo lee la BD) genera un JSON con 6 partes. `ciclo.sh` lo deja en `ai-trader/data/live/panel.json` (no en /tmp: la herramienta que sube archivos al artifact solo lee dentro del proyecto).
- Cómo se actualiza: la tarea de cada 30 min sube el JSON como asset del artifact, cambia la `source.url` de los 6 datasets con un batch de ArtifactData y borra el asset anterior. La página lee el archivo con un `dash.loader` por dataset.
- «En vivo» = cada 30 min. El panel está siempre disponible, pero no puede pedir precios por su cuenta (los artifacts no llaman a APIs externas). Para precios al segundo haría falta un servidor propio (p. ej. un VPS o Fly.io con un websocket).
- Descubrimiento: el agente no compra porque ningún candidato tiene ≥3 recuerdos con similitud ≥0,80. Es el siguiente punto del diseño del agente.

## Diseño del agente: sombra v2 (16-12-2026)
- Diagnóstico con 191 recuerdos reales: (1) el nombre del token pesaba la mitad del embedding y los nombres no coinciden, así que la similitud rara vez pasaba de 0,5 y con el umbral de 0,80 había 0 compras; (2) aun así la memoria tiene señal: simulando en orden de tiempo, el tercio con mejor score acabó entre +2 y +11 % y el peor en −40 % (la media es −26 %); (3) los filtros duros bloqueaban 177 de 191 tokens y los 14 que pasaban acabaron peor (−50 % frente a −24 %). Muestra de solo unas 20 h: indicativo, no prueba.
- Solución acordada: agente en sombra (memtrader/shadow.py) que decide junto al actual durante una semana. Usa distancia entre cifras de mercado estandarizadas (z-score con los recuerdos ya cerrados), con el texto pesando poco; siempre los 8 más parecidos, sin umbral fijo; veto solo de seguridad (rug, mint/freeze, LP sin bloquear); ratio mínimo de 3/8; máximo 3 abiertas y 5 al día. Sus posiciones van con run_id «sombra» y no crean recuerdos.
- Backtest del v2 con los mismos recuerdos: 3 compras (las 3 perdedoras), 26 WATCH (+58 % de media) y 162 SKIP (−39 %). Demasiado pocos casos: por eso se valida en sombra con datos nuevos y no se ajusta todavía.
- Panel: sección «Duelo» (P1 actual contra P2 sombra), columna Sombra en el registro de jugadas y la tabla de posiciones de la sombra. `metrics` separa los dos agentes.
- Estilo del panel: recreativa de neón (laberinto con una oveja negra pixelada; cada punto es un token abierto). Diseño propio, sin copiar personajes de Pac-Man.

## Presencia social gratuita, sin API de X (16-12-2026)
- El usuario no tiene la API de pago de X (el plan gratuito no sirve para buscar y rascar la web va contra sus normas).
- Sustituto gratuito: el perfil de Dexscreener (`tokens/v1`, campo `info` y `boosts`). Por token: enlaza X, si es una cuenta propia o un post ajeno, Telegram, web, imagen y boosts pagados. Función `social_info()` en ingestion/dexscreener.py; `scan` la aplica a todos los candidatos (Dexscreener y GeckoTerminal) en una petición por cada 30 tokens.
- Se guarda en las señales (nuevos campos de `Signals`), así que entra en los recuerdos. Solo la usa el agente en sombra, como cifras para comparar (no como filtros), cuando haya ≥50 recuerdos con ella; lo desconocido se imputa con la media. El agente actual no cambia (su embedding conserva la dimensión).
- Primera prueba real: de 33 tokens, 23 enlazan X (11 a cuenta propia), 15 web, 23 imagen, 0 Telegram, 0 boosts.
- Si algún día hay API de X de pago: guardar `X_BEARER_TOKEN` como secreto del entorno; el código (XSocialSource) ya está.

## Decisión: calidad antes que cantidad (16-12-2026)
- El usuario prefiere menos tokens y mejor analizados. No se amplía el escáner (más páginas, boosts, trending) si eso puede empeorar el análisis.
- Que un amigo monte su propio agente con las mismas fuentes apenas añade información (mismos tokens, se descartan por repetidos). Para que un amigo lo siga, basta con compartirle el panel desde *Share*.
- Pendiente si algún día se suma alguien: actualizar oveja-negra con el código del 16-12 (arreglo de precios, ciclo.sh, sombra, social, panel) antes de que empiece.

## Tamaño de operación: 100 € (16-12-2026)
- El usuario pidió operaciones de 100 € en vez de 20 €. Se subió la cartera ficticia a 5.000 € (config.toml) manteniendo el 2 % por operación, en vez de arriesgar el 10 % de 1.000 €, para que las reglas de riesgo sigan teniendo sentido (kill-switch diario del 5 % = 250 €).
- Los porcentajes no cambian; los euros se multiplican por 5. Afecta a los dos agentes. Aún no había operaciones cerradas, así que la comparación no se rompe.

## P3: el usuario juega en el duelo (16-12-2026)
- En el «Registro de jugadas» del panel, botones SÍ (la compraría) / NO (pasaría) por token. Se guardan en el artifact en `data/users/me/votos/tokens/<dirección>` (solo los ve el usuario).
- Cada ciclo: la tarea descarga los votos (ArtifactData list con out_dir /tmp/oveja-votos), `ciclo.sh` los mete en la tabla `votes` con `import-votes`, y el panel muestra «P3 · Tú» con compras, ganadas y resultado (100 € por voto SÍ, con el resultado real neto de la observación).
- Anti-trampa: solo cuentan los votos emitidos hasta 2 h después de la jugada; los botones se desactivan pasado ese tiempo.
- Las decisiones guardan ahora la dirección del token (candidate_json.address); las antiguas se cruzan con observations por símbolo y hora.
- Si P3 acierta más que la base, su voto puede convertirse en una señal más para el agente.

- 16-12-2026: el agente en sombra compró COMPANY con liquidez 0 $ (bonding curve de pump.fun, 5 min de vida) y cayó −77 % en 10 min. Ahora la sombra también veta liquidez < risk.min_liquidity_usd, y 0 $ cuenta como desconocida → veto.

## Investigación y datos de los bots serios (16-12-2026)
- No hay ningún agente de memecoins con rentabilidad verificada de forma independiente. Parasol (datos reales): 18 % de aciertos y −4,6 % de media por operación, y peor en real que en papel. tymkow/Memecoin-bot-test: más de 18 estrategias, todas negativas tras costes. CMU: volumen, gráficos y comentarios se manipulan en pump.fun.
- Datos añadidos (−1 = desconocido): unique_buyers_h1 y unique_sellers_h1 (GeckoTerminal), creator_pct y rugcheck_score (RugCheck: creatorBalance/supply y score_normalised), creator_prior_tokens (RugCheck creatorTokens: en la práctica casi siempre vacío).
- El agente en sombra usa cada dato nuevo cuando ≥50 recuerdos lo tienen (lo desconocido se imputa con la media). El embedding del agente principal NO cambia, para no romper la dimensión de la memoria.
- No disponibles gratis: dinero neto que entra (GeckoTerminal no separa el volumen de compras y el de ventas), progreso de graduación de pump.fun (su API no está permitida), compras en paquete en el mismo bloque y carteras «smart money» (necesitan RPC o servicios de pago).

## Protección de entrada (16-12-2026)
- Regla del usuario: «si la entrada se pone en positivo, no se puede perder dinero; como mínimo se vende por lo que se compró».
- Implementado en exits.py (`breakeven = true` en [exits] de config.toml): si alguna marca de precio llegó por encima del precio que cubre costes (entrada × 1,0253, calculado con PaperExecutor: 0,25 % de fee + 1 % de slippage por lado) y el precio vuelve a ese nivel, se vende con «protección de entrada». Se aplica a posiciones en papel (los dos agentes) y a las observaciones de la memoria.
- Límite honesto: el precio se mira cada 30 min; si cae de golpe por debajo entre dos marcas, se vende al precio de la marca y puede haber pérdida (igual que pasa con el stop-loss). En real haría falta una orden en la propia DEX o vigilancia continua.

## Para repetirlo
Pídele a Claude: "Haz un AI trader con memoria vectorial siguiendo `cerebro/06-Recetas-Proyectos/ai-trader-memoria-vectorial.md`".

## Saltos de precio imposibles y recompras (17-12-2026)

- **Problema 1:** Dexscreener a veces da precios absurdos también en pares CON liquidez (GEN +19.000.000 % en 1 h, FROGGER +3.000 millones %). La sombra cerró GEN como take-profit y su saldo pasó a 18,9 millones € (falso).
- **Arreglo:** `DexscreenerSource.prices(..., max_jump=100, max_jump_liquid=1000)`: sin liquidez se rechaza un salto >100x y con liquidez >1000x (devuelve `None` = precio no fiable; `review` no cierra con él). Test: `test_prices_flag_impossible_jumps_even_with_liquidity`.
- **Limpieza de datos (con copia previa de la BD):** borrar `memories` con `outcome_pct >= 99900`, pasar a `discarded` esas `observations`, y anular la posición falsa con `status='anulada'`, `pnl_eur=NULL` (el panel la muestra como "Anulada (precio imposible)" y no cuenta en métricas).
- **Problema 2:** la sombra compraba el mismo token varias veces (MCU x3 → −300 €).
- **Arreglo:** `ShadowAgent._limits_ok(today, address)` bloquea si ya hay posición abierta de la sombra en esa dirección → WATCH "ya hay una posición abierta en este token". Test: `test_shadow_does_not_rebuy_open_token`.
- **Lección:** la protección de entrada solo actúa en cada revisión (30 min): si el token se hunde a 0 entre dos revisiones, se pierde todo igualmente.

## Lección: base de datos demasiado grande y panel colgado (31-12-2026)

- **Síntoma 1:** GitHub rechaza el push (GH001) cuando `memtrader.db` pasa de 100 MB. Reintentar no sirve.
- **Arreglo:** en git solo va `ai-trader/data/live/memtrader.db.gz` (gzip -9 -n; ~17 MB con 130 MB sin comprimir). El `.db` queda como copia de trabajo, ignorado en `.gitignore`. `ciclo.sh` lo descomprime al empezar si falta o si el `.gz` es más nuevo, y lo comprime antes del commit.
- Si ya hay commits locales con el `.db` grande: copia de seguridad, `git reset --soft origin/<rama>`, `git rm --cached -f` del `.db`, añadir el `.gz` y hacer un solo commit (solo si esos commits nunca se subieron).
- **Síntoma 2:** `memtrader panel` se quedaba colgado más de 20 min. Causa: subconsulta correlacionada sobre `price_marks` sin índice (O(n²) con ~100k filas).
- **Arreglo:** índice `idx_price_marks(kind, ref_id, t)` (se crea solo al abrir la BD, en `journal.py`) y la consulta de «última marca» con `GROUP BY` + `JOIN` en `panel.py`. Ahora tarda menos de 1 s.
- Regla: cualquier tabla que crezca cada ciclo y se consulte por (tipo, id) necesita su índice desde el principio.
