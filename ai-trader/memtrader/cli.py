"""CLI de memtrader (SOLO paper trading).

  python -m memtrader seed                      # sembrar memoria con datos de ejemplo
  python -m memtrader add-trade --symbol X ...  # añadir operación pasada (ganadora o perdedora)
  python -m memtrader import-trades f.jsonl     # importar histórico real (ver README)
  python -m memtrader evaluate --json cand.json # evaluar un candidato (no ejecuta)
  python -m memtrader paper                     # paper trading/backtest sobre datos de ejemplo
  python -m memtrader metrics                   # métricas de las posiciones cerradas registradas
  python -m memtrader demo                      # demo offline completa (BD temporal)
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from .agent import Agent
from .backtest import compute_metrics, run_backtest
from .config import Config, load_config
from .embedding import HashingEmbedder
from .journal import Journal
from .memory import SQLiteMemoryStore, connect
from .models import Candidate, Signals, TradeMemory
from .narrator import ClaudeNarrator, TemplateNarrator
from .sample_data import demo_candidates, sample_backtest, sample_memories


def build(cfg: Config, db: str) -> tuple[Agent, SQLiteMemoryStore]:
    if db != ":memory:":
        Path(db).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db)
    store = SQLiteMemoryStore(conn, HashingEmbedder())
    narrator = ClaudeNarrator(cfg.llm.model) if cfg.llm.enabled else TemplateNarrator()
    return Agent(cfg, store, Journal(conn), narrator=narrator), store


def _signals_from(d: dict) -> Signals:
    return Signals.from_dict(d)


def cmd_seed(agent: Agent, store: SQLiteMemoryStore, args) -> None:
    ms = sample_memories()
    for m in ms:
        store.add(m)
    w = sum(m.is_win for m in ms)
    print(f"Sembrados {len(ms)} recuerdos SINTÉTICOS ({w} ganadoras, {len(ms)-w} perdedoras). Total: {store.count()}")


def cmd_add_trade(agent, store, args) -> None:
    s = Signals(narrative=args.narrative, social_text=args.social, liquidity_usd=args.liquidity,
                volume_24h_usd=args.volume, holders=args.holders, top10_holder_pct=args.top10,
                social_mentions_24h=args.mentions, sentiment=args.sentiment,
                founder_active_on_x=args.founder_active, dev_sold_pct=args.dev_sold, age_hours=args.age)
    mid = store.add(TradeMemory(args.symbol, s, args.outcome, datetime.fromisoformat(args.entry),
                                datetime.fromisoformat(args.exit), source=args.source))
    print(f"Recuerdo #{mid} añadido: {args.symbol} {args.outcome:+.1f}%")


def cmd_import(agent, store, args) -> None:
    n = 0
    for line in Path(args.file).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        store.add(TradeMemory(r["symbol"], _signals_from(r["signals"]), float(r["outcome_pct"]),
                              datetime.fromisoformat(r["entry_time"]), datetime.fromisoformat(r["exit_time"]),
                              source=r.get("source", "import")))
        n += 1
    print(f"Importadas {n} operaciones. Total en memoria: {store.count()}")


def cmd_evaluate(agent, store, args) -> None:
    r = json.loads(Path(args.json).read_text(encoding="utf-8"))
    c = Candidate(r["symbol"], datetime.fromisoformat(r.get("observed_at", datetime.now().isoformat())),
                  _signals_from(r["signals"]), price_usd=float(r.get("price_usd", 0)))
    d = agent.evaluate(c)
    agent.journal.log_decision(d, "evaluate")
    print(d.narrative_text)


def cmd_paper(agent, store, args) -> None:
    if store.count() == 0:
        cmd_seed(agent, store, args)
    m = run_backtest(agent, sample_backtest(n=args.n, seed=args.seed), learn=not args.no_learn)
    print("== Paper trading sobre datos SINTÉTICOS (no es evidencia de rentabilidad) ==")
    print(m.render())


def cmd_metrics(agent, store, args) -> None:
    rows = agent.journal.closed_positions(args.run)
    counts: dict[str, int] = {}
    for (a, n) in agent.journal.conn.execute("SELECT action, COUNT(*) FROM decisions GROUP BY action"):
        counts[a] = n
    print(compute_metrics([r["pnl_eur"] for r in rows], agent.cfg.general.bankroll_eur, counts).render())


def cmd_demo(cfg: Config, args) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        agent, store = build(cfg, str(Path(tmp) / "demo.db"))
        print("=" * 78)
        print("DEMO OFFLINE — SOLO PAPER TRADING — datos sintéticos")
        print("=" * 78)
        cmd_seed(agent, store, args)
        print(f"Bankroll ficticio: {cfg.general.bankroll_eur:.0f} €  |  umbral similitud "
              f"{cfg.retrieval.min_similarity}  |  k={cfg.retrieval.k}\n")
        for c in demo_candidates():
            d, _ = agent.act(c, "demo")
            print(d.narrative_text + "\n")
        print("-" * 78)
        m = run_backtest(agent, sample_backtest())
        print("Backtest sin lookahead (jul-ago 2026, sintético):")
        print(m.render())


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="memtrader", description="AI trader con memoria vectorial (SOLO papel)")
    p.add_argument("--config", default="config.toml")
    p.add_argument("--db", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed")
    a = sub.add_parser("add-trade")
    a.add_argument("--symbol", required=True)
    a.add_argument("--outcome", type=float, required=True, help="resultado real en %%, p.ej. -60 o 140")
    a.add_argument("--entry", required=True, help="ISO, p.ej. 2026-05-01T10:00")
    a.add_argument("--exit", required=True)
    a.add_argument("--narrative", default="")
    a.add_argument("--social", default="")
    a.add_argument("--liquidity", type=float, default=0)
    a.add_argument("--volume", type=float, default=0)
    a.add_argument("--holders", type=int, default=0)
    a.add_argument("--top10", type=float, default=100)
    a.add_argument("--mentions", type=int, default=0)
    a.add_argument("--sentiment", type=float, default=0)
    a.add_argument("--founder-active", action="store_true")
    a.add_argument("--dev-sold", type=float, default=0)
    a.add_argument("--age", type=float, default=0)
    a.add_argument("--source", default="manual")
    i = sub.add_parser("import-trades")
    i.add_argument("file")
    e = sub.add_parser("evaluate")
    e.add_argument("--json", required=True)
    pp = sub.add_parser("paper")
    pp.add_argument("--n", type=int, default=60)
    pp.add_argument("--seed", type=int, default=11)
    pp.add_argument("--no-learn", action="store_true", help="no convertir operaciones cerradas en recuerdos")
    mt = sub.add_parser("metrics")
    mt.add_argument("--run", default=None)
    sub.add_parser("demo")
    args = p.parse_args(argv)

    cfg = load_config(args.config)
    if args.cmd == "demo":
        cmd_demo(cfg, args)
        return 0
    agent, store = build(cfg, args.db or cfg.general.db_path)
    {"seed": cmd_seed, "add-trade": cmd_add_trade, "import-trades": cmd_import, "evaluate": cmd_evaluate,
     "paper": cmd_paper, "metrics": cmd_metrics}[args.cmd](agent, store, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
