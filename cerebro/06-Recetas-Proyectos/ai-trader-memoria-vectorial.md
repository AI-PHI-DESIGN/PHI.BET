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
- Adaptadores en vivo no verificados (sin red ni claves).

## Para repetirlo
Pídele a Claude: "Haz un AI trader con memoria vectorial siguiendo `cerebro/06-Recetas-Proyectos/ai-trader-memoria-vectorial.md`".
