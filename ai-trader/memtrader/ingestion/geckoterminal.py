"""GeckoTerminal (API pública, sin clave): segunda fuente de tokens nuevos de Solana.

Combina `trending_pools` (lo que se mueve ahora) y `new_pools` (recién creados con algo de volumen).
Solo se usa para OBSERVAR el presente; el resultado se mide después con `review`, sin lookahead.
La versión gratuita no da historial antiguo (máx. 10 páginas de pools nuevos = minutos), así que
NO se usa para rellenar memoria con el pasado: solo quedaría lo que sobrevivió (sesgo de supervivencia).
Límite público aprox. 30 peticiones/min.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from ..models import Candidate, Signals
from .base import http_json


def _f(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


class GeckoTerminalSource:
    name = "geckoterminal"
    BASE = "https://api.geckoterminal.com/api/v2/networks"

    def __init__(self, chain: str = "solana", new_pages: int = 2, min_volume_h1: float = 1000.0,
                 max_age_hours: float = 72.0):
        self.chain, self.new_pages, self.min_volume_h1 = chain, new_pages, min_volume_h1
        self.max_age_hours = max_age_hours  # memecoins nuevas, no tokens grandes (WETH, RAY...)

    def _pools(self) -> list[dict]:
        urls = [f"{self.BASE}/{self.chain}/trending_pools?duration=1h&page=1"]
        urls += [f"{self.BASE}/{self.chain}/new_pools?page={p}" for p in range(1, self.new_pages + 1)]
        out: list[dict] = []
        for i, u in enumerate(urls):
            if i:
                time.sleep(6)  # el límite público real es más estricto que el anunciado
            for intento in (1, 2):
                try:
                    out += http_json(u, headers={"Accept": "application/json"}).get("data", [])
                    break
                except Exception as ex:  # noqa: BLE001  429/5xx: esperar una vez y, si no, saltar
                    if intento == 2:
                        print(f"  (geckoterminal: se salta {u.rsplit('/', 1)[-1]}: {type(ex).__name__} {ex})")
                    else:
                        time.sleep(20)
        return out

    def fetch_candidates(self, limit: int = 30) -> list[Candidate]:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        best: dict[str, tuple[float, Candidate]] = {}
        for pool in self._pools():
            a = pool.get("attributes", {})
            base = ((pool.get("relationships") or {}).get("base_token") or {}).get("data") or {}
            addr = (base.get("id") or "").split("_", 1)[-1]
            if not addr or addr.startswith("So1111"):
                continue
            vol, tx = a.get("volume_usd") or {}, a.get("transactions") or {}
            if _f(vol.get("h1")) < self.min_volume_h1:
                continue  # polvo: casi sin actividad
            liq, pc = _f(a.get("reserve_in_usd")), a.get("price_change_percentage") or {}
            created = a.get("pool_created_at")
            age = (now - datetime.fromisoformat(created.replace("Z", ""))).total_seconds() / 3600 if created else 0.0
            if age > self.max_age_hours:
                continue
            name = (a.get("name") or "").split(" / ")[0]
            c = Candidate(
                symbol=name[:20] or addr[:6], observed_at=now, address=addr, chain=self.chain,
                price_usd=_f(a.get("base_token_price_usd")), source=self.name, meta_pair=a.get("address", ""),
                signals=Signals(narrative=name.lower(), social_text="",
                                holders=0, top10_holder_pct=100.0,  # desconocidos hasta RugCheck
                                liquidity_usd=liq,
                                buys_h1=int(_f((tx.get("h1") or {}).get("buys"))),
                                sells_h1=int(_f((tx.get("h1") or {}).get("sells"))),
                                unique_buyers_h1=int(_f((tx.get("h1") or {}).get("buyers", -1))),
                                unique_sellers_h1=int(_f((tx.get("h1") or {}).get("sellers", -1))),
                                price_change_h1=_f(pc.get("h1")), price_change_h24=_f(pc.get("h24")),
                                mcap_usd=_f(a.get("market_cap_usd")) or _f(a.get("fdv_usd")),
                                volume_24h_usd=_f(vol.get("h24")), age_hours=max(age, 0.0)))
            if addr not in best or liq > best[addr][0]:
                best[addr] = (liq, c)
        cands = [c for _, c in best.values() if c.price_usd > 0]
        cands.sort(key=lambda c: c.signals.volume_24h_usd, reverse=True)
        return cands[:limit]


class CombinedSource:
    """Varias fuentes a la vez, sin repetir token (gana la primera)."""
    def __init__(self, *sources):
        self.sources = sources
        self.name = "+".join(s.name for s in sources)

    def fetch_candidates(self, limit: int = 30) -> list[Candidate]:
        seen: dict[str, Candidate] = {}
        for s in self.sources:
            try:
                cs = s.fetch_candidates(limit)
            except Exception as ex:  # noqa: BLE001  una fuente caída no tumba las demás
                print(f"  ({s.name} falló: {type(ex).__name__}: {ex})")
                continue
            for c in cs:
                seen.setdefault(c.address, c)
        return list(seen.values())
