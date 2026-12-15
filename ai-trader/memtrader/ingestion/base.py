"""Interfaces de ingesta desacopladas: mercado (DEX/CEX) y contexto social."""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Protocol

from ..models import Candidate


class MarketSource(Protocol):
    name: str

    def fetch_candidates(self, limit: int = 20) -> list[Candidate]: ...


class SocialSource(Protocol):
    name: str

    def enrich(self, candidate: Candidate) -> Candidate:
        """Rellena social_text, social_mentions_24h, sentiment, founder_active_on_x."""
        ...


def env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"Falta la variable de entorno {name} (ver .env.example)")
    return val


def http_json(url: str, headers: dict[str, str] | None = None, timeout: float = 10) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "memtrader/0.1", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (URLs fijas https)
        return json.loads(r.read().decode())
