"""Registro de decisiones y posiciones en papel. Las cerradas alimentan la memoria."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from .memory import MemoryStore
from .models import Decision, Signals, TradeMemory


class Journal:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT, symbol TEXT, observed_at TEXT, candidate_json TEXT,
                memory_ids TEXT, similarities TEXT, score REAL, action TEXT,
                risk_flags TEXT, reasons TEXT, position_eur REAL, narrative TEXT);
            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT, address TEXT, observed_at TEXT, price REAL, signals_json TEXT,
                status TEXT DEFAULT 'pending', outcome_pct REAL);
            CREATE TABLE IF NOT EXISTS votes (
                address TEXT PRIMARY KEY, symbol TEXT, vote TEXT, decision_time TEXT, vote_time TEXT);
            CREATE TABLE IF NOT EXISTS price_marks (
                kind TEXT, ref_id INTEGER, t TEXT, price REAL);
            CREATE INDEX IF NOT EXISTS idx_price_marks ON price_marks(kind, ref_id, t);
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT, decision_id INTEGER, symbol TEXT, size_eur REAL,
                entry_time TEXT, entry_price REAL, exit_time TEXT, exit_price REAL,
                pnl_eur REAL, pnl_pct REAL, signals_json TEXT, status TEXT, address TEXT);
        """)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(positions)")}
        if "address" not in cols:  # migración de BD antiguas
            conn.execute("ALTER TABLE positions ADD COLUMN address TEXT")
        conn.commit()

    def log_decision(self, d: Decision, run_id: str = "live") -> int:
        c = d.candidate
        cur = self.conn.execute(
            "INSERT INTO decisions(run_id,symbol,observed_at,candidate_json,memory_ids,similarities,"
            "score,action,risk_flags,reasons,position_eur,narrative) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, c.symbol, c.observed_at.isoformat(),
             json.dumps({"price_usd": c.price_usd, "source": c.source, "address": c.address,
                         "signals": c.signals.to_dict()}),
             json.dumps([n.memory.id for n in d.neighbors]),
             json.dumps([round(n.similarity, 4) for n in d.neighbors]),
             d.score, d.action.value, json.dumps(d.risk_flags, ensure_ascii=False),
             json.dumps(d.reasons, ensure_ascii=False), d.position_eur, d.narrative_text))
        self.conn.commit()
        return int(cur.lastrowid)

    def open_position(self, decision_id: int, d: Decision, size: float, price: float,
                      run_id: str = "live") -> int:
        c = d.candidate
        cur = self.conn.execute(
            "INSERT INTO positions(run_id,decision_id,symbol,size_eur,entry_time,entry_price,"
            "signals_json,status,address) VALUES (?,?,?,?,?,?,?, 'open', ?)",
            (run_id, decision_id, c.symbol, size, c.observed_at.isoformat(), price,
             json.dumps(c.signals.to_dict()), c.address))
        self.conn.commit()
        return int(cur.lastrowid)

    def close_position(self, pos_id: int, exit_time: datetime, exit_price: float, pnl_eur: float,
                       pnl_pct: float, memory: MemoryStore | None = None) -> None:
        """Cierra y, si se pasa `memory`, convierte la operación en un nuevo recuerdo."""
        self.conn.execute(
            "UPDATE positions SET exit_time=?, exit_price=?, pnl_eur=?, pnl_pct=?, status='closed' WHERE id=?",
            (exit_time.isoformat(), exit_price, pnl_eur, pnl_pct, pos_id))
        self.conn.commit()
        if memory is not None:
            r = self.conn.execute("SELECT * FROM positions WHERE id=?", (pos_id,)).fetchone()
            memory.add(TradeMemory(
                symbol=r["symbol"], signals=Signals.from_dict(json.loads(r["signals_json"])),
                outcome_pct=pnl_pct, entry_time=datetime.fromisoformat(r["entry_time"]),
                exit_time=exit_time, source="paper", meta={"position_id": pos_id, "address": r["address"] or ""}))

    def observe(self, c) -> None:
        """Anota un candidato real (sin operar) para medir después su resultado y aprender."""
        if not c.address or c.price_usd <= 0:
            return
        if self.conn.execute("SELECT 1 FROM observations WHERE address=?", (c.address,)).fetchone():
            return  # ya anotado: un token = una observación (evita duplicar recuerdos)
        self.conn.execute(
            "INSERT INTO observations(symbol,address,observed_at,price,signals_json) VALUES (?,?,?,?,?)",
            (c.symbol, c.address, c.observed_at.isoformat(), c.price_usd, json.dumps(c.signals.to_dict())))
        self.conn.commit()

    def pending_observations(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM observations WHERE status='pending'").fetchall()

    def resolve_observation(self, obs_id: int, outcome_pct: float) -> None:
        self.conn.execute("UPDATE observations SET status='done', outcome_pct=? WHERE id=?", (outcome_pct, obs_id))
        self.conn.commit()

    def discard_observation(self, obs_id: int) -> None:
        """Observación sin precio fiable demasiado tiempo: se descarta sin crear recuerdo."""
        self.conn.execute("UPDATE observations SET status='discarded' WHERE id=?", (obs_id,))
        self.conn.commit()

    def mark(self, kind: str, ref_id: int, t: datetime, price: float) -> None:
        self.conn.execute("INSERT INTO price_marks VALUES (?,?,?,?)", (kind, ref_id, t.isoformat(), price))
        self.conn.commit()

    def peak_price(self, kind: str, ref_id: int) -> float | None:
        r = self.conn.execute("SELECT MAX(price) FROM price_marks WHERE kind=? AND ref_id=?", (kind, ref_id)).fetchone()
        return r[0] if r else None

    def open_positions(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM positions WHERE status='open' ORDER BY entry_time").fetchall()

    def closed_positions(self, run_id: str | None = None) -> list[sqlite3.Row]:
        sql, args = "SELECT * FROM positions WHERE status='closed'", []
        if run_id:
            sql += " AND run_id=?"
            args.append(run_id)
        return self.conn.execute(sql + " ORDER BY exit_time", args).fetchall()
