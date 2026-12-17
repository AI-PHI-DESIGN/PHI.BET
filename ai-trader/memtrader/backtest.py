"""Backtest / paper trading por eventos, sin lookahead.

- Un candidato en t solo ve recuerdos con exit_time < t (filtro en MemoryStore.search).
- El precio de salida de una posición solo se usa al llegar su exit_time.
- Al cerrarse, la operación en papel se convierte en recuerdo con exit_time real, así que
  tampoco la ven candidatos anteriores a ese cierre.
- Costes (fee + slippage) aplicados en cada lado.
"""
from __future__ import annotations

import heapq
import uuid
from dataclasses import dataclass
from datetime import datetime

from .agent import Agent
from .models import Action
from .sample_data import BacktestCandidate


@dataclass
class Metrics:
    trades: int
    wins: int
    win_rate: float
    pnl_eur: float
    pnl_per_trade: float
    max_drawdown_eur: float
    max_drawdown_pct: float
    final_bankroll: float
    decisions: dict[str, int]
    baseline_nothing_eur: float = 0.0
    baseline_buy_all_eur: float = 0.0

    def render(self) -> str:
        d = ", ".join(f"{k}={v}" for k, v in self.decisions.items())
        return "\n".join([
            f"Decisiones: {d}",
            f"Operaciones cerradas: {self.trades}  |  win rate: {self.win_rate:.0%} ({self.wins}/{self.trades})",
            f"PnL total: {self.pnl_eur:+.2f} €  |  por operación: {self.pnl_per_trade:+.2f} €",
            f"Drawdown máx.: {self.max_drawdown_eur:.2f} € ({self.max_drawdown_pct:.2%})",
            f"Bankroll final: {self.final_bankroll:.2f} €",
            f"Comparación → no hacer nada: {self.baseline_nothing_eur:+.2f} €  |  "
            f"comprar todo (mismo tamaño y costes, sin filtro): {self.baseline_buy_all_eur:+.2f} €",
        ])


def compute_metrics(pnls: list[float], start_bankroll: float, decisions: dict[str, int]) -> Metrics:
    equity, peak, dd, dd_pct = start_bankroll, start_bankroll, 0.0, 0.0
    for p in pnls:
        equity += p
        peak = max(peak, equity)
        if peak - equity > dd:
            dd, dd_pct = peak - equity, (peak - equity) / peak
    wins = sum(1 for p in pnls if p > 0)
    n = len(pnls)
    return Metrics(n, wins, wins / n if n else 0.0, sum(pnls), sum(pnls) / n if n else 0.0,
                   dd, dd_pct, equity, decisions)


def run_backtest(agent: Agent, items: list[BacktestCandidate], learn: bool = True) -> Metrics:
    run_id = "bt-" + uuid.uuid4().hex[:8]
    start = agent.risk.state.bankroll
    counts = {a.value: 0 for a in Action}
    # cola de eventos: (time, prioridad, seq, payload). Cierres (0) antes que entradas (1) a igual hora.
    events: list[tuple[datetime, int, int, object]] = []
    for i, it in enumerate(items):
        heapq.heappush(events, (it.candidate.observed_at, 1, i, it))
    seq = len(items)
    pnls: list[float] = []
    while events:
        t, kind, _, payload = heapq.heappop(events)
        if kind == 1:
            it: BacktestCandidate = payload  # type: ignore[assignment]
            d, pos_id = agent.act(it.candidate, run_id)
            counts[d.action.value] += 1
            if pos_id is not None:
                seq += 1
                heapq.heappush(events, (it.exit_time, 0, seq, (pos_id, d.position_eur, it)))
        else:
            pos_id, size, it = payload  # type: ignore[misc]
            pnls.append(agent.close(pos_id, size, it.candidate.price_usd, it.exit_price,
                                    it.candidate.observed_at, it.exit_time, learn=learn))
    m = compute_metrics(pnls, start, counts)
    size = agent.cfg.risk.max_position_pct * start
    m.baseline_buy_all_eur = sum(
        agent.executor.round_trip_pnl(size, it.candidate.price_usd, it.exit_price,
                                      it.candidate.observed_at, it.exit_time)[0] for it in items)
    return m
