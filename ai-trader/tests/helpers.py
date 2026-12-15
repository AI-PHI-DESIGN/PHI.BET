from datetime import datetime, timedelta

from memtrader.embedding import HashingEmbedder
from memtrader.memory import SQLiteMemoryStore, connect
from memtrader.models import Signals, TradeMemory

T0 = datetime(2026, 1, 1, 12, 0)


def ai_signals(**kw) -> Signals:
    base = dict(narrative="ai agents", social_text="autonomous agent framework devs shipping",
                liquidity_usd=150_000, volume_24h_usd=600_000, holders=1800, top10_holder_pct=28,
                social_mentions_24h=900, sentiment=0.6, founder_active_on_x=True, dev_sold_pct=0,
                age_hours=20)
    base.update(kw)
    return Signals(**base)


def rug_signals(**kw) -> Signals:
    base = dict(narrative="dog meme", social_text="next 1000x moon presale bots",
                liquidity_usd=8_000, volume_24h_usd=40_000, holders=90, top10_holder_pct=85,
                social_mentions_24h=40, sentiment=0.9, founder_active_on_x=False, dev_sold_pct=40,
                age_hours=1)
    base.update(kw)
    return Signals(**base)


def mem(signals: Signals, outcome: float, days: int = 0, sym: str = "TKN") -> TradeMemory:
    entry = T0 + timedelta(days=days)
    return TradeMemory(sym, signals, outcome, entry, entry + timedelta(hours=12))


def store() -> SQLiteMemoryStore:
    return SQLiteMemoryStore(connect(":memory:"), HashingEmbedder())
