from memtrader.config import Config
from memtrader.decision import risk_flags
from memtrader.ingestion import dexscreener as dx

PROFILES = [{"chainId": "solana", "tokenAddress": "AAA", "description": "Agent Mode Is Back",
             "links": [{"type": "twitter", "url": "x"}]},
            {"chainId": "base", "tokenAddress": "ZZZ"}]
PAIRS = [{"baseToken": {"address": "AAA", "symbol": "AGENT"}, "priceUsd": "0.01",
          "liquidity": {"usd": 5000}, "volume": {"h24": 100}, "pairCreatedAt": 0},
         {"baseToken": {"address": "AAA", "symbol": "AGENT"}, "priceUsd": "0.02",
          "liquidity": {"usd": 50000}, "volume": {"h24": 900}, "pairCreatedAt": 0}]


def fake(url, headers=None, timeout=10):
    return PROFILES if "token-profiles" in url else PAIRS


def test_parses_real_shape_and_keeps_most_liquid_pair(monkeypatch):
    monkeypatch.setattr(dx, "http_json", fake)
    cs = dx.DexscreenerSource().fetch_candidates()
    assert len(cs) == 1  # solo Solana
    c = cs[0]
    assert c.symbol == "AGENT" and c.price_usd == 0.02 and c.signals.liquidity_usd == 50000
    assert c.signals.narrative == "agent mode is back" and c.signals.founder_active_on_x
    assert any("desconocidos" in f for f in risk_flags(c.signals, Config()))  # sin Birdeye no compra
    assert dx.DexscreenerSource().prices(["AAA"]) == {"AAA": 0.02}


def test_rugcheck_excludes_pool_and_flags_authorities():
    from memtrader.ingestion.rugcheck import RugCheckEnricher
    from memtrader.models import Candidate, Signals
    from datetime import datetime
    rep = {"totalHolders": 526, "mintAuthority": "abc", "freezeAuthority": None, "rugged": False,
           "markets": [{"pubkey": "MKT"}], "knownAccounts": {"AMM1": {"type": "AMM"}},
           "topHolders": [{"owner": "POOL", "pct": 76.3}, {"owner": "AMM1", "pct": 5.0},
                          {"owner": "w1", "pct": 3.4}, {"owner": "w2", "pct": 2.1}]}
    c = Candidate("T", datetime(2026, 1, 1), Signals(holders=0, top10_holder_pct=100), meta_pair="POOL")
    RugCheckEnricher.apply(c, rep, exclude={"POOL"})
    assert c.signals.holders == 526 and c.signals.top10_holder_pct == 5.5
    flags = risk_flags(c.signals, Config())
    assert any("mint authority" in f for f in flags)
    assert not any("desconocidos" in f for f in flags)
