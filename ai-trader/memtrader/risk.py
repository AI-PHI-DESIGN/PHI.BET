"""Reglas de riesgo duras. Se aplican en código; ningún LLM puede saltárselas."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .config import RiskCfg


@dataclass
class RiskState:
    bankroll: float
    day: date | None = None
    day_start_equity: float = 0.0
    realized_today: float = 0.0
    trades_today: int = 0
    open_positions: int = 0
    killed_days: set[date] = field(default_factory=set)


class RiskManager:
    def __init__(self, cfg: RiskCfg, bankroll: float):
        self.cfg = cfg
        self.state = RiskState(bankroll=bankroll, day_start_equity=bankroll)

    def roll_day(self, today: date) -> None:
        st = self.state
        if st.day != today:
            st.day, st.day_start_equity = today, st.bankroll
            st.realized_today, st.trades_today = 0.0, 0

    def kill_switch_active(self) -> bool:
        st = self.state
        if st.day in st.killed_days:
            return True
        if st.day_start_equity > 0 and -st.realized_today >= self.cfg.daily_loss_kill_pct * st.day_start_equity:
            if st.day is not None:
                st.killed_days.add(st.day)
            return True
        return False

    def check_entry(self, today: date) -> tuple[bool, str]:
        self.roll_day(today)
        st = self.state
        if self.kill_switch_active():
            return False, f"kill-switch: pérdida del día ≥ {self.cfg.daily_loss_kill_pct:.0%}"
        if st.open_positions >= self.cfg.max_open_positions:
            return False, f"máx. posiciones abiertas ({self.cfg.max_open_positions})"
        if st.trades_today >= self.cfg.max_trades_per_day:
            return False, f"máx. operaciones por día ({self.cfg.max_trades_per_day})"
        return True, "ok"

    def position_size(self, requested: float | None = None) -> float:
        cap = self.cfg.max_position_pct * self.state.bankroll
        size = cap if requested is None else min(requested, cap)
        return max(0.0, round(size, 2))

    def on_open(self, today: date) -> None:
        self.roll_day(today)
        self.state.open_positions += 1
        self.state.trades_today += 1

    def on_close(self, pnl_eur: float, today: date) -> None:
        self.roll_day(today)
        self.state.open_positions = max(0, self.state.open_positions - 1)
        self.state.bankroll += pnl_eur
        self.state.realized_today += pnl_eur
