from datetime import datetime, timedelta
from pathlib import Path

from helpers import ai_signals, mem, store
from memtrader.agent import Agent
from memtrader.backtest import compute_metrics, run_backtest
from memtrader.cli import main
from memtrader.config import Config, RiskCfg
from memtrader.journal import Journal
from memtrader.models import Action, Candidate
from memtrader.sample_data import BacktestCandidate, demo_candidates, sample_backtest, sample_memories


def agent_with(memories, cfg=None):
    st = store()
    for m in memories:
        st.add(m)
    return Agent(cfg or Config(), st, Journal(st.conn))


def test_demo_produces_buy_watch_and_skip():
    a = agent_with(sample_memories())
    acts = {c.symbol: a.evaluate(c).action for c in demo_candidates()}
    assert acts["AGENTX"] is Action.PAPER_BUY
    assert acts["AGENTWHALE"] is Action.WATCH
    assert acts["WOOFMOON"] is Action.SKIP
    assert acts["QTOAST"] is Action.SKIP


def test_evaluate_ignores_memories_closed_after_candidate():
    t = datetime(2026, 1, 1, 12)
    a = agent_with([mem(ai_signals(), 90, days=d) for d in (10, 11, 12)])  # todas cierran después
    d = a.evaluate(Candidate("X", t, ai_signals(), 1.0))
    assert d.action is Action.SKIP and d.neighbors == []


def test_closed_paper_trade_becomes_memory_and_kill_switch_blocks():
    cfg = Config(risk=RiskCfg(max_position_pct=0.1, daily_loss_kill_pct=0.05, max_trades_per_day=50,
                              max_open_positions=50))
    a = agent_with([mem(ai_signals(), 80, days=-d) for d in range(1, 6)], cfg)
    t = datetime(2026, 1, 2, 12)
    before = a.memory.count()
    d, pid = a.act(Candidate("A", t, ai_signals(), 1.0))
    assert d.action is Action.PAPER_BUY and d.position_eur == 100.0
    a.close(pid, d.position_eur, 1.0, 0.3, t, t + timedelta(hours=1))  # -70% de 100€ = -70€ > 5%
    assert a.memory.count() == before + 1
    d2, pid2 = a.act(Candidate("B", t + timedelta(hours=2), ai_signals(), 1.0))
    assert d2.action is Action.WATCH and pid2 is None
    assert any("kill-switch" in r for r in d2.reasons)


def test_backtest_no_lookahead_on_future_prices():
    """Si el precio de salida se usara al entrar, cambiar las salidas cambiaría las entradas."""
    items = sample_backtest(n=30)
    a1 = agent_with(sample_memories())
    run_backtest(a1, items, learn=False)
    flipped = [BacktestCandidate(i.candidate, i.exit_time, i.candidate.price_usd * 0.01) for i in items]
    a2 = agent_with(sample_memories())
    run_backtest(a2, flipped, learn=False)
    q = "SELECT symbol, action FROM decisions ORDER BY id"
    assert a1.journal.conn.execute(q).fetchall() == a2.journal.conn.execute(q).fetchall()


def test_metrics_drawdown():
    m = compute_metrics([10, -30, 5, -10], 1000, {})
    assert m.trades == 4 and m.wins == 2
    assert m.max_drawdown_eur == 35
    assert round(m.pnl_eur, 2) == -25


def test_cli_smoke(tmp_path, capsys):
    data = Path(__file__).parent.parent / "data"
    db = str(tmp_path / "t.db")
    assert main(["--db", db, "seed"]) == 0
    assert main(["--db", db, "import-trades", str(data / "example_trades.jsonl")]) == 0
    assert main(["--db", db, "evaluate", "--json", str(data / "example_candidate.json")]) == 0
    assert main(["--db", db, "paper", "--n", "20"]) == 0
    assert main(["--db", db, "metrics"]) == 0
    out = capsys.readouterr().out
    assert "PAPER_BUY" in out and "win rate" in out


def test_observation_becomes_real_memory(tmp_path, monkeypatch, capsys):
    """scan anota candidatos; review con precio real los convierte en recuerdos 'observed'."""
    from memtrader.ingestion import dexscreener as dx
    from memtrader.models import Signals
    import memtrader.cli as cli
    past = datetime(2026, 1, 1)
    cand = Candidate("OBS", past, Signals(narrative="x", holders=500, top10_holder_pct=20,
                                         liquidity_usd=50_000), price_usd=1.0, address="ADDR")
    monkeypatch.setattr(cli, "_live_source", lambda name: (type("S", (), {
        "name": "fake", "fetch_candidates": lambda self, n: [cand]})(), []))
    monkeypatch.setattr(dx.DexscreenerSource, "prices", lambda self, a, ref=None: {"ADDR": 2.0})
    db = str(tmp_path / "o.db")
    assert main(["--db", db, "scan"]) == 0
    assert main(["--db", db, "review"]) == 0  # x2 → take-profit
    agent, store = cli.build(Config(), db)
    ms = [m for m in store.all() if m.source == "observed"]
    assert len(ms) == 1 and 90 < ms[0].outcome_pct < 100  # x2 menos costes


def test_observe_dedupes_same_token():
    from memtrader.models import Signals
    a = agent_with([])
    c = Candidate("D", datetime(2026, 1, 1), Signals(), price_usd=1.0, address="SAME")
    a.journal.observe(c); a.journal.observe(c)
    assert len(a.journal.pending_observations()) == 1
