"""Redacción del razonamiento. NUNCA decide: la acción y el tamaño ya vienen fijados por código.

TemplateNarrator: determinista, offline.
ClaudeNarrator: opcional (llm.enabled + ANTHROPIC_API_KEY). Solo recibe los datos de la decisión
y los recuerdos recuperados; se le prohíbe añadir datos. Si falla, se usa la plantilla.
NO VERIFICADO en este entorno (sin clave).
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Protocol

from .models import Decision


class Narrator(Protocol):
    def narrate(self, d: Decision) -> str: ...


def _fmt_neighbor(i: int, n) -> str:
    m = n.memory
    s = m.signals
    tag = "GANÓ" if m.is_win else "PERDIÓ"
    return (f"  #{i} {m.symbol:<9} sim={n.similarity:.3f}  {tag} {m.outcome_pct:+.1f}%  "
            f"[{s.narrative}; liq {s.liquidity_usd/1e3:.0f}k$, holders {s.holders}, "
            f"top10 {s.top10_holder_pct:.0f}%, dev vendió {s.dev_sold_pct:.0f}%] cerrada {m.exit_time:%Y-%m-%d}")


class TemplateNarrator:
    def narrate(self, d: Decision) -> str:
        lines = [f"{d.candidate.symbol}: {d.action.value}  (score {d.score:+.1f}%, tamaño {d.position_eur:.2f} €)"]
        lines += [f"  - {r}" for r in d.reasons]
        if d.neighbors:
            lines.append("  Recuerdos usados:")
            lines += [_fmt_neighbor(i + 1, n) for i, n in enumerate(d.neighbors)]
        return "\n".join(lines)


class ClaudeNarrator:
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, model: str):
        self.model = model
        self.fallback = TemplateNarrator()

    def narrate(self, d: Decision) -> str:
        base = self.fallback.narrate(d)
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            return base
        prompt = (
            "Eres el redactor de un sistema de paper trading. La decisión YA está tomada por reglas "
            "deterministas y no puedes cambiarla. Explica en 3-5 frases en español por qué, usando "
            "EXCLUSIVAMENTE los datos de abajo. No inventes cifras ni hechos. No recomiendes operar con "
            "dinero real.\n\n" + base)
        body = json.dumps({"model": self.model, "max_tokens": 400,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(self.URL, body, {"x-api-key": key, "anthropic-version": "2023-06-01",
                                                      "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310
                text = json.loads(r.read())["content"][0]["text"]
        except Exception as e:  # noqa: BLE001
            return base + f"\n  (LLM no disponible: {type(e).__name__}; se usa la plantilla)"
        return base + "\n  Redacción LLM (no vinculante):\n  " + text.strip()
