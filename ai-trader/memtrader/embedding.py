"""Embeddings. Interfaz `Embedder` + implementación local sin dependencias.

`HashingEmbedder` combina:
  * bolsa de tokens (narrativa + texto social) hasheados en `text_dim` cubos (feature hashing),
  * features numéricas normalizadas (log-liquidez, holders, concentración, sentimiento...).
Es determinista y offline. Para producción: implementar `Embedder` con un modelo real
(p.ej. sentence-transformers o una API de embeddings) y concatenar las features numéricas.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from .models import Signals


class Embedder(Protocol):
    dim: int

    def embed(self, signals: Signals) -> list[float]: ...


_TOKEN = re.compile(r"[a-z0-9áéíóúñ]+")


def _tokens(text: str) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]


def _bucket(token: str, dim: int) -> tuple[int, float]:
    h = hashlib.blake2b(token.encode(), digest_size=8).digest()
    n = int.from_bytes(h, "big")
    return n % dim, (1.0 if (n >> 63) & 1 else -1.0)


def normalize(v: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v] if norm > 0 else v


def cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def numeric_features(s: Signals) -> list[float]:
    """Features en rango aprox. [-1, 1], centradas para que el coseno discrimine."""
    def lg(x: float, scale: float) -> float:
        return max(-1.0, min(1.0, (math.log10(max(x, 1.0)) - scale) / 2.0))
    return [
        lg(s.liquidity_usd, 5.0),             # 100k ~ 0
        lg(s.volume_24h_usd, 5.5),
        lg(s.holders, 3.0),                   # 1000 ~ 0
        (50.0 - s.top10_holder_pct) / 50.0,
        lg(s.social_mentions_24h + 1, 2.5),
        max(-1.0, min(1.0, s.sentiment)),
        1.0 if s.founder_active_on_x else -1.0,
        1.0 - 2.0 * min(1.0, s.dev_sold_pct / 50.0),
        lg(s.age_hours + 1, 1.5),
        2.0 * (s.buy_share_h1 - 0.5),                       # presión compradora 1 h
        max(-1.0, min(1.0, s.price_change_h1 / 100.0)),     # momentum 1 h
        max(-1.0, min(1.0, s.price_change_h24 / 200.0)),    # momentum 24 h
        lg(s.mcap_usd / s.liquidity_usd, 1.0) if s.liquidity_usd > 0 and s.mcap_usd > 0 else 0.0,
        (s.lp_locked_pct / 50.0 - 1.0) if s.lp_locked_pct >= 0 else 0.0,
        lg(s.insiders_detected + 1, 1.0),
    ]


class HashingEmbedder:
    def __init__(self, text_dim: int = 128, text_weight: float = 1.0, numeric_weight: float = 1.0):
        self.text_dim = text_dim
        self.text_weight = text_weight
        self.numeric_weight = numeric_weight
        self.dim = text_dim + len(numeric_features(Signals()))

    def embed(self, signals: Signals) -> list[float]:
        text = [0.0] * self.text_dim
        for tok in _tokens(f"{signals.narrative} {signals.narrative} {signals.social_text}"):
            i, sign = _bucket(tok, self.text_dim)
            text[i] += sign
        text = [x * self.text_weight for x in normalize(text)]
        num = normalize(numeric_features(signals))
        num = [x * self.numeric_weight for x in num]
        return normalize(text + num)
