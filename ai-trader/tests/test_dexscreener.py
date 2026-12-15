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
