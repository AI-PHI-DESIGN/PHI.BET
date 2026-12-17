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


def test_social_features_only_when_enough_known():
    from memtrader.shadow import social_features
    from tests.helpers import ai_signals as a
    assert social_features(a()) is None
    f = social_features(a(socials_known=True, has_x=True, x_account=True, boosts_active=9))
    assert f[:2] == [1.0, 1.0] and abs(f[-1] - 1.0) < 1e-9
    sa = _agent()  # 16 recuerdos sin presencia social: no se usa y no rompe nada
    assert len(sa.neighbors(a(socials_known=True, has_x=True), T0 + timedelta(days=30))) == 8


def test_x_account_detection():
    from memtrader.ingestion.dexscreener import _x_account
    assert _x_account("https://x.com/threestrangersx?s=11")
    assert not _x_account("https://x.com/Dexerto/status/2133162917289697592")
    assert not _x_account("https://x.com/i/communities/1966790767134822565")


def test_shadow_vetoes_low_or_unknown_liquidity():
    from memtrader.config import Config
    from memtrader.models import Signals
    from memtrader.shadow import safety_flags
    cfg = Config()
    ok = dict(narrative="x", social_text="", holders=500, top10_holder_pct=20.0, lp_locked_pct=100.0)
    assert any("desconocida" in f for f in safety_flags(Signals(liquidity_usd=0.0, **ok), cfg))
    assert any("liquidez" in f for f in safety_flags(Signals(liquidity_usd=5000.0, **ok), cfg))
    assert not safety_flags(Signals(liquidity_usd=50000.0, **ok), cfg)


def test_extra_data_parsed_and_used_only_when_enough_known():
    from memtrader.ingestion.rugcheck import RugCheckEnricher
    from memtrader.shadow import ShadowCfg, extra_features
    c = _cand(ai_signals())
    RugCheckEnricher.apply(c, {"token": {"supply": 1000}, "creatorBalance": 50,
                               "creatorTokens": [{"mint": "a"}, {"mint": "b"}], "score_normalised": 33})
    s = c.signals
    assert (s.creator_pct, s.creator_prior_tokens, s.rugcheck_score) == (5.0, 2, 33.0)
    assert extra_features(ai_signals())[0] is None  # -1 = desconocido
    # con 16 recuerdos que lo conocen y umbral 10, entra en la comparación y separa ganadores de rugs
    st = store()
    for i in range(8):
        m = mem(ai_signals(narrative=f"t{i}", lp_locked_pct=100, unique_buyers_h1=300, creator_pct=0.0), 120, days=i)
        m.source = "observed"; st.add(m)
        m = mem(ai_signals(narrative=f"r{i}", lp_locked_pct=100, unique_buyers_h1=3, creator_pct=40.0), -90, days=i)
        m.source = "observed"; st.add(m)
    sa = ShadowAgent(Config(), st, Journal(st.conn), ShadowCfg(min_social_known=10))
    nb = sa.neighbors(ai_signals(narrative="x", lp_locked_pct=100, unique_buyers_h1=280, creator_pct=0.5),
                      T0 + timedelta(days=30))
    assert sum(n.memory.is_win for n in nb) == 8


def test_shadow_does_not_rebuy_open_token():
    sa = _agent()
    sig = ai_signals(narrative="nombre nunca visto", lp_locked_pct=100)
    assert sa.act(_cand(sig)).action is Action.PAPER_BUY
    d = sa.act(_cand(sig))
    assert d.action is Action.WATCH and any("ya hay una posición abierta" in r for r in d.reasons)
    assert sa.journal.conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0] == 1
