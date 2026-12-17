"""CLI de memtrader (SOLO paper trading).

  python -m memtrader seed                      # sembrar memoria con datos de ejemplo
  python -m memtrader add-trade --symbol X ...  # añadir operación pasada (ganadora o perdedora)
  python -m memtrader import-trades f.jsonl     # importar histórico real (ver README)
  python -m memtrader evaluate --json cand.json # evaluar un candidato (no ejecuta)
  python -m memtrader paper                     # paper trading/backtest sobre datos de ejemplo
  python -m memtrader metrics                   # métricas de las posiciones cerradas registradas
  python -m memtrader scan                      # evaluar tokens REALES de Dexscreener (papel)
  python -m memtrader review --hold-hours 24    # cerrar posiciones en papel con precio real
  python -m memtrader demo                      # demo offline completa (BD temporal)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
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
    runs = [args.run] if args.run else ["live", "sombra"]
    for run in runs:
        rows = agent.journal.closed_positions(run)
        counts = dict(agent.journal.conn.execute(
            "SELECT action, COUNT(*) FROM decisions WHERE run_id=? GROUP BY action", (run,)).fetchall())
        if len(runs) > 1:
            print({"live": "== Agente actual ==", "sombra": "== Agente en sombra (v2) =="}.get(run, f"== {run} =="))
        print(compute_metrics([r["pnl_eur"] for r in rows], agent.cfg.general.bankroll_eur, counts).render())


def _live_source(name: str):
    from .ingestion.dexscreener import BirdeyeEnricher, DexscreenerSource
    from .ingestion.x_social import XSocialSource
    from .ingestion.rugcheck import RugCheckEnricher
    enrichers: list = [RugCheckEnricher()]  # sin clave
    from .ingestion.geckoterminal import CombinedSource, GeckoTerminalSource
    sources = {"dexscreener": lambda: DexscreenerSource(), "geckoterminal": lambda: GeckoTerminalSource(),
               "todas": lambda: CombinedSource(DexscreenerSource(), GeckoTerminalSource())}
    if name not in sources:
        raise SystemExit(f"Fuente desconocida: {name} (opciones: {', '.join(sources)})")
    for env_name, enr in (("BIRDEYE_API_KEY", BirdeyeEnricher()), ("X_BEARER_TOKEN", XSocialSource())):
        if os.environ.get(env_name):
            enrichers.append(enr)
    return sources[name](), enrichers


def cmd_scan(agent, store, args) -> None:
    """Evalúa tokens REALES (Dexscreener) y abre posiciones EN PAPEL si procede."""
    src, enrichers = _live_source(args.source)
    cands = src.fetch_candidates(args.limit)
    print(f"{len(cands)} candidatos reales de {src.name}. Enriquecedores: "
          f"{', '.join(e.name for e in enrichers) or 'ninguno'}")
    mems = store.all()
    real = sum(1 for m in mems if m.source != "sample")
    print(f"Memoria: {len(mems)} recuerdos ({real} reales).")
    if mems and real == 0:
        print("AVISO: la memoria solo contiene datos SINTÉTICOS; estas decisiones no tienen valor predictivo.")
    print()
    try:  # presencia social gratuita (Dexscreener); si falla, se sigue sin ella
        from dataclasses import replace
        from .ingestion.dexscreener import social_info
        soc = social_info([c.address for c in cands if c.address])
        cands = [replace(c, signals=replace(c.signals, **soc[c.address])) if c.address in soc else c for c in cands]
    except Exception as ex:  # noqa: BLE001
        print(f"  (presencia social no disponible: {type(ex).__name__})")
    from .shadow import ShadowAgent
    shadow, shadow_counts = ShadowAgent(agent.cfg, store, agent.journal), {}
    for c in cands:
        for e in enrichers:
            try:
                c = e.enrich(c)
            except Exception as ex:  # noqa: BLE001
                print(f"  ({e.name} falló para {c.symbol}: {type(ex).__name__})")
        d, pos = agent.act(c, "live")
        sd = shadow.act(c)
        shadow_counts[sd.action.value] = shadow_counts.get(sd.action.value, 0) + 1
        if not args.no_observe:
            agent.journal.observe(c)
        if args.verbose:
            print(d.narrative_text + "\n" + "  sombra v2: " + sd.narrative_text + "\n")
        else:
            print(f"{d.action.value:<9} {c.symbol:<12} score {d.score:+7.1f}%  vecinos {len(d.neighbors)}  "
                  f"liq {c.signals.liquidity_usd/1e3:7.1f}k$  {('; '.join(d.risk_flags) or '-')[:70]}")
            if sd.action.value != "SKIP":
                print(f"  sombra v2: {sd.action.value} {c.symbol} score {sd.score:+.1f}% ({sd.wins}/{len(sd.neighbors)} ganadores)")
    print(f"Sombra v2: " + " ".join(f"{k}={v}" for k, v in sorted(shadow_counts.items())))


def cmd_review(agent, store, args) -> None:
    """Toma una marca de precio real de cada observación/posición abierta y aplica las reglas de salida
    (stop-loss, take-profit, tiempo). Lo que sale se convierte en recuerdo real."""
    from .exits import exit_reason
    from .ingestion.dexscreener import DexscreenerSource
    ex = agent.cfg.exits
    if args.hold_hours is not None:
        ex.max_hold_hours = args.hold_hours
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    obs, pos = agent.journal.pending_observations(), agent.journal.open_positions()
    if not obs and not pos:
        print("Nada que revisar.")
        return
    # Precio (en múltiplos de la entrada) que deja 0 € netos tras comisiones y deslizamiento.
    p1, p2 = (agent.executor.round_trip_pnl(100.0, 1.0, x, now, now)[0] for x in (1.0, 2.0))
    be_factor = 1.0 - p1 / (p2 - p1)
    ref = {**{o["address"]: o["price"] for o in obs}, **{r["address"]: r["entry_price"] for r in pos}}
    px = DexscreenerSource().prices([a for a in ref if a], ref)
    stats: dict[str, int] = {}
    unreliable = 0
    for o in obs:
        t0, p = datetime.fromisoformat(o["observed_at"]), px.get(o["address"], 0.0)
        if p is None:  # par sin liquidez con salto absurdo: no se cierra con ese precio
            unreliable += 1
            if (now - t0).total_seconds() / 3600 >= 2 * ex.max_hold_hours:
                agent.journal.discard_observation(o["id"])
                stats["descartada sin precio fiable"] = stats.get("descartada sin precio fiable", 0) + 1
            continue
        agent.journal.mark("obs", o["id"], now, p)
        why = exit_reason(o["price"], p, (now - t0).total_seconds() / 3600, ex,
                          agent.journal.peak_price("obs", o["id"]), be_factor)
        if why is None:
            continue
        _, pct = agent.executor.round_trip_pnl(100.0, o["price"], p, t0, now)
        agent.memory.add(TradeMemory(o["symbol"], Signals.from_dict(json.loads(o["signals_json"])), pct, t0, now,
                                     source="observed", meta={"exit": why, "address": o["address"]}))
        agent.journal.resolve_observation(o["id"], pct)
        k = why.split(" (")[0]
        stats[k] = stats.get(k, 0) + 1
    if stats:
        print(f"Observaciones convertidas en recuerdos reales: {sum(stats.values())} "
              f"({', '.join(f'{k}: {v}' for k, v in stats.items())}).")
    print(f"Observaciones aún abiertas: {len(obs) - sum(stats.values())}"
          f"{f' ({unreliable} sin precio fiable esta vez)' if unreliable else ''}.")
    for r in pos:
        t0, p = datetime.fromisoformat(r["entry_time"]), px.get(r["address"], 0.0)
        if p is None:
            print(f"Posición {r['symbol']} sin precio fiable (salto absurdo en par sin liquidez): sigue abierta.")
            continue
        agent.journal.mark("pos", r["id"], now, p)
        why = exit_reason(r["entry_price"], p, (now - t0).total_seconds() / 3600, ex,
                          agent.journal.peak_price("pos", r["id"]), be_factor)
        if why is None:
            continue
        sombra = r["run_id"] == "sombra"  # la sombra no crea recuerdos: el token ya está como observación
        pnl = agent.close(r["id"], r["size_eur"], r["entry_price"], p, t0, now, learn=not sombra)
        print(f"Cerrada en papel{' (sombra v2)' if sombra else ''} {r['symbol']} por {why}: {pnl:+.2f} €."
              f"{'' if sombra else ' Añadida a la memoria.'}")


def cmd_export(agent, store, args) -> None:
    from .sharing import export_memories
    n = export_memories(store, args.out, args.alias)
    print(f"Exportados {n} recuerdos reales a {args.out} (sin datos personales).")


def cmd_import_shared(agent, store, args) -> None:
    from .sharing import import_memories
    for f in args.files:
        print(f"{f}: {import_memories(store, f).render()}")


def cmd_panel(agent, store, args) -> None:
    from .panel import build_panel
    data = build_panel(store.conn, agent.cfg.general.bankroll_eur)
    Path(args.out).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Panel: {args.out} ({len(data['decisiones'])} decisiones, {len(data['abiertas'])} abiertas, "
          f"{len(data['cerradas'])} cerradas).")


def cmd_import_votes(agent, store, args) -> None:
    """Importa los votos del panel (archivos JSON guardados con ArtifactData out_dir).
    Cada voto: address, token, voto ("compra"/"pasa"), decidido (ISO) y t (ISO, cuándo votó)."""
    import glob
    n = bad = 0
    files = [f for d in args.paths for f in (glob.glob(f"{d}/**/*.json", recursive=True) if Path(d).is_dir() else [d])]
    for f in files:
        try:
            doc = json.loads(Path(f).read_text(encoding="utf-8"))
            v = doc.get("data", doc)
            addr, vote = str(v["address"])[:64], str(v["voto"])
            if vote not in ("compra", "pasa") or not addr:
                raise ValueError(vote)
            dt, vt = datetime.fromisoformat(str(v["decidido"])[:26]), datetime.fromisoformat(str(v["t"]).replace("Z", "")[:26])
            agent.journal.conn.execute(
                "INSERT INTO votes(address,symbol,vote,decision_time,vote_time) VALUES (?,?,?,?,?) "
                "ON CONFLICT(address) DO UPDATE SET vote=excluded.vote, vote_time=excluded.vote_time",
                (addr, str(v.get("token", ""))[:32], vote, dt.isoformat(), vt.isoformat()))
            n += 1
        except Exception:  # noqa: BLE001
            bad += 1
    agent.journal.conn.commit()
    print(f"Votos importados: {n} (inválidos: {bad}).")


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
    ex = sub.add_parser("export-memories", help="exportar recuerdos reales para compartir")
    ex.add_argument("--out", required=True)
    ex.add_argument("--alias", default="", help="alias opcional para identificar quién aporta")
    im = sub.add_parser("import-memories", help="importar recuerdos compartidos por otros")
    im.add_argument("files", nargs="+")
    sc = sub.add_parser("scan", help="evaluar tokens reales de Dexscreener (papel)")
    sc.add_argument("--source", default="dexscreener", help="dexscreener, geckoterminal o todas")
    sc.add_argument("--limit", type=int, default=20)
    sc.add_argument("-v", "--verbose", action="store_true")
    sc.add_argument("--no-observe", action="store_true", help="no anotar candidatos para aprender después")
    rv = sub.add_parser("review", help="cerrar en papel posiciones abiertas con precio real")
    rv.add_argument("--hold-hours", type=float, default=None,
                    help="sobrescribe exits.max_hold_hours (por defecto, el de config.toml)")
    iv = sub.add_parser("import-votes", help="importa los votos del panel (P3)")
    iv.add_argument("paths", nargs="+")
    pn = sub.add_parser("panel", help="genera el JSON del panel en vivo (solo lee la BD)")
    pn.add_argument("--out", required=True)
    args = p.parse_args(argv)

    cfg = load_config(args.config)
    if args.cmd == "demo":
        cmd_demo(cfg, args)
        return 0
    agent, store = build(cfg, args.db or cfg.general.db_path)
    {"seed": cmd_seed, "add-trade": cmd_add_trade, "import-trades": cmd_import, "evaluate": cmd_evaluate,
     "paper": cmd_paper, "metrics": cmd_metrics,
     "scan": cmd_scan, "review": cmd_review, "panel": cmd_panel, "import-votes": cmd_import_votes,
     "export-memories": cmd_export, "import-memories": cmd_import_shared}[args.cmd](agent, store, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
