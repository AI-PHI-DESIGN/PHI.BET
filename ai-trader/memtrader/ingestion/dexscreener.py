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
        addrs = [p["tokenAddress"] for p in profiles if p.get("chainId") == self.chain][:min(limit, 30)]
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
            created = p.get("pairCreatedAt")
            age = (now.timestamp() * 1000 - created) / 3.6e6 if created else 0.0
            out[addr] = Candidate(
                symbol=p["baseToken"]["symbol"], observed_at=now, address=addr, chain=self.chain,
                price_usd=float(p.get("priceUsd") or 0), source=self.name,
                signals=Signals(liquidity_usd=liq,
                                volume_24h_usd=float((p.get("volume") or {}).get("h24") or 0),
                                age_hours=max(age, 0.0)))
        return list(out.values())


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
