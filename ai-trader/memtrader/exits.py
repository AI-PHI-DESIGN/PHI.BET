"""Reglas de salida: stop-loss, take-profit y salida por tiempo.

Se evalúan sobre las marcas de precio que se toman en cada `review`. Con revisiones cada pocas
horas, el precio puede haber atravesado el stop entre dos marcas: se vende al precio de la marca
(con su hueco), no al nivel del stop. Es una aproximación conservadora y honesta.
"""
from __future__ import annotations

from .config import ExitsCfg


def exit_reason(entry_price: float, price: float, age_hours: float, cfg: ExitsCfg) -> str | None:
    if price <= 0:
        return "token sin precio (desaparecido)"
    ret = 100.0 * (price / entry_price - 1.0)
    if ret <= cfg.stop_loss_pct:
        return f"stop-loss ({ret:+.0f}%)"
    if ret >= cfg.take_profit_pct:
        return f"take-profit ({ret:+.0f}%)"
    if age_hours >= cfg.max_hold_hours:
        return f"tiempo máximo {cfg.max_hold_hours:.0f} h ({ret:+.0f}%)"
    return None
