"""Adaptadores de mercado Solana. NO VERIFICADOS en este entorno (sin red externa / sin claves).

Dexscreener no da holders ni concentración: se combinan con Birdeye si hay BIRDEYE_API_KEY.
Los nombres de campos siguen la documentación pública; revisar antes de usar.
"""
from __future__ import annotations

from datetime import datetime, timezone

from ..models import Candidate, Signals
from .base import env, http_json


class DexscreenerSource:
    name = "dexscreener"
    BASE = "https://api.dexscreener.com"

    def __init__(self, chain: str = "solana"):
        self.chain = chain

    def fetch_candidates(self, limit: int = 20) -> list[Candidate]:
        profiles = http_json(f"{self.BASE}/token-profiles/latest/v1")
        prof = {p["tokenAddress"]: p for p in profiles if p.get("chainId") == self.chain}
        addrs = list(prof)[:min(limit, 30)]
        if not addrs:
            return []
        pairs = http_json(f"{self.BASE}/tokens/v1/{self.chain}/{','.join(addrs)}")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        out: dict[str, Candidate] = {}
        for p in pairs:
            addr = p["baseToken"]["address"]
            liq = float((p.get("liquidity") or {}).get("usd") or 0)
            if addr in out and out[addr].signals.liquidity_usd >= liq:
                continue  # nos quedamos con el par más líquido
            info = prof.get(addr, {})
            desc = (info.get("description") or "").strip()
            links = {(l.get("type") or l.get("label") or "").lower() for l in info.get("links") or []}
            created = p.get("pairCreatedAt")
            age = (now.timestamp() * 1000 - created) / 3.6e6 if created else 0.0
            out[addr] = Candidate(
                symbol=p["baseToken"]["symbol"], observed_at=now, address=addr, chain=self.chain,
                price_usd=float(p.get("priceUsd") or 0), source=self.name,
                meta_pair=p.get("pairAddress", ""),
                signals=Signals(narrative=desc[:80].lower(), social_text=desc.lower(),
                                # proxy: el proyecto enlaza una cuenta de X (no implica actividad real)
                                founder_active_on_x="twitter" in links or "x" in links,
                                # holders/top10 desconocidos hasta enriquecer (RugCheck/Birdeye) → valores que disparan flags
                                holders=0, top10_holder_pct=100.0,
                                liquidity_usd=liq,
                                buys_h1=int(((p.get("txns") or {}).get("h1") or {}).get("buys") or 0),
                                sells_h1=int(((p.get("txns") or {}).get("h1") or {}).get("sells") or 0),
                                price_change_h1=float((p.get("priceChange") or {}).get("h1") or 0),
                                price_change_h24=float((p.get("priceChange") or {}).get("h24") or 0),
                                mcap_usd=float(p.get("marketCap") or p.get("fdv") or 0),
                                volume_24h_usd=float((p.get("volume") or {}).get("h24") or 0),
                                age_hours=max(age, 0.0)))
        return list(out.values())


    def prices(self, addresses: list[str], ref: dict[str, float] | None = None,
               max_jump: float = 100.0, max_jump_liquid: float = 1000.0) -> dict[str, float | None]:
        """Precio actual (par más líquido) por dirección, para cerrar posiciones en papel.

        - Token que no aparece → no está en el resultado (`review` lo trata como desaparecido).
        - Se prefieren los pares con liquidez. Dexscreener da liquidez 0 a muchos pares de
          pumpswap: su precio suele ser correcto, pero a veces es absurdo (visto +150.000 % en
          30 min). Si solo hay pares sin liquidez y el precio se aleja más de `max_jump` veces
          del de referencia (`ref`, el de entrada), se devuelve `None`: precio no fiable.
        - Aunque el par tenga liquidez, un salto de más de `max_jump_liquid` veces (1000x)
          tampoco es creíble (visto GEN a +19.000.000 % en 1 h): también se devuelve `None`."""
        best: dict[str, tuple[float, float]] = {}
        for i in range(0, len(addresses), 30):
            for p in http_json(f"{self.BASE}/tokens/v1/{self.chain}/{','.join(addresses[i:i+30])}"):
                a = p["baseToken"]["address"]
                liq = float((p.get("liquidity") or {}).get("usd") or 0)
                price = float(p.get("priceUsd") or 0)
                if a not in best or liq > best[a][1]:
                    best[a] = (price, liq)
        out: dict[str, float | None] = {}
        for a, (price, liq) in best.items():
            r = (ref or {}).get(a, 0.0)
            lim = max_jump if liq <= 0 else max_jump_liquid
            if r > 0 and price > 0 and not 1 / lim <= price / r <= lim:
                out[a] = None
            else:
                out[a] = price
        return out


def _x_account(url: str) -> bool:
    import re
    m = re.match(r"https?://(?:www\.)?(?:x|twitter)\.com/([^/?#]+)/?(?:[?#].*)?$", url.strip())
    return bool(m) and m.group(1).lower() not in {"i", "home", "search", "intent", "share"}


def social_info(addresses: list[str], chain: str = "solana") -> dict[str, dict]:
    """Presencia social gratuita desde el perfil de Dexscreener (sin API de X).

    Devuelve por dirección: has_x, x_account, has_telegram, has_website, has_image, boosts_active
    y socials_known=True. Un token sin perfil sale con todo a False (eso también es información)."""
    out: dict[str, dict] = {}
    for i in range(0, len(addresses), 30):
        for p in http_json(f"{DexscreenerSource.BASE}/tokens/v1/{chain}/{','.join(addresses[i:i+30])}"):
            a = p["baseToken"]["address"]
            info = p.get("info") or {}
            socials = info.get("socials") or []
            xs = [s.get("url", "") for s in socials if (s.get("type") or "").lower() in ("twitter", "x")]
            cur = out.setdefault(a, {"socials_known": True, "has_x": False, "x_account": False, "has_telegram": False,
                                     "has_website": False, "has_image": False, "boosts_active": 0})
            cur["has_x"] |= bool(xs)
            cur["x_account"] |= any(_x_account(u) for u in xs)
            cur["has_telegram"] |= any((s.get("type") or "").lower() == "telegram" for s in socials)
            cur["has_website"] |= bool(info.get("websites"))
            cur["has_image"] |= bool(info.get("imageUrl"))
            cur["boosts_active"] = max(cur["boosts_active"], int((p.get("boosts") or {}).get("active") or 0))
    for a in addresses:  # sin pares en Dexscreener: consultado, sin presencia
        out.setdefault(a, {"socials_known": True, "has_x": False, "x_account": False, "has_telegram": False,
                           "has_website": False, "has_image": False, "boosts_active": 0})
    return out


class BirdeyeEnricher:
    """Añade holders y concentración top10 vía Birdeye (requiere BIRDEYE_API_KEY)."""
    name = "birdeye"
    BASE = "https://public-api.birdeye.so"

    def enrich(self, c: Candidate) -> Candidate:
        key = env("BIRDEYE_API_KEY")
        data = http_json(f"{self.BASE}/defi/token_overview?address={c.address}",
                         headers={"X-API-KEY": key, "x-chain": c.chain}).get("data", {})
        c.signals.holders = int(data.get("holder") or c.signals.holders)
        return c


class CEXSource:
    """Interfaz preparada para un CEX (p.ej. vía ccxt). Sin implementar en esta versión."""
    name = "cex"

    def fetch_candidates(self, limit: int = 20) -> list[Candidate]:
        raise NotImplementedError("Adaptador CEX pendiente: implementar con la API del exchange.")
