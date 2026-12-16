from datetime import timedelta

from memtrader.config import Config
from memtrader.journal import Journal
from memtrader.models import Action, Candidate
from memtrader.shadow import ShadowAgent
from tests.helpers import T0, ai_signals, mem, rug_signals, store


def _agent():
    st = store()
    for i in range(8):  # ganadores parecidos a ai_signals, con nombres distintos
        m = mem(ai_signals(narrative=f"token{i}", liquidity_usd=150_000 + i * 1000, lp_locked_pct=100), 120, days=i)
        m.source = "observed"
        st.add(m)
    for i in range(8):
        m = mem(rug_signals(narrative=f"rug{i}"), -90, days=i)
        m.source = "observed"
        st.add(m)
    return ShadowAgent(Config(), st, Journal(st.conn))


def _cand(sig):
    return Candidate(symbol="NEW", address="addr", chain="solana", price_usd=1.0, signals=sig,
                     observed_at=T0 + timedelta(days=30), source="test")


def test_shadow_buys_when_market_numbers_match_despite_new_name():
    sa = _agent()
    d = sa.act(_cand(ai_signals(narrative="nombre nunca visto", lp_locked_pct=100)))
    assert d.action is Action.PAPER_BUY and len(d.neighbors) == 8 and d.wins == 8
    row = sa.journal.conn.execute("SELECT run_id, status FROM positions").fetchone()
    assert tuple(row) == ("sombra", "open")


def test_shadow_safety_veto_and_rug_lookalikes():
    sa = _agent()
    assert sa.evaluate(_cand(ai_signals(lp_locked_pct=100, mint_authority=True))).action is not Action.PAPER_BUY
    assert sa.evaluate(_cand(rug_signals(narrative="otro"))).action is Action.SKIP
