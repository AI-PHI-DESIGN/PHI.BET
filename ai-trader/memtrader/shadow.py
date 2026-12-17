"""Agente en sombra (v2): decide en papel junto al actual, sin sustituirlo.

Por qué existe (análisis del 16-12-2026 con 191 recuerdos reales):
- El agente actual mezcla el nombre del token con sus cifras. Los nombres casi nunca coinciden,
  así que la similitud rara vez pasa de 0,5 y con el umbral de 0,80 no compra nunca.
- Los filtros duros bloqueaban 177 de 191 tokens, y los que pasaban acabaron peor.

Cambios del v2:
1. Compara por cifras de mercado estandarizadas (z-score con la media y la desviación de los
   recuerdos ya cerrados en ese momento, sin mirar el futuro). El texto pesa poco.
2. Sin umbral fijo: usa siempre los k recuerdos más parecidos (similitud = 1 / (1 + distancia)).
3. Solo vetan los filtros de seguridad: rug, mint/freeze authority, LP sin bloquear y liquidez
   mínima (risk.min_liquidity_usd; 0 = desconocida también veta). Los demás (holders, top10, insiders, momentum…) ya están dentro de la comparación.
4. Sus posiciones en papel van con run_id="sombra" y NO crean recuerdos al cerrarse (el mismo
   token ya entra en la memoria como observación), así no se duplica nada.
5. Presencia social gratuita (X/Telegram/web/imagen/boosts del perfil de Dexscreener): entra en la
   comparación cuando haya al menos 50 recuerdos que la tengan; lo desconocido se imputa con la media.
"""
from __future__ import annotations

import math
import statistics as st
from dataclasses import dataclass
from datetime import datetime

from .config import Config
from .decision import clip
from .embedding import _bucket, _tokens, normalize, numeric_features
from .journal import Journal
from .memory import SQLiteMemoryStore
from .models import Action, Candidate, Decision, Neighbor, Signals

RUN_ID = "sombra"
REAL = {"observed", "paper", "shared"}
# Índices de numeric_features que no aportan sin datos de X (menciones, sentimiento, fundador).
NO_X = {4, 5, 6}


@dataclass
class ShadowCfg:
    k: int = 8
    min_neighbors: int = 8
    text_weight: float = 0.5        # peso del texto frente a ~12 features con z-score (norma ~3,5)
    text_dim: int = 64
    buy_score: float = 25.0
    watch_score: float = 0.0
    min_win_ratio: float = 0.375    # 3 de 8: la base es ~17 % de ganadores
    max_open: int = 3
    max_per_day: int = 5
    min_social_known: int = 50      # recuerdos con presencia social antes de usarla al comparar


def safety_flags(s: Signals, cfg: Config) -> list[str]:
    out = []
    if s.rugged:
        out.append("RugCheck marca el token como rugged")
    if s.mint_authority:
        out.append("mint authority activa")
    if s.freeze_authority:
        out.append("freeze authority activa")
    if s.liquidity_usd < cfg.risk.min_liquidity_usd:
        out.append("liquidez desconocida (0 $)" if s.liquidity_usd <= 0 else
                   f"liquidez {s.liquidity_usd:,.0f}$ < {cfg.risk.min_liquidity_usd:,.0f}$")
    if 0 <= s.lp_locked_pct < cfg.risk.min_lp_locked_pct:
        out.append(f"solo {s.lp_locked_pct:.0f}% de la liquidez bloqueada (mín. {cfg.risk.min_lp_locked_pct:.0f}%)")
    return out


def social_features(s: Signals) -> list[float] | None:
    """Presencia social gratuita (perfil de Dexscreener). None = no se consultó."""
    if not s.socials_known:
        return None
    return [float(s.has_x), float(s.x_account), float(s.has_telegram), float(s.has_website),
            float(s.has_image), math.log10(1 + max(0, s.boosts_active))]


EXTRA = ("unique_buyers_h1", "unique_sellers_h1", "creator_pct", "creator_prior_tokens", "rugcheck_score")


def extra_features(s: Signals) -> list[float | None]:
    """Datos de flujo y creador (16-12-2026). None = desconocido (-1). Conteos en log10."""
    out: list[float | None] = []
    for name in EXTRA:
        v = getattr(s, name)
        out.append(None if v is None or v < 0 else
                   (math.log10(1 + v) if name in ("unique_buyers_h1", "unique_sellers_h1", "creator_prior_tokens")
                    else float(v)))
    return out


def _base(s: Signals) -> list[float]:
    return [x for i, x in enumerate(numeric_features(s)) if i not in NO_X]


class ShadowAgent:
    def __init__(self, cfg: Config, store: SQLiteMemoryStore, journal: Journal, scfg: ShadowCfg | None = None):
        self.cfg, self.store, self.journal, self.s = cfg, store, journal, scfg or ShadowCfg()

    def _vec(self, sig: Signals, mu: list[float], sd: list[float], soc_mu: list[float] | None,
             ext_mu: dict[int, float] | None = None) -> list[float]:
        f = _base(sig)
        if soc_mu is not None:  # lo desconocido se imputa con la media de lo conocido (z = 0)
            f += social_features(sig) or soc_mu
        if ext_mu:
            ex = extra_features(sig)
            f += [ex[i] if ex[i] is not None else m for i, m in sorted(ext_mu.items())]
        z = [(x - m) / d for x, m, d in zip(f, mu, sd)]
        text = [0.0] * self.s.text_dim
        for tok in _tokens(f"{sig.narrative} {sig.social_text}"):
            i, sign = _bucket(tok, self.s.text_dim)
            text[i] += sign
        return z + [x * self.s.text_weight for x in normalize(text)]

    @staticmethod
    def _raw(sig: Signals, soc_mu: list[float] | None, ext_mu: dict[int, float]) -> list[float]:
        f = _base(sig) + ((social_features(sig) or soc_mu) if soc_mu else [])
        ex = extra_features(sig)
        return f + [ex[i] if ex[i] is not None else m for i, m in sorted(ext_mu.items())]

    def neighbors(self, sig: Signals, before: datetime) -> list[Neighbor]:
        past = [m for m in self.store.all() if m.source in REAL and m.exit_time < before]
        if len(past) < self.s.min_neighbors:
            return []
        known = [f for f in (social_features(m.signals) for m in past) if f is not None]
        soc_mu = [st.mean(c) for c in zip(*known)] if len(known) >= self.s.min_social_known else None
        ext_mu: dict[int, float] = {}  # cada dato nuevo entra cuando lo tienen bastantes recuerdos
        ex_past = [extra_features(m.signals) for m in past]
        for i in range(len(EXTRA)):
            vals = [e[i] for e in ex_past if e[i] is not None]
            if len(vals) >= self.s.min_social_known:
                ext_mu[i] = st.mean(vals)
        feats = [self._raw(m.signals, soc_mu, ext_mu) for m in past]
        mu = [st.mean(c) for c in zip(*feats)]
        sd = [st.pstdev(c) or 1.0 for c in zip(*feats)]
        q = self._vec(sig, mu, sd, soc_mu, ext_mu)
        scored = [(1.0 / (1.0 + math.dist(q, self._vec(m.signals, mu, sd, soc_mu, ext_mu))), m) for m in past]
        scored.sort(key=lambda t: t[0], reverse=True)
        return [Neighbor(m, sim) for sim, m in scored[: self.s.k]]

    def evaluate(self, c: Candidate) -> Decision:
        d, s = self.cfg.decision, self.s
        nb = self.neighbors(c.signals, c.observed_at)
        flags = safety_flags(c.signals, self.cfg)
        wins = sum(1 for n in nb if n.memory.is_win)
        if len(nb) < s.min_neighbors:
            return Decision(c, Action.SKIP, 0.0, nb, wins, len(nb) - wins, flags,
                            [f"v2: memoria insuficiente ({len(nb)} de {s.min_neighbors} recuerdos)"])
        w = sum(n.similarity for n in nb)
        score = sum(n.similarity * clip(n.memory.outcome_pct, d.outcome_clip_low, d.outcome_clip_high) for n in nb) / w
        ratio = wins / len(nb)
        reasons = [f"v2: score {score:+.1f}% con los {len(nb)} recuerdos más parecidos; "
                   f"{wins} ganadores ({ratio:.0%}, mínimo {s.min_win_ratio:.0%})"]
        if flags:
            reasons.append("veto de seguridad: " + "; ".join(flags))
        if score >= s.buy_score and ratio >= s.min_win_ratio and not flags:
            action = Action.PAPER_BUY
        elif score >= s.watch_score:
            action = Action.WATCH
        else:
            action = Action.SKIP
        return Decision(c, action, score, nb, wins, len(nb) - wins, flags, reasons)

    def _limits_ok(self, today: str, address: str = "") -> tuple[bool, str]:
        q = lambda sql, *a: self.journal.conn.execute(sql, a).fetchone()[0]  # noqa: E731
        if address and q("SELECT COUNT(*) FROM positions WHERE run_id=? AND status='open' AND address=?",
                         RUN_ID, address):
            return False, "ya hay una posición abierta en este token"
        if q("SELECT COUNT(*) FROM positions WHERE run_id=? AND status='open'", RUN_ID) >= self.s.max_open:
            return False, f"máx. {self.s.max_open} posiciones abiertas"
        if q("SELECT COUNT(*) FROM positions WHERE run_id=? AND substr(entry_time,1,10)=?", RUN_ID, today) >= self.s.max_per_day:
            return False, f"máx. {self.s.max_per_day} operaciones por día"
        return True, ""

    def act(self, c: Candidate) -> Decision:
        dec = self.evaluate(c)
        if dec.action is Action.PAPER_BUY:
            ok, why = self._limits_ok(c.observed_at.date().isoformat(), c.address)
            if ok:
                dec.position_eur = round(self.cfg.risk.max_position_pct * self.cfg.general.bankroll_eur, 2)
            else:
                dec.action = Action.WATCH
                dec.reasons.append(f"bloqueado por riesgo: {why}")
        dec.narrative_text = " ".join(dec.reasons)
        did = self.journal.log_decision(dec, RUN_ID)
        if dec.action is Action.PAPER_BUY and dec.position_eur > 0 and c.price_usd > 0:
            self.journal.open_position(did, dec, dec.position_eur, c.price_usd, RUN_ID)
        return dec


__all__ = ["ShadowAgent", "ShadowCfg", "safety_flags", "RUN_ID"]
