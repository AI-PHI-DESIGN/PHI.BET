"""Memoria vectorial. Interfaz `MemoryStore` + implementación SQLite (búsqueda bruta por coseno).

Para escalar: implementar `MemoryStore` sobre pgvector/Qdrant respetando el filtro `before`
(anti-lookahead) en la consulta.
"""
from __future__ import annotations

import json
import sqlite3
from array import array
from datetime import datetime
from typing import Protocol

from .embedding import Embedder, cosine
from .models import Neighbor, Signals, TradeMemory


class MemoryStore(Protocol):
    def add(self, memory: TradeMemory) -> int: ...
    def search(self, signals: Signals, k: int, min_similarity: float,
               before: datetime | None = None) -> list[Neighbor]: ...
    def count(self) -> int: ...


class SQLiteMemoryStore:
    def __init__(self, conn: sqlite3.Connection, embedder: Embedder):
        self.conn = conn
        self.embedder = embedder
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                narrative TEXT,
                signals_json TEXT NOT NULL,
                outcome_pct REAL NOT NULL,
                entry_time TEXT NOT NULL,
                exit_time TEXT NOT NULL,
                source TEXT,
                meta_json TEXT,
                embedding BLOB NOT NULL,
                embedder_dim INTEGER NOT NULL
            )""")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_mem_exit ON memories(exit_time)")
        conn.commit()

    def add(self, m: TradeMemory) -> int:
        if m.exit_time < m.entry_time:
            raise ValueError("exit_time anterior a entry_time")
        vec = array("f", self.embedder.embed(m.signals)).tobytes()
        cur = self.conn.execute(
            "INSERT INTO memories(symbol,narrative,signals_json,outcome_pct,entry_time,exit_time,"
            "source,meta_json,embedding,embedder_dim) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (m.symbol, m.signals.narrative, json.dumps(m.signals.to_dict()), m.outcome_pct,
             m.entry_time.isoformat(), m.exit_time.isoformat(), m.source,
             json.dumps(m.meta), vec, self.embedder.dim))
        self.conn.commit()
        m.id = cur.lastrowid
        return int(cur.lastrowid)

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])

    def all(self) -> list[TradeMemory]:
        rows = self.conn.execute("SELECT * FROM memories ORDER BY exit_time").fetchall()
        return [self._row(r) for r in rows]

    def search(self, signals: Signals, k: int, min_similarity: float,
               before: datetime | None = None) -> list[Neighbor]:
        """Top-k por coseno con umbral. `before`: solo recuerdos CERRADOS antes de esa fecha."""
        q = self.embedder.embed(signals)
        sql, args = "SELECT * FROM memories WHERE embedder_dim = ?", [self.embedder.dim]
        if before is not None:
            sql += " AND exit_time < ?"
            args.append(before.isoformat())
        out: list[Neighbor] = []
        for r in self.conn.execute(sql, args):
            vec = array("f")
            vec.frombytes(r["embedding"])
            sim = cosine(q, list(vec))
            if sim >= min_similarity:
                out.append(Neighbor(self._row(r), sim))
        out.sort(key=lambda n: n.similarity, reverse=True)
        return out[:k]

    @staticmethod
    def _row(r: sqlite3.Row) -> TradeMemory:
        return TradeMemory(
            id=r["id"], symbol=r["symbol"], signals=Signals.from_dict(json.loads(r["signals_json"])),
            outcome_pct=r["outcome_pct"], entry_time=datetime.fromisoformat(r["entry_time"]),
            exit_time=datetime.fromisoformat(r["exit_time"]), source=r["source"],
            meta=json.loads(r["meta_json"] or "{}"))


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn
