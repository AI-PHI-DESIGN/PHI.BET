"""Decisión determinista y explicable a partir de los recuerdos recuperados."""
from __future__ import annotations

from .config import Config
from .models import Action, Candidate, Decision, Neighbor, Signals


def clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def memory_score(neighbors: list[Neighbor], lo: float, hi: float) -> float:
    """Media de resultados (winsorizados a [lo, hi]) ponderada por similitud."""
    wsum = sum(max(n.similarity, 0.0) for n in neighbors)
    if wsum == 0:
        return 0.0
    return sum(max(n.similarity, 0.0) * clip(n.memory.outcome_pct, lo, hi) for n in neighbors) / wsum


def risk_flags(s: Signals, cfg: Config) -> list[str]:
    """Flags duros: cualquiera de ellos impide PAPER_BUY."""
    r, flags = cfg.risk, []
    if s.liquidity_usd < r.min_liquidity_usd:
        flags.append(f"liquidez {s.liquidity_usd:,.0f}$ < {r.min_liquidity_usd:,.0f}$")
    if s.holders == 0:
        flags.append("holders y concentración desconocidos (sin datos on-chain)")
    elif s.top10_holder_pct > r.max_top10_holder_pct:
        flags.append(f"top10 holders {s.top10_holder_pct:.0f}% > {r.max_top10_holder_pct:.0f}%")
    if 0 < s.holders < r.min_holders:
        flags.append(f"holders {s.holders} < {r.min_holders}")
    if s.rugged:
        flags.append("RugCheck marca el token como rugged")
    if s.mint_authority:
        flags.append("mint authority activa (pueden emitir más tokens)")
    if s.freeze_authority:
        flags.append("freeze authority activa (pueden congelar tu saldo)")
    if 0 <= s.lp_locked_pct < r.min_lp_locked_pct:
        flags.append(f"solo {s.lp_locked_pct:.0f}% de la liquidez bloqueada (mín. {r.min_lp_locked_pct:.0f}%)")
    if s.insiders_detected > r.max_insiders:
        flags.append(f"RugCheck detecta {s.insiders_detected} red(es) de insiders")
    if s.liquidity_usd > 0 and s.mcap_usd / s.liquidity_usd > r.max_mcap_liq_ratio:
        flags.append(f"mcap/liquidez {s.mcap_usd / s.liquidity_usd:.0f}x > {r.max_mcap_liq_ratio:.0f}x")
    if s.price_change_h1 < r.max_drop_h1_pct:
        flags.append(f"cae {s.price_change_h1:.0f}% en 1 h (cuchillo cayendo)")
    if s.buys_h1 + s.sells_h1 >= 20 and s.buy_share_h1 < r.min_buy_share_h1:
        flags.append(f"presión vendedora: {s.buy_share_h1:.0%} compras en 1 h")
    if s.dev_sold_pct > 10:
        flags.append(f"dev ha vendido {s.dev_sold_pct:.0f}% del supply")
    return flags


def decide(candidate: Candidate, neighbors: list[Neighbor], cfg: Config) -> Decision:
    d, rc = cfg.decision, cfg.retrieval
    flags = risk_flags(candidate.signals, cfg)
    wins = sum(1 for n in neighbors if n.memory.is_win)
    losses = len(neighbors) - wins
    reasons: list[str] = []

    if len(neighbors) < rc.min_neighbors:
        reasons.append(f"solo {len(neighbors)} recuerdos con similitud ≥ {rc.min_similarity:.2f} "
                       f"(mínimo {rc.min_neighbors}): sin memoria útil no se opera")
        return Decision(candidate, Action.SKIP, 0.0, neighbors, wins, losses, flags, reasons)

    score = memory_score(neighbors, d.outcome_clip_low, d.outcome_clip_high)
    win_ratio = wins / len(neighbors)
    reasons.append(f"score = {score:+.1f}% (resultado medio de {len(neighbors)} vecinos, "
                   f"ponderado por similitud y recortado a [{d.outcome_clip_low:.0f}, {d.outcome_clip_high:.0f}]%)")
    reasons.append(f"{wins} ganadoras / {losses} perdedoras (ratio {win_ratio:.0%}, mínimo {d.min_win_ratio:.0%})")

    if flags:
        reasons.append("flags de riesgo: " + "; ".join(flags))
    if score >= d.buy_score and win_ratio >= d.min_win_ratio and not flags:
        action = Action.PAPER_BUY
    elif score >= d.watch_score:
        action = Action.WATCH
        if flags:
            reasons.append("no se compra por flags de riesgo")
    else:
        action = Action.SKIP
    return Decision(candidate, action, score, neighbors, wins, losses, flags, reasons)
