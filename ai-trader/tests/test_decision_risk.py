from datetime import date, datetime

import pytest

from helpers import ai_signals, mem, rug_signals
from memtrader.config import Config, CostsCfg, RiskCfg
from memtrader.decision import decide, memory_score
from memtrader.execution import PaperExecutor, make_executor
from memtrader.models import Action, Candidate, Neighbor
from memtrader.risk import RiskManager

CFG = Config()


def nb(outcome: float, sim: float = 0.9) -> Neighbor:
    return Neighbor(mem(ai_signals(), outcome), sim)


def cand(signals=None) -> Candidate:
    return Candidate("NEW", datetime(2026, 2, 1), signals or ai_signals(), price_usd=0.01)


def test_score_weights_winners_and_losers():
    assert memory_score([nb(100, 0.9), nb(-50, 0.9)], -100, 200) == pytest.approx(25)
    # el más parecido pesa más
    assert memory_score([nb(100, 0.95), nb(-50, 0.5)], -100, 200) > 25


def test_outlier_is_clipped():
    # un x100 (+9900%) no domina: queda recortado a +200
    s = memory_score([nb(9900), nb(-80), nb(-80), nb(-80)], -100, 200)
    assert s == pytest.approx((200 - 240) / 4)


def test_buy_when_similar_winners():
    d = decide(cand(), [nb(80), nb(60), nb(-30), nb(120)], CFG)
    assert d.action is Action.PAPER_BUY and d.wins == 3 and d.losses == 1


def test_skip_when_similar_losers():
    d = decide(cand(), [nb(-60), nb(-80), nb(20)], CFG)
    assert d.action is Action.SKIP and d.score < 0


def test_no_memory_means_no_trade():
    d = decide(cand(), [], CFG)
    assert d.action is Action.SKIP and "sin memoria" in d.reasons[0]
    d2 = decide(cand(), [nb(300), nb(300)], CFG)  # 2 < min_neighbors=3
    assert d2.action is Action.SKIP


def test_risk_flags_block_buy():
    d = decide(cand(rug_signals()), [nb(150), nb(150), nb(150)], CFG)
    assert d.action is Action.WATCH and d.risk_flags


def test_position_size_capped_2pct():
    rm = RiskManager(RiskCfg(), 1000)
    assert rm.position_size() == 20.0
    assert rm.position_size(500) == 20.0


def test_kill_switch_after_5pct_daily_loss():
    rm = RiskManager(RiskCfg(max_trades_per_day=50, max_open_positions=50), 1000)
    day = date(2026, 3, 1)
    assert rm.check_entry(day)[0]
    rm.on_open(day); rm.on_close(-30, day)
    assert rm.check_entry(day)[0]
    rm.on_open(day); rm.on_close(-20, day)  # -50 = 5 %
    ok, why = rm.check_entry(day)
    assert not ok and "kill-switch" in why
    rm.on_open(day); rm.on_close(+100, day)  # ganar después no reactiva ese día
    assert not rm.check_entry(day)[0]
    assert rm.check_entry(date(2026, 3, 2))[0]  # día siguiente vuelve a operar


def test_exposure_and_daily_limits():
    rm = RiskManager(RiskCfg(max_open_positions=2, max_trades_per_day=3), 1000)
    day = date(2026, 3, 1)
    rm.on_open(day); rm.on_open(day)
    assert "posiciones" in rm.check_entry(day)[1]
    rm.on_close(1, day); rm.on_close(1, day)
    rm.on_open(day)  # 1 abierta, 3 operaciones hoy
    assert "por día" in rm.check_entry(day)[1]


def test_paper_costs_and_no_live_executor():
    ex = PaperExecutor(CostsCfg(fee_pct=0.25, slippage_pct=1.0))
    pnl, pct = ex.round_trip_pnl(100, 1.0, 1.0, datetime(2026, 1, 1), datetime(2026, 1, 2))
    assert -3 < pct < -2  # precio plano → pierdes costes
    with pytest.raises(NotImplementedError):
        make_executor("live", CostsCfg())


def test_config_rejects_unsafe_values():
    with pytest.raises(ValueError):
        Config(risk=RiskCfg(max_position_pct=0.5))


def test_exit_rules():
    from memtrader.config import ExitsCfg
    from memtrader.exits import exit_reason
    e = ExitsCfg()
    assert exit_reason(1.0, 0.65, 2, e).startswith("stop-loss")
    assert exit_reason(1.0, 2.1, 2, e).startswith("take-profit")
    assert exit_reason(1.0, 1.2, 25, e).startswith("tiempo")
    assert exit_reason(1.0, 1.2, 5, e) is None
    assert "desaparecido" in exit_reason(1.0, 0.0, 1, e)


def test_trader_filters():
    from helpers import ai_signals
    from memtrader.decision import risk_flags
    f = risk_flags(ai_signals(lp_locked_pct=10, insiders_detected=25, price_change_h1=-70,
                              buys_h1=10, sells_h1=40, mcap_usd=150_000 * 50), CFG)
    txt = " ".join(f)
    for k in ("bloqueada", "insiders", "cuchillo", "vendedora", "mcap/liquidez"):
        assert k in txt
    assert risk_flags(ai_signals(lp_locked_pct=100, mcap_usd=1_000_000, buys_h1=60, sells_h1=40), CFG) == []


def test_breakeven_protects_entry_once_in_profit():
    from memtrader.config import ExitsCfg
    from memtrader.exits import exit_reason
    e, be = ExitsCfg(), 1.026
    assert exit_reason(1.0, 1.02, 2, e, peak=1.4, be_factor=be).startswith("protección de entrada")
    assert exit_reason(1.0, 1.10, 2, e, peak=1.4, be_factor=be) is None        # sigue en positivo
    assert exit_reason(1.0, 0.90, 2, e, peak=1.01, be_factor=be) is None       # nunca cubrió costes
    assert exit_reason(1.0, 0.60, 2, e, peak=1.01, be_factor=be).startswith("stop-loss")
    assert exit_reason(1.0, 1.02, 2, ExitsCfg(breakeven=False), peak=1.4, be_factor=be) is None
