"""Datos de ejemplo SINTÉTICOS (semilla fija). Sirven para validar el sistema, no dicen nada del mercado real.

Arquetipos con distribución de resultados distinta, ganadoras y perdedoras mezcladas,
y un outlier x100 para comprobar que el recorte funciona.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from .models import Candidate, Signals, TradeMemory


@dataclass
class Archetype:
    narrative: str
    social: list[str]
    liq: tuple[float, float]
    holders: tuple[int, int]
    top10: tuple[float, float]
    mentions: tuple[int, int]
    sentiment: tuple[float, float]
    founder_p: float
    dev_sold: tuple[float, float]
    outcome_mu: float
    outcome_sd: float


ARCHETYPES: dict[str, Archetype] = {
    "ai": Archetype("ai agents", ["autonomous agent framework", "devs shipping github", "open source agent",
                                  "partnership announced"], (80e3, 400e3), (900, 4000), (18, 35), (400, 2500),
                    (0.3, 0.8), 0.85, (0, 3), 45, 60),
    "rug": Archetype("dog meme", ["next 1000x moon", "presale bots", "stealth launch dev anon",
                                  "pump now"], (3e3, 18e3), (30, 140), (70, 95), (10, 120), (0.6, 1.0), 0.1,
                     (20, 80), -80, 12),
    "pol": Archetype("political meme", ["election pump", "celebrity tweet", "trending now"], (20e3, 120e3),
                     (300, 1500), (40, 65), (800, 5000), (0.2, 0.9), 0.3, (0, 15), -25, 45),
    "game": Archetype("gaming", ["play to earn beta", "game studio trailer", "community tournament"],
                      (40e3, 200e3), (400, 2000), (25, 50), (150, 900), (0.0, 0.6), 0.6, (0, 8), 5, 50),
}


def _signals(rng: random.Random, a: Archetype) -> Signals:
    u = rng.uniform
    return Signals(
        narrative=a.narrative, social_text=rng.choice(a.social),
        liquidity_usd=round(u(*a.liq)), volume_24h_usd=round(u(*a.liq) * u(2, 6)),
        holders=rng.randint(*a.holders), top10_holder_pct=round(u(*a.top10), 1),
        social_mentions_24h=rng.randint(*a.mentions), sentiment=round(u(*a.sentiment), 2),
        founder_active_on_x=rng.random() < a.founder_p, dev_sold_pct=round(u(*a.dev_sold), 1),
        age_hours=round(u(2, 72), 1))


def _outcome(rng: random.Random, a: Archetype) -> float:
    return round(max(-98.0, rng.gauss(a.outcome_mu, a.outcome_sd)), 1)


def sample_memories(n: int = 80, seed: int = 7, start: datetime = datetime(2026, 1, 1)) -> list[TradeMemory]:
    rng = random.Random(seed)
    keys = list(ARCHETYPES)
    out = []
    for i in range(n):
        k = keys[i % len(keys)]
        a = ARCHETYPES[k]
        entry = start + timedelta(days=i * 180 / n, hours=rng.randint(0, 12))
        out.append(TradeMemory(f"{k.upper()}{i:03d}", _signals(rng, a), _outcome(rng, a), entry,
                               entry + timedelta(hours=rng.randint(6, 72)), source="sample"))
    # outlier: un dog meme que hizo x100 (no debe convencer al agente de comprar rugs)
    rng2 = random.Random(seed + 1)
    s = _signals(rng2, ARCHETYPES["rug"])
    out.append(TradeMemory("LUCKYDOG", s, 9900.0, start + timedelta(days=30),
                           start + timedelta(days=31), source="sample", meta={"nota": "outlier x100"}))
    return out


@dataclass
class BacktestCandidate:
    candidate: Candidate
    exit_time: datetime
    exit_price: float   # precio real de salida (oculto al agente hasta exit_time)


def sample_backtest(n: int = 60, seed: int = 11, start: datetime = datetime(2026, 7, 1)) -> list[BacktestCandidate]:
    rng = random.Random(seed)
    keys = list(ARCHETYPES)
    out = []
    for i in range(n):
        k = rng.choice(keys)
        a = ARCHETYPES[k]
        t = start + timedelta(hours=i * 24 * 60 / n)
        price = round(rng.uniform(0.0001, 0.05), 6)
        out.append(BacktestCandidate(
            Candidate(f"BT{k.upper()}{i:02d}", t, _signals(rng, a), price_usd=price, source="sample"),
            t + timedelta(hours=rng.randint(6, 48)), price * (1 + _outcome(rng, a) / 100)))
    return out


def demo_candidates(at: datetime = datetime(2026, 7, 1)) -> list[Candidate]:
    return [
        Candidate("AGENTX", at, Signals("ai agents", "open source agent devs shipping github", 210e3, 900e3,
                                        2400, 24, 1300, 0.6, True, 0, 30), price_usd=0.012),
        Candidate("AGENTWHALE", at, Signals("ai agents", "autonomous agent framework devs shipping", 180e3, 700e3,
                                            1600, 72, 1100, 0.5, True, 1, 24), price_usd=0.02),
        Candidate("WOOFMOON", at, Signals("dog meme", "next 1000x moon presale bots", 9e3, 30e3,
                                          80, 88, 60, 0.9, False, 45, 2), price_usd=0.0004),
        Candidate("PIXELWAR", at, Signals("gaming", "play to earn beta community tournament", 90e3, 300e3,
                                          900, 38, 400, 0.3, True, 2, 40), price_usd=0.003),
        Candidate("QTOAST", at, Signals("quantum toaster", "kitchen appliance cult", 60e3, 100e3,
                                        500, 45, 100, 0.1, True, 0, 10), price_usd=0.002),
    ]
