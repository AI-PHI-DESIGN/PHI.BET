"""Configuración única con valores seguros por defecto."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any


@dataclass
class GeneralCfg:
    market: str = "solana-memecoins"
    db_path: str = "data/memtrader.db"
    bankroll_eur: float = 1000.0


@dataclass
class RetrievalCfg:
    k: int = 8
    min_similarity: float = 0.80
    min_neighbors: int = 3


@dataclass
class DecisionCfg:
    outcome_clip_low: float = -100.0
    outcome_clip_high: float = 200.0
    buy_score: float = 25.0
    watch_score: float = 0.0
    min_win_ratio: float = 0.5


@dataclass
class RiskCfg:
    max_position_pct: float = 0.02
    daily_loss_kill_pct: float = 0.05
    max_open_positions: int = 3
    max_trades_per_day: int = 5
    min_liquidity_usd: float = 20_000.0
    max_top10_holder_pct: float = 60.0
    min_holders: int = 150
    min_lp_locked_pct: float = 90.0     # pool sin bloquear/quemar → pueden retirar la liquidez
    max_mcap_liq_ratio: float = 30.0    # mcap muy por encima de la liquidez → no podrás vender sin hundir el precio
    max_drop_h1_pct: float = -50.0      # no comprar "cuchillos cayendo"
    min_buy_share_h1: float = 0.40      # presión vendedora dominante
    max_insiders: int = 10              # redes de insiders (RugCheck) toleradas; casi todo memecoin tiene alguna


@dataclass
class CostsCfg:
    fee_pct: float = 0.25
    slippage_pct: float = 1.0


@dataclass
class ExitsCfg:
    stop_loss_pct: float = -30.0
    take_profit_pct: float = 100.0
    max_hold_hours: float = 24.0
    breakeven: bool = True          # protección de entrada: si llegó a estar en positivo, no se pierde


@dataclass
class LLMCfg:
    enabled: bool = False
    model: str = "claude-sonnet-5-5"


@dataclass
class Config:
    general: GeneralCfg = field(default_factory=GeneralCfg)
    retrieval: RetrievalCfg = field(default_factory=RetrievalCfg)
    decision: DecisionCfg = field(default_factory=DecisionCfg)
    risk: RiskCfg = field(default_factory=RiskCfg)
    costs: CostsCfg = field(default_factory=CostsCfg)
    exits: ExitsCfg = field(default_factory=ExitsCfg)
    llm: LLMCfg = field(default_factory=LLMCfg)

    def __post_init__(self) -> None:
        r = self.risk
        if not 0 < r.max_position_pct <= 0.1:
            raise ValueError("max_position_pct debe estar en (0, 0.10]")
        if not 0 < r.daily_loss_kill_pct <= 0.5:
            raise ValueError("daily_loss_kill_pct debe estar en (0, 0.5]")
        e = self.exits
        if not (-100 < e.stop_loss_pct < 0 < e.take_profit_pct and e.max_hold_hours > 0):
            raise ValueError("exits: stop_loss < 0 < take_profit y max_hold_hours > 0")
        if not -1 <= self.retrieval.min_similarity <= 1:
            raise ValueError("min_similarity debe estar en [-1, 1]")


def _build(cls: type, data: dict[str, Any]) -> Any:
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"Claves desconocidas en {cls.__name__}: {sorted(unknown)}")
    return cls(**data)


def load_config(path: str | Path | None = None) -> Config:
    if path is None or not Path(path).exists():
        return Config()
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    sections = {f.name: f.default_factory for f in fields(Config)}  # type: ignore[misc]
    built = {}
    for name, factory in sections.items():
        built[name] = _build(type(factory()), raw.get(name, {}))
    return Config(**built)
