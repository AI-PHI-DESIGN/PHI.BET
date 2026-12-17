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


def test_geckoterminal_parses_filters_dust_and_dedupes(monkeypatch):
    from datetime import datetime, timezone
    from memtrader.ingestion import geckoterminal as gt
    def pool(addr, vol_h1, liq, name="DOGAI / SOL"):
        return {"attributes": {"name": name, "address": "P" + addr, "base_token_price_usd": "0.001",
                               "reserve_in_usd": str(liq), "pool_created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                               "volume_usd": {"h1": str(vol_h1), "h24": "50000"},
                               "transactions": {"h1": {"buys": 40, "sells": 10, "buyers": 30, "sellers": 8}},
                               "price_change_percentage": {"h1": "12", "h24": "80"}, "fdv_usd": "300000"},
                "relationships": {"base_token": {"data": {"id": "solana_" + addr}}}}
    data = [pool("AAA", 5000, 10000), pool("AAA", 5000, 40000), pool("BBB", 10, 9000)]
    monkeypatch.setattr(gt, "http_json", lambda url, headers=None, timeout=10: {"data": data})
    monkeypatch.setattr(gt.time, "sleep", lambda s: None)
    cs = gt.GeckoTerminalSource(new_pages=1).fetch_candidates()
    assert [c.address for c in cs] == ["AAA"]  # BBB es polvo
    c = cs[0]
    assert c.signals.liquidity_usd == 40000 and c.symbol == "DOGAI" and c.signals.buys_h1 == 40
    assert c.signals.mcap_usd == 300000 and c.signals.holders == 0
    assert c.signals.unique_buyers_h1 == 30 and c.signals.unique_sellers_h1 == 8


def test_prices_flag_absurd_jumps_on_pairs_without_liquidity(monkeypatch):
    # Caso real: GEN, par de pumpswap con liquidez 0 y precio 1.585 veces el de entrada.
    pairs = [{"baseToken": {"address": "GEN"}, "priceUsd": "0.1382", "liquidity": {"usd": 0}},
             {"baseToken": {"address": "OK0"}, "priceUsd": "0.00005", "liquidity": {}},
             {"baseToken": {"address": "CCC"}, "priceUsd": "0.03", "liquidity": {"usd": 0}},
             {"baseToken": {"address": "CCC"}, "priceUsd": "0.00008", "liquidity": {"usd": 9000}}]
    monkeypatch.setattr(dx, "http_json", lambda url, headers=None, timeout=10: pairs)
    ref = {"GEN": 0.0000872, "OK0": 0.00006, "CCC": 0.00007}
    assert dx.DexscreenerSource().prices(["GEN", "OK0", "CCC"], ref) == {
        "GEN": None, "OK0": 0.00005, "CCC": 0.00008}


def test_prices_flag_impossible_jumps_even_with_liquidity(monkeypatch):
    # Caso real: GEN a +19.000.000 % en 1 h en un par CON liquidez.
    pairs = [{"baseToken": {"address": "GEN"}, "priceUsd": "17.0", "liquidity": {"usd": 30000}},
             {"baseToken": {"address": "UP"}, "priceUsd": "0.05", "liquidity": {"usd": 30000}}]
    monkeypatch.setattr(dx, "http_json", lambda url, headers=None, timeout=10: pairs)
    ref = {"GEN": 0.0000872, "UP": 0.0001}  # UP sube 500x: raro pero posible
    assert dx.DexscreenerSource().prices(["GEN", "UP"], ref) == {"GEN": None, "UP": 0.05}
