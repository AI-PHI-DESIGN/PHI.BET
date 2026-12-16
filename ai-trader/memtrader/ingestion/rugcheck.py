"""Holders y riesgos on-chain vía RugCheck (API pública, sin clave). Verificado con la API real el 15-12-2026.

- holders = totalHolders
- top10_holder_pct = suma del % de los 10 mayores holders EXCLUYENDO pools/AMMs (direcciones de
  `markets` y `knownAccounts`, y el par de Dexscreener), que si no inflarían la concentración.
- mint/freeze authority activas y `rugged` → flags de riesgo duros.
"""
from __future__ import annotations

import time
import urllib.error

from ..models import Candidate
from .base import http_json


class RugCheckEnricher:
    name = "rugcheck"
    BASE = "https://api.rugcheck.xyz/v1"

    def __init__(self, pause_s: float = 0.4, retries: int = 3):
        self.pause_s = pause_s
        self.retries = retries

    def _report(self, mint: str) -> dict:
        for i in range(self.retries):
            try:
                time.sleep(self.pause_s)
                return http_json(f"{self.BASE}/tokens/{mint}/report", timeout=30)
            except urllib.error.HTTPError as e:
                if e.code != 429 or i == self.retries - 1:
                    raise
                time.sleep(2 ** (i + 1))
        return {}

    @staticmethod
    def apply(c: Candidate, r: dict, exclude: set[str] | None = None) -> Candidate:
        pools = set(exclude or ())
        pools |= {m.get("pubkey", "") for m in r.get("markets") or []}
        pools |= {m.get("liquidityA", "") for m in r.get("markets") or []}
        pools |= {m.get("liquidityB", "") for m in r.get("markets") or []}
        known = r.get("knownAccounts") or {}
        if isinstance(known, dict):
            pools |= set(known)
        holders = [h for h in r.get("topHolders") or []
                   if h.get("owner") not in pools and h.get("address") not in pools]
        s = c.signals
        s.holders = int(r.get("totalHolders") or 0)
        s.top10_holder_pct = round(sum(float(h.get("pct") or 0) for h in holders[:10]), 1)
        s.mint_authority = bool(r.get("mintAuthority"))
        s.freeze_authority = bool(r.get("freezeAuthority"))
        s.rugged = bool(r.get("rugged"))
        locks = [float((m.get("lp") or {}).get("lpLockedPct")) for m in r.get("markets") or []
                 if (m.get("lp") or {}).get("lpLockedPct") is not None]
        if locks:
            s.lp_locked_pct = round(max(locks), 1)
        s.insiders_detected = int(r.get("graphInsidersDetected") or 0)
        supply = float((r.get("token") or {}).get("supply") or 0)
        if supply > 0 and r.get("creatorBalance") is not None:
            s.creator_pct = round(100.0 * float(r["creatorBalance"]) / supply, 2)
        if isinstance(r.get("creatorTokens"), list):
            s.creator_prior_tokens = len(r["creatorTokens"])
        if r.get("score_normalised") is not None:
            s.rugcheck_score = float(r["score_normalised"])
        return c

    def enrich(self, c: Candidate) -> Candidate:
        return self.apply(c, self._report(c.address), exclude={c.meta_pair} if c.meta_pair else None)
