"""Compartir recuerdos reales entre usuarios de Oveja Negra.

Solo se exportan datos de mercado (símbolo, dirección del token, señales, resultado y fechas).
Nada personal: ni carteras, ni claves, ni nombres; opcionalmente un alias que elige el usuario.

Reglas al importar:
- Nunca se importan datos sintéticos (`source="sample"`).
- Un token = un recuerdo: se descarta si su dirección ya está en la memoria o en observaciones.
- Se validan fechas y cifras; las líneas inválidas se cuentan y se saltan, sin romper la importación.
- Los recuerdos importados conservan su `exit_time` real, así que el filtro anti-lookahead sigue funcionando.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .journal import Journal
from .memory import SQLiteMemoryStore
from .models import Signals, TradeMemory

FORMAT = "oveja-negra/memories/v1"
SHAREABLE = {"observed", "paper", "shared"}


@dataclass
class ImportReport:
    added: int = 0
    duplicates: int = 0
    invalid: int = 0
    synthetic: int = 0

    def render(self) -> str:
        return (f"Importados {self.added} recuerdos. Saltados: {self.duplicates} duplicados, "
                f"{self.invalid} inválidos, {self.synthetic} sintéticos.")


def export_memories(store: SQLiteMemoryStore, out: str | Path, alias: str = "") -> int:
    n = 0
    with open(out, "w", encoding="utf-8") as f:
        for m in store.all():
            if m.source not in SHAREABLE or not m.meta.get("address"):
                continue
            f.write(json.dumps({
                "format": FORMAT, "symbol": m.symbol, "address": m.meta["address"],
                "outcome_pct": round(m.outcome_pct, 4), "entry_time": m.entry_time.isoformat(),
                "exit_time": m.exit_time.isoformat(), "exit": m.meta.get("exit", ""),
                "origin": m.meta.get("origin") or alias, "signals": m.signals.to_dict(),
            }, ensure_ascii=False) + "\n")
            n += 1
    return n


def _known_addresses(store: SQLiteMemoryStore) -> set[str]:
    rows = store.conn.execute("SELECT json_extract(meta_json, '$.address') FROM memories").fetchall()
    known = {r[0] for r in rows if r[0]}
    try:
        known |= {r[0] for r in store.conn.execute("SELECT address FROM observations") if r[0]}
    except Exception:  # noqa: BLE001 (BD sin tabla de observaciones)
        pass
    return known


def _valid(r: dict) -> TradeMemory | None:
    try:
        if r.get("format") != FORMAT or not r.get("address") or not r.get("symbol"):
            return None
        out = float(r["outcome_pct"])
        t0, t1 = datetime.fromisoformat(r["entry_time"]), datetime.fromisoformat(r["exit_time"])
        if not math.isfinite(out) or not -100.0 <= out <= 100_000.0 or t1 <= t0:
            return None
        sig = Signals.from_dict(r.get("signals") or {})
        for v in sig.to_dict().values():
            if isinstance(v, float) and not math.isfinite(v):
                return None
        return TradeMemory(str(r["symbol"])[:32], sig, out, t0, t1, source="shared",
                           meta={"address": str(r["address"]), "exit": str(r.get("exit", ""))[:80],
                                 "origin": str(r.get("origin", ""))[:40]})
    except (KeyError, TypeError, ValueError):
        return None


def import_memories(store: SQLiteMemoryStore, path: str | Path) -> ImportReport:
    rep, known = ImportReport(), _known_addresses(store)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            rep.invalid += 1
            continue
        if isinstance(r, dict) and r.get("source") == "sample":
            rep.synthetic += 1
            continue
        m = _valid(r) if isinstance(r, dict) else None
        if m is None:
            rep.invalid += 1
        elif m.meta["address"] in known:
            rep.duplicates += 1
        else:
            store.add(m)
            known.add(m.meta["address"])
            rep.added += 1
    return rep


__all__ = ["export_memories", "import_memories", "ImportReport", "Journal"]
