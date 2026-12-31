"""Orquestación: recuperar → decidir → aplicar riesgo → (paper) ejecutar → registrar."""
from __future__ import annotations

from datetime import datetime

from .config import Config
from .decision import decide
from .execution import PaperExecutor
from .journal import Journal
from .memory import MemoryStore
from .models import Action, Candidate, Decision
from .narrator import Narrator, TemplateNarrator
from .risk import RiskManager


class Agent:
    def __init__(self, cfg: Config, memory: MemoryStore, journal: Journal,
                 risk: RiskManager | None = None, executor: PaperExecutor | None = None,
                 narrator: Narrator | None = None):
        self.cfg = cfg
        self.memory = memory
        self.journal = journal
        self.risk = risk or RiskManager(cfg.risk, cfg.general.bankroll_eur)
        self.executor = executor or PaperExecutor(cfg.costs)
        self.narrator = narrator or TemplateNarrator()

    def evaluate(self, c: Candidate, as_of: datetime | None = None) -> Decision:
        """`as_of`: solo se usan recuerdos cerrados antes de esa fecha (anti-lookahead)."""
        rc = self.cfg.retrieval
        neighbors = self.memory.search(c.signals, rc.k, rc.min_similarity, before=as_of or c.observed_at)
        d = decide(c, neighbors, self.cfg)
        if d.action is Action.PAPER_BUY:
            ok, why = self.risk.check_entry(c.observed_at.date())
            if ok:
                d.position_eur = self.risk.position_size()
            else:
                d.action = Action.WATCH
                d.reasons.append(f"bloqueado por riesgo: {why}")
        d.narrative_text = self.narrator.narrate(d)
        return d

    def act(self, c: Candidate, run_id: str = "live") -> tuple[Decision, int | None]:
        d = self.evaluate(c)
        did = self.journal.log_decision(d, run_id)
        pos_id = None
        if d.action is Action.PAPER_BUY and d.position_eur > 0:
            fill = self.executor.buy(c.symbol, d.position_eur, c.price_usd, c.observed_at)
            pos_id = self.journal.open_position(did, d, d.position_eur, fill.ref_price, run_id)
            self.risk.on_open(c.observed_at.date())
        return d, pos_id

    def close(self, pos_id: int, size: float, entry_price: float, exit_price: float,
              entry_time: datetime, exit_time: datetime, learn: bool = True) -> float:
        pnl, pct = self.executor.round_trip_pnl(size, entry_price, exit_price, entry_time, exit_time)
        self.journal.close_position(pos_id, exit_time, exit_price, pnl, pct,
                                    self.memory if learn else None)
        self.risk.on_close(pnl, exit_time.date())
        return pnl
