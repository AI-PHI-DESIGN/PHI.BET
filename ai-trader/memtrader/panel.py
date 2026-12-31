"""Datos para el panel en vivo (artifact «Oveja Negra en vivo»).

`build_panel(conn, bankroll)` devuelve un dict JSON con lo que muestra el panel. Solo lee la BD:
no llama a ninguna API ni cambia nada. Lo genera `ciclo.sh` en cada ciclo (`memtrader panel`).
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone

REAL = ("observed", "paper", "shared")


def _flag_kind(flag: str) -> str:
    f = flag.lower()
    for key, name in (("bloqueada", "LP sin bloquear"), ("top10", "Concentración top10"),
                      ("liquidez", "Liquidez baja"), ("red(es)", "Redes de insiders"),
                      ("insiders", "Redes de insiders"), ("holders", "Pocos holders"),
                      ("cuchillo", "Caída fuerte 1 h"), ("vendedora", "Presión vendedora"),
                      ("mint", "Mint/freeze activo"),
                      ("freeze", "Mint/freeze activo"), ("mcap", "Mcap/liquidez alto"),
                      ("dev", "Ventas del dev"), ("rug", "Rug")):
        if key in f:
            return name
    return "Otros"


def _exit_kind(text: str) -> str:
    t = (text or "").lower()
    for key, name in (("stop", "Stop-loss"), ("take", "Take-profit"), ("tiempo", "Tiempo máximo"),
                      ("sin precio", "Desaparecido")):
        if key in t:
            return name
    return "Otro"


def build_panel(conn: sqlite3.Connection, bankroll: float) -> dict:
    conn.row_factory = sqlite3.Row
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    q = lambda sql, *a: conn.execute(sql, a).fetchall()  # noqa: E731

    mems = q(f"SELECT symbol, outcome_pct, exit_time, source, meta_json FROM memories "
             f"WHERE source IN {REAL} ORDER BY exit_time")
    cerradas = []
    for m in mems[-150:][::-1]:
        meta = json.loads(m["meta_json"] or "{}")
        cerradas.append({"token": m["symbol"], "salida": m["exit_time"][:16],
                         "resultado_pct": round(m["outcome_pct"], 1),
                         "motivo": _exit_kind(meta.get("exit", "")),
                         "origen": {"observed": "Observado", "paper": "Papel",
                                    "shared": "Amigos"}[m["source"]]})

    # Evolución de la memoria por hora
    serie, acc, wins = [], 0, 0
    by_hour: dict[str, list[float]] = {}
    for m in mems:
        by_hour.setdefault(m["exit_time"][:13] + ":00", []).append(m["outcome_pct"])
    for h in sorted(by_hour):
        acc += len(by_hour[h])
        wins += sum(1 for x in by_hour[h] if x > 0)
        serie.append({"hora": h, "recuerdos": acc, "ganadores": wins, "perdedores": acc - wins})

    # Abiertas: observaciones pendientes y posiciones en papel, con su última marca de precio
    last = {(r["kind"], r["ref_id"]): r["price"] for r in
            q("SELECT pm.kind, pm.ref_id, pm.price FROM price_marks pm JOIN "
              "(SELECT kind, ref_id, MAX(t) AS mt FROM price_marks GROUP BY kind, ref_id) u "
              "ON pm.kind = u.kind AND pm.ref_id = u.ref_id AND pm.t = u.mt")}
    abiertas = []
    for kind, tipo, sql in (
            ("pos", "Papel", "SELECT id, symbol, entry_time AS t, entry_price AS p, run_id FROM positions "
                             "WHERE status='open'"),
            ("obs", "Observación", "SELECT id, symbol, observed_at AS t, price AS p FROM observations "
                                   "WHERE status='pending'")):
        for r in q(sql):
            px = last.get((kind, r["id"]))
            ret = round(100 * (px / r["p"] - 1), 1) if px and r["p"] else None
            t = tipo if kind == "obs" else ("Papel · sombra v2" if r["run_id"] == "sombra" else "Papel · actual")
            abiertas.append({"tipo": t, "token": r["symbol"], "entrada": r["t"][:16],
                             "horas": round((now - datetime.fromisoformat(r["t"])).total_seconds() / 3600, 1),
                             "precio_entrada": r["p"], "precio_ultimo": px, "variacion_pct": ret})
    abiertas.sort(key=lambda r: (not r["tipo"].startswith("Papel"), r["variacion_pct"] is None, -(r["variacion_pct"] or 0)))

    # Decisiones recientes
    dec = q("SELECT symbol, observed_at, score, action, risk_flags, reasons, candidate_json FROM decisions "
            "WHERE run_id='live' ORDER BY id DESC LIMIT 400")
    sombra_dec = {(r["symbol"], r["observed_at"]): (r["action"], (json.loads(r["reasons"] or "[]") or [""])[-1])
                  for r in q("SELECT symbol, observed_at, action, reasons FROM decisions "
                             "WHERE run_id='sombra' ORDER BY id DESC LIMIT 400")}
    decisiones = []
    obs_addr = {(r["symbol"], r["observed_at"]): r["address"] for r in
                q("SELECT symbol, observed_at, address FROM observations ORDER BY id DESC LIMIT 2000")}
    for d in dec[:80]:
        flags = json.loads(d["risk_flags"] or "[]")
        cj = json.loads(d["candidate_json"] or "{}")
        sig = cj.get("signals", {})
        decisiones.append({"hora": d["observed_at"][:16], "token": d["symbol"], "accion": d["action"],
                           "address": cj.get("address") or obs_addr.get((d["symbol"], d["observed_at"]), ""),
                           "decidido": d["observed_at"],
                           "sombra": sombra_dec.get((d["symbol"], d["observed_at"]), ("", ""))[0],
                           "motivo_sombra": sombra_dec.get((d["symbol"], d["observed_at"]), ("", ""))[1]
                               .replace("v2: ", "")[:110],
                           "score_pct": round(d["score"], 1),
                           "liquidez_usd": round(sig.get("liquidity_usd") or 0),
                           "motivo": re.sub(r"\s+", " ", (flags or json.loads(d["reasons"] or "[]")
                                                           or ["Sin motivo registrado"])[0])[:90]})
    day_ago = (now - timedelta(hours=24)).isoformat()
    flags24 = Counter(_flag_kind(f) for d in dec if d["observed_at"] >= day_ago
                      for f in json.loads(d["risk_flags"] or "[]"))
    filtros = [{"filtro": k, "veces": v} for k, v in flags24.most_common(8)]

    last_run = dec[0]["observed_at"][:16] if dec else ""
    t_last = datetime.fromisoformat(dec[0]["observed_at"]) if dec else now
    ultimo = Counter(d["action"] for d in dec  # mismo escaneo: hasta 1 min antes del último
                     if datetime.fromisoformat(d["observed_at"]) >= t_last - timedelta(minutes=1))
    totals = dict(q("SELECT action, COUNT(*) FROM decisions WHERE run_id='live' GROUP BY action"))
    closed = q("SELECT pnl_eur FROM positions WHERE status='closed' AND run_id='live'")
    pnl = sum(r["pnl_eur"] or 0 for r in closed)
    salidas = Counter(_exit_kind(json.loads(m["meta_json"] or "{}").get("exit", "")) for m in mems)
    resumen = {
        "actualizado": now.isoformat(timespec="minutes") + "Z",
        "recuerdos_reales": len(mems),
        "ganadores_pct": round(100 * sum(1 for m in mems if m["outcome_pct"] > 0) / len(mems), 1) if mems else 0,
        "observaciones_abiertas": sum(1 for a in abiertas if a["tipo"] == "Observación"),
        "posiciones_abiertas": sum(1 for a in abiertas if a["tipo"] == "Papel · actual"),
        "posiciones_cerradas": len(closed),
        "pnl_eur": round(pnl, 2), "bankroll_eur": round(bankroll + pnl, 2),
        "ultimo_escaneo": last_run, "ultimo_candidatos": sum(ultimo.values()),
        "ultimo_paper_buy": ultimo.get("PAPER_BUY", 0), "ultimo_watch": ultimo.get("WATCH", 0),
        "total_paper_buy": totals.get("PAPER_BUY", 0), "total_watch": totals.get("WATCH", 0),
        "total_skip": totals.get("SKIP", 0),
        "salidas_stop": salidas.get("Stop-loss", 0), "salidas_take": salidas.get("Take-profit", 0),
    }
    comparacion = []
    for run, name in (("live", "Actual"), ("sombra", "Sombra v2")):
        acts = dict(q("SELECT action, COUNT(*) FROM decisions WHERE run_id=? GROUP BY action", run))
        pos = q("SELECT status, pnl_eur FROM positions WHERE run_id=?", run)
        cl = [p["pnl_eur"] or 0 for p in pos if p["status"] == "closed"]
        comparacion.append({"agente": name, "compras": acts.get("PAPER_BUY", 0), "vigilados": acts.get("WATCH", 0),
                            "descartes": acts.get("SKIP", 0), "abiertas": sum(1 for p in pos if p["status"] == "open"),
                            "cerradas": len(cl), "ganadas": sum(1 for x in cl if x > 0), "pnl_eur": round(sum(cl), 2)})
    # P3: los votos del usuario. Solo cuentan los emitidos hasta 2 h después de la decisión (sin mirar el futuro).
    votos = q("SELECT v.vote, o.status, o.outcome_pct FROM votes v LEFT JOIN observations o ON o.address = v.address "
              "WHERE julianday(v.vote_time) - julianday(v.decision_time) <= 2.0/24")
    pos_eur = round(bankroll * 0.02, 2)
    compra = [v for v in votos if v["vote"] == "compra"]
    cerr = [v["outcome_pct"] for v in compra if v["status"] == "done" and v["outcome_pct"] is not None]
    comparacion.append({"agente": "Tú", "compras": len(compra), "vigilados": 0,
                        "descartes": sum(1 for v in votos if v["vote"] == "pasa"),
                        "abiertas": sum(1 for v in compra if v["status"] == "pending"), "cerradas": len(cerr),
                        "ganadas": sum(1 for x in cerr if x > 0), "pnl_eur": round(sum(pos_eur * x / 100 for x in cerr), 2)})
    sombra = [{"token": r["symbol"], "entrada": r["entry_time"][:16], "estado": {"open": "Abierta", "anulada": "Anulada (precio imposible)"}.get(r["status"], "Cerrada"),
               "salida": (r["exit_time"] or "")[:16], "pnl_eur": round(r["pnl_eur"], 2) if r["pnl_eur"] is not None else None,
               "pnl_pct": round(r["pnl_pct"], 1) if r["pnl_pct"] is not None else None}
              for r in q("SELECT * FROM positions WHERE run_id='sombra' ORDER BY entry_time DESC LIMIT 100")]
    return {"comparacion": comparacion, "sombra": sombra, "resumen": [resumen], "decisiones": decisiones, "abiertas": abiertas,
            "cerradas": cerradas, "serie": serie, "filtros": filtros}
