"""Fuentes mock offline (datos de ejemplo). Se usan en la demo y los tests."""
from __future__ import annotations

from ..models import Candidate


class MockMarketSource:
    name = "mock"

    def __init__(self, candidates: list[Candidate]):
        self._c = candidates

    def fetch_candidates(self, limit: int = 20) -> list[Candidate]:
        return self._c[:limit]


class MockSocialSource:
    """No toca nada: los candidatos de ejemplo ya traen su contexto social."""
    name = "mock-x"

    def enrich(self, candidate: Candidate) -> Candidate:
        return candidate
