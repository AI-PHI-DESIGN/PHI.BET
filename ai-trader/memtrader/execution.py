"""Ejecución. SOLO paper trading: no hay claves privadas, no se firma nada, no se envía nada a ninguna red."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from .config import CostsCfg


@dataclass
class Fill:
    symbol: str
    side: str
    size_eur: float
    ref_price: float
    fill_price: float
    fee_eur: float
    at: datetime


class Executor(Protocol):
    """Interfaz preparada para futuras implementaciones. La única activa es PaperExecutor."""
    def buy(self, symbol: str, size_eur: float, ref_price: float, at: datetime) -> Fill: ...
    def sell(self, symbol: str, size_eur: float, ref_price: float, at: datetime) -> Fill: ...


class PaperExecutor:
    is_live = False

    def __init__(self, costs: CostsCfg):
        self.costs = costs

    def buy(self, symbol: str, size_eur: float, ref_price: float, at: datetime) -> Fill:
        px = ref_price * (1 + self.costs.slippage_pct / 100)
        return Fill(symbol, "buy", size_eur, ref_price, px, size_eur * self.costs.fee_pct / 100, at)

    def sell(self, symbol: str, size_eur: float, ref_price: float, at: datetime) -> Fill:
        px = ref_price * (1 - self.costs.slippage_pct / 100)
        return Fill(symbol, "sell", size_eur, ref_price, px, size_eur * self.costs.fee_pct / 100, at)

    def round_trip_pnl(self, size_eur: float, entry_ref: float, exit_ref: float,
                       at_in: datetime, at_out: datetime) -> tuple[float, float]:
        """Devuelve (pnl_eur, pnl_pct) neto de fees y slippage para una posición de `size_eur`."""
        b = self.buy("", size_eur, entry_ref, at_in)
        units = (size_eur - b.fee_eur) / b.fill_price
        gross_out = units * self.sell("", 0, exit_ref, at_out).fill_price
        fee_out = gross_out * self.costs.fee_pct / 100
        pnl = gross_out - fee_out - size_eur
        return pnl, 100 * pnl / size_eur


def make_executor(kind: str, costs: CostsCfg) -> Executor:
    if kind != "paper":
        raise NotImplementedError("Solo existe el executor 'paper' en esta versión. Nada de dinero real.")
    return PaperExecutor(costs)
