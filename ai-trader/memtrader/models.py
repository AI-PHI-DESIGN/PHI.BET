"""Modelos de dominio."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


@dataclass
class Signals:
    """Señales observables ANTES de entrar en la operación."""
    narrative: str = ""                 # p.ej. "ai agents", "dog meme"
    social_text: str = ""               # resumen/keywords del contexto en X
    liquidity_usd: float = 0.0
    volume_24h_usd: float = 0.0
    holders: int = 0
    top10_holder_pct: float = 100.0
    social_mentions_24h: int = 0
    sentiment: float = 0.0              # -1..1
    founder_active_on_x: bool = False
    dev_sold_pct: float = 0.0           # % del supply del dev vendido
    age_hours: float = 0.0
    mint_authority: bool = False        # el creador aún puede emitir más tokens
    freeze_authority: bool = False      # el creador puede congelar cuentas
    rugged: bool = False
    # flujo de órdenes y momentum (Dexscreener)
    buys_h1: int = 0
    sells_h1: int = 0
    price_change_h1: float = 0.0        # %
    price_change_h24: float = 0.0       # %
    mcap_usd: float = 0.0
    # on-chain (RugCheck); -1 = desconocido
    lp_locked_pct: float = -1.0
    insiders_detected: int = 0
    # presencia social gratuita (perfil de Dexscreener); socials_known=False = no se consultó
    socials_known: bool = False
    has_x: bool = False                 # enlaza algo de X (cuenta, post o comunidad)
    x_account: bool = False             # ese enlace es una cuenta propia, no un post ajeno
    has_telegram: bool = False
    has_website: bool = False
    has_image: bool = False
    boosts_active: int = 0              # boosts pagados en Dexscreener ahora mismo
    # datos que usan los bots serios (16-12-2026); -1 = desconocido
    unique_buyers_h1: int = -1          # carteras distintas que compraron en 1 h (GeckoTerminal)
    unique_sellers_h1: int = -1         # carteras distintas que vendieron en 1 h (GeckoTerminal)
    creator_pct: float = -1.0           # % del supply que conserva el creador (RugCheck)
    creator_prior_tokens: int = -1      # tokens que el creador lanzó antes (RugCheck, si lo sabe)
    rugcheck_score: float = -1.0        # puntuación de riesgo normalizada de RugCheck (más = peor)

    @property
    def buy_share_h1(self) -> float:
        n = self.buys_h1 + self.sells_h1
        return self.buys_h1 / n if n else 0.5

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Signals":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Candidate:
    symbol: str
    observed_at: datetime
    signals: Signals
    price_usd: float = 0.0
    chain: str = "solana"
    address: str = ""
    source: str = "mock"
    meta_pair: str = ""                 # dirección del par/pool (para excluirlo de holders)


@dataclass
class TradeMemory:
    """Operación pasada (ganadora o perdedora) con las señales previas y el resultado real."""
    symbol: str
    signals: Signals
    outcome_pct: float                  # resultado neto real, p.ej. -60.0 o +140.0
    entry_time: datetime
    exit_time: datetime
    source: str = "manual"
    id: int | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def is_win(self) -> bool:
        return self.outcome_pct > 0


@dataclass
class Neighbor:
    memory: TradeMemory
    similarity: float


class Action(str, Enum):
    PAPER_BUY = "PAPER_BUY"
    WATCH = "WATCH"
    SKIP = "SKIP"


@dataclass
class Decision:
    candidate: Candidate
    action: Action
    score: float
    neighbors: list[Neighbor]
    wins: int
    losses: int
    risk_flags: list[str]
    reasons: list[str]
    position_eur: float = 0.0
    narrative_text: str = ""
