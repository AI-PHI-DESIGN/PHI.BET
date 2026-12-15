# memtrader: AI trader de criptomonedas con memoria vectorial (SOLO paper trading)

> **Aviso.** Esta versión **no opera con dinero real**: no tiene claves privadas, no firma transacciones y no envía nada a ninguna red. Los datos de ejemplo son **sintéticos**. Las métricas de la demo validan que el sistema funciona, **no** que sea rentable. Nada de esto es asesoramiento financiero.

## Qué hace

Antes de "comprar" (en papel) un token, el agente busca en una base de datos vectorial las **operaciones pasadas más parecidas**: narrativa, contexto en X, liquidez, holders, concentración, volumen, actividad del fundador, ventas del dev y edad. Usa esos recuerdos como contexto para decidir, en vez de meter miles de ejemplos en un prompt.

Diferencias clave con la idea original:

- **La memoria guarda ganadoras y perdedoras** (evita el sesgo de supervivencia), con las señales vistas *antes* de entrar y el resultado real.
- **Score = media del resultado de los vecinos ponderada por similitud**, con los resultados **recortados** (por defecto a [-100%, +200%]). Así un x100 no domina: en la demo, un dog meme que hizo +9.900% aparece entre los vecinos y aun así el score sale en −41% → SKIP.
- **Sin recuerdos por encima del umbral → no se opera.**

## Arquitectura

```
ingestion/  (MarketSource, SocialSource) → Candidate
   ├─ dexscreener.py  DexscreenerSource, BirdeyeEnricher, CEXSource (stub)
   ├─ x_social.py     XSocialSource (X API v2)
   └─ mock.py         fuentes offline
embedding.py  Embedder (interfaz) + HashingEmbedder (local, sin dependencias)
memory.py     MemoryStore (interfaz) + SQLiteMemoryStore (coseno, top-k, umbral, filtro `before`)
decision.py   score determinista + flags de riesgo → PAPER_BUY / WATCH / SKIP
risk.py       RiskManager: 2 %/operación, kill-switch −5 % diario, exposición, operaciones/día
execution.py  Executor (interfaz) + PaperExecutor (fees + slippage). `make_executor("live")` → error
journal.py    decisiones, posiciones, cierre → nuevo recuerdo
narrator.py   TemplateNarrator (offline) | ClaudeNarrator opcional (solo redacta, no decide)
agent.py      orquestación: recuperar → decidir → riesgo → ejecutar (papel) → registrar
backtest.py   backtest por eventos sin lookahead + métricas
cli.py        línea de comandos
config.toml   TODA la configuración, con valores seguros por defecto
```

Flujo de una decisión:

1. `MemoryStore.search(señales, k, min_similarity, before=fecha_candidato)`: solo recuerdos **cerrados antes** de esa fecha.
2. Si hay menos de `min_neighbors` vecinos útiles → **SKIP** ("sin memoria útil no se opera").
3. Score ponderado y recortado, conteo de ganadoras/perdedoras, flags de riesgo (liquidez, concentración top10, holders, ventas del dev).
4. **PAPER_BUY** si score ≥ `buy_score`, ratio de ganadoras ≥ `min_win_ratio` y ningún flag. **WATCH** si score ≥ `watch_score`. En otro caso **SKIP**.
5. `RiskManager` puede degradar PAPER_BUY a WATCH (kill-switch, exposición, límite diario) y fija el tamaño (≤ 2% del bankroll).
6. Se registra todo: candidato, IDs y similitudes de los recuerdos usados, score, decisión, tamaño y razonamiento. Al cerrar, el resultado neto se convierte en un nuevo recuerdo (`source="paper"`).

El LLM (opcional, `llm.enabled = true` + `ANTHROPIC_API_KEY`) **solo redacta** a partir del texto de la decisión y los recuerdos recuperados. La acción y el tamaño ya están fijados por código antes de llamarlo, y si falla se usa la plantilla.

## Cómo ejecutarlo

Requisitos: Python 3.11+. No hay dependencias externas (solo `pytest` para los tests).

```bash
cd ai-trader
python -m memtrader demo            # demo offline completa (BD temporal)
python -m pytest -q                 # tests

python -m memtrader seed            # siembra data/memtrader.db con recuerdos de ejemplo
python -m memtrader evaluate --json data/example_candidate.json
python -m memtrader add-trade --symbol FOO --outcome -60 --entry 2026-05-01T10:00 --exit 2026-05-02T10:00 \
    --narrative "dog meme" --liquidity 9000 --holders 80 --top10 85 --dev-sold 30
python -m memtrader paper           # paper trading/backtest sobre datos de ejemplo
python -m memtrader metrics         # métricas de lo registrado en la BD
```

Configuración: edita `config.toml`. Las claves desconocidas y los valores inseguros (p. ej. `max_position_pct > 0.10`) se rechazan al cargar.

## Cómo poblar la memoria con histórico real

1. Exporta tus operaciones pasadas (**ganadoras y perdedoras**, todas) a JSONL, una por línea, con el formato de `data/example_trades.jsonl`: `symbol`, `outcome_pct` (neto, con costes), `entry_time`, `exit_time` y `signals` tal como estaban **en el momento de entrar**.
2. `python -m memtrader import-trades mis_operaciones.jsonl`
3. Reglas para no autoengañarte:
   - Las señales tienen que ser las que se veían *antes* de entrar. Holders o menciones de después contaminan la memoria.
   - No filtres perdedoras ni rugs. Son la mitad de la utilidad del sistema.
   - Si reconstruyes señales con APIs históricas (Birdeye/Dexscreener/X), guarda la fecha de captura de cada dato.
4. Para producción: implementa `Embedder` con un modelo de embeddings real (concatenando `numeric_features`) y `MemoryStore` sobre pgvector o Qdrant, conservando el filtro `before`. Si cambias de embedder, re-embebe la memoria (la tabla guarda `embedder_dim` y solo compara vectores de la misma dimensión).

### Datos reales en papel

```bash
python -m memtrader scan -v                 # evalúa los últimos tokens de Solana en Dexscreener y abre posiciones EN PAPEL
python -m memtrader review                  # marca precios reales y aplica stop-loss/take-profit/tiempo → nuevos recuerdos reales
python -m memtrader metrics
```

**Arranque en frío (modo observación).** Si el agente solo aprendiera de lo que compra, nunca empezaría: sin recuerdos no compra. Por eso `scan` anota *todos* los candidatos reales, sin operar, y `review` comprueba su precio real pasadas `--hold-hours` y los guarda como recuerdos `observed`, con fees y slippage descontados. Así la memoria aprende de ganadores y perdedores reales sin sesgo de selección. Usa `--no-observe` para desactivarlo.

Ejecutando `scan` y `review` periódicamente (p. ej. `scan` cada hora y `review --hold-hours 24` una vez al día), la memoria pasa de datos sintéticos a resultados reales. Para empezar solo con memoria real, borra `data/memtrader.db` y no ejecutes `seed`. Mientras la memoria sea solo sintética, `scan` avisa de que sus decisiones no tienen valor predictivo.

Fuentes. Copia `.env.example` a `.env` para las que llevan clave:

- `DexscreenerSource` (**verificada con la API real**, 15-12-2026): API pública sin clave. Da precio, liquidez, volumen, edad del par y descripción del perfil, que se usa como narrativa. Si el perfil enlaza una cuenta de X, `founder_active_on_x` vale true; es solo un indicio, no actividad comprobada. No da holders.
- `RugCheckEnricher` (**verificada con la API real**, sin clave, activa por defecto): número total de holders; % del top10 *excluyendo* pools y AMMs (que si no lo inflarían); mint authority, freeze authority y `rugged`, que son flags duros. Si no hay datos on-chain, holders y concentración quedan "desconocidos", y eso también es un flag que impide comprar.
- El RPC público de Solana (`api.mainnet-beta.solana.com`) bloquea `getTokenLargestAccounts` con 429 de forma sistemática, por eso se usa RugCheck.
- `BirdeyeEnricher` (opcional, no verificada, falta clave): `BIRDEYE_API_KEY`, para holders como alternativa a RugCheck. La clave se consigue gratis en bds.birdeye.so.
- `XSocialSource` (no verificada, requiere plan de pago de X): `X_BEARER_TOKEN`, para menciones, sentimiento por palabras clave y texto social.
- `CEXSource`: interfaz preparada, sin implementar.

Los adaptadores de Birdeye y X siguen la documentación pública. Revísalos con una llamada real antes de confiar en ellos.

## Compartir recuerdos con amigos

```bash
python -m memtrader --db data/live/memtrader.db export-memories --out mis-recuerdos.jsonl --alias mi-alias
python -m memtrader --db data/live/memtrader.db import-memories recuerdos-de-otros.jsonl
```

Solo se exportan datos de mercado (token, señales, resultado y fechas). Al importar se saltan los duplicados (por dirección del token), los datos sintéticos y las líneas inválidas. Repositorio compartido: https://github.com/AI-PHI-DESIGN/oveja-negra (carpeta `compartido/`).

## Reglas de trader incorporadas (y por qué)

No hay una estrategia comprobada que gane con memecoins; la mayoría de quienes operan en ellas pierden. Estas reglas recogen prácticas de gestión de riesgo muy extendidas. No son una garantía: el sistema las **mide** con datos reales en papel. Si no aportan, la memoria lo mostrará.

**Filtros de entrada** (flags duros en `[risk]`):

| Regla | Defecto | Qué evita |
|---|---|---|
| Liquidez bloqueada/quemada | ≥ 90% | que el creador retire el pool (*rug pull*) |
| mint / freeze authority | ninguna | que emitan más tokens o congelen tu saldo |
| Redes de insiders (RugCheck) | ≤ 10 | supply repartido entre carteras del mismo grupo |
| mcap / liquidez | ≤ 30x | no poder vender sin hundir el precio |
| Caída en 1 h | > −50% | comprar un "cuchillo cayendo" |
| Compras / transacciones en 1 h | ≥ 40% | entrar con presión vendedora dominante |
| Liquidez, holders, top10 | 20k$, 150, ≤ 60% | tokens demasiado finos o concentrados |

**Salidas** (`[exits]`): stop-loss −30%, take-profit +100%, salida a las 24 h. Se aplican a posiciones en papel y a observaciones, así los recuerdos reflejan lo que habría pasado siguiendo las reglas, no un "mantener a ciegas". Con revisiones cada 4 h el precio puede atravesar el stop entre dos marcas: se vende al precio de la marca (aproximación conservadora). Ejecutar `review` más a menudo mejora la precisión.

**Señales nuevas en la memoria:** presión compradora en 1 h, momentum de 1 h y de 24 h, mcap/liquidez, % de liquidez bloqueada y redes de insiders. Así los recuerdos parecidos lo son también en flujo de órdenes, no solo en narrativa.

Todos los umbrales son de partida y **arbitrarios** hasta calibrarlos con datos. Cuando haya cientos de recuerdos reales, compara el resultado de los vecinos con y sin cada filtro antes de tocarlos.

## Backtesting sin autoengaño

- Un candidato en `t` solo ve recuerdos con `exit_time < t`. Las operaciones en papel se convierten en recuerdo con su `exit_time` real.
- El precio de salida solo se usa al procesar el evento de cierre. Hay un test que cambia todos los precios futuros y comprueba que las decisiones no varían.
- Fees + slippage por lado (`[costs]`).
- Métricas: nº de operaciones, win rate, PnL total y por operación, drawdown máximo, y comparación con *no hacer nada* y con *comprar todo* (mismo tamaño y costes, sin filtro).

## Riesgos y limitaciones (léelo)

- **Datos sintéticos:** los arquetipos de ejemplo están construidos para que las señales predigan el resultado. Por eso el backtest de la demo sale positivo. Eso **no** dice nada del mercado real.
- **Embedder de hashing:** compara tokens literales. Narrativas con otras palabras ("AI agent" frente a "agentic") pueden no parecerse. Un modelo real lo mejora.
- **Regímenes de mercado:** lo que funcionó en un ciclo puede dejar de funcionar. La memoria no lo sabe.
- **Memecoins:** rugs, honeypots, bots de sniping, liquidez que desaparece. El slippage real puede ser muy superior al simulado.
- **Señales manipulables:** menciones y sentimiento en X se compran.
- Pocos vecinos = mucha varianza. `min_neighbors` y el umbral son la primera defensa.

## Siguientes pasos

1. Recopilar histórico real con señales capturadas en el momento (no reconstruidas a posteriori).
2. Embedder real + pgvector/Qdrant detrás de las interfaces actuales.
3. Validación walk-forward por periodos y sensibilidad a `min_similarity`, `k` y al recorte.
4. Salidas dinámicas (take profit/stop) en lugar de una salida fija por operación.
5. Solo después de meses de paper trading con métricas honestas, valorar un `Executor` real con límites estrictos. **Fuera del alcance de esta versión.**
