import json
from datetime import datetime, timedelta

from helpers import ai_signals, store
from memtrader.journal import Journal
from memtrader.models import TradeMemory
from memtrader.sharing import export_memories, import_memories

T = datetime(2026, 3, 1)


def real(sym, addr, out=50.0, src="observed"):
    return TradeMemory(sym, ai_signals(), out, T, T + timedelta(hours=24), source=src, meta={"address": addr})


def test_roundtrip_dedupe_and_no_synthetic(tmp_path):
    a = store()
    a.add(real("A", "ADDR_A"))
    a.add(real("S", "ADDR_S", src="sample"))     # sintético: no se exporta
    a.add(real("N", ""))                          # sin dirección: no se exporta
    f = tmp_path / "a.jsonl"
    assert export_memories(a, f, alias="amigo1") == 1
    line = json.loads(f.read_text().splitlines()[0])
    assert line["origin"] == "amigo1" and "wallet" not in line

    b = store()
    Journal(b.conn)
    b.add(real("B", "ADDR_B"))
    rep = import_memories(b, f)
    assert rep.added == 1
    assert import_memories(b, f).duplicates == 1   # importar dos veces no duplica
    m = [x for x in b.all() if x.source == "shared"][0]
    assert m.meta["origin"] == "amigo1" and m.exit_time == T + timedelta(hours=24)


def test_invalid_lines_are_skipped(tmp_path):
    f = tmp_path / "bad.jsonl"
    good = {"format": "oveja-negra/memories/v1", "symbol": "G", "address": "G1", "outcome_pct": 10,
            "entry_time": T.isoformat(), "exit_time": (T + timedelta(hours=1)).isoformat(), "signals": {}}
    bad_time = dict(good, address="X1", exit_time=T.isoformat())
    bad_out = dict(good, address="X2", outcome_pct=-500)
    f.write_text("\n".join([json.dumps(good), "{no json", json.dumps(bad_time), json.dumps(bad_out),
                            json.dumps(dict(good, address="X3", source="sample"))]))
    rep = import_memories(store(), f)
    assert (rep.added, rep.invalid, rep.synthetic) == (1, 3, 1)


def test_imported_memories_respect_lookahead(tmp_path):
    a = store()
    a.add(real("A", "ADDR_A"))
    f = tmp_path / "a.jsonl"
    export_memories(a, f)
    b = store()
    import_memories(b, f)
    assert b.search(ai_signals(), 5, 0.5, before=T + timedelta(hours=1)) == []   # aún no cerrada
    assert len(b.search(ai_signals(), 5, 0.5, before=T + timedelta(days=2))) == 1


def test_panel_builds_from_db(tmp_path):
    from memtrader.cli import main
    import json as _json
    db, out = str(tmp_path / "p.db"), tmp_path / "panel.json"
    assert main(["--db", db, "panel", "--out", str(out)]) == 0
    d = _json.loads(out.read_text())
    assert set(d) == {"resumen", "decisiones", "abiertas", "cerradas", "serie", "filtros", "comparacion", "sombra"}
    assert d["resumen"][0]["recuerdos_reales"] == 0


def test_votes_import_and_p3(tmp_path):
    import json as _json
    from memtrader.cli import main
    db, out = str(tmp_path / "v.db"), tmp_path / "panel.json"
    d = tmp_path / "votos" / "data"
    d.mkdir(parents=True)
    (d / "A1.json").write_text(_json.dumps({"id": "A1", "data": {"address": "A1", "token": "AAA", "voto": "compra",
                                            "decidido": "2026-12-16T12:00:00", "t": "2026-12-16T12:30:00Z"}}))
    (d / "B2.json").write_text(_json.dumps({"address": "B2", "voto": "pasa", "decidido": "2026-12-16T12:00:00",
                                            "t": "2026-12-16T18:00:00Z"}))  # tarde: no cuenta en P3
    (d / "bad.json").write_text("{}")
    assert main(["--db", db, "import-votes", str(tmp_path / "votos")]) == 0
    assert main(["--db", db, "panel", "--out", str(out)]) == 0
    p3 = [r for r in _json.loads(out.read_text())["comparacion"] if r["agente"] == "Tú"][0]
    assert p3["compras"] == 1 and p3["descartes"] == 0
