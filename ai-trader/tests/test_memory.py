from datetime import timedelta

from helpers import T0, ai_signals, mem, rug_signals, store


def test_similar_memory_ranks_first():
    s = store()
    s.add(mem(rug_signals(), -90, sym="RUG"))
    s.add(mem(ai_signals(), 80, sym="AI1"))
    res = s.search(ai_signals(liquidity_usd=140_000), k=2, min_similarity=-1)
    assert res[0].memory.symbol == "AI1"
    assert res[0].similarity > res[1].similarity
    assert res[0].similarity > 0.9


def test_threshold_filters_dissimilar():
    s = store()
    s.add(mem(rug_signals(), -90))
    assert s.search(ai_signals(), k=5, min_similarity=0.8) == []


def test_k_limit_and_roundtrip():
    s = store()
    for i in range(5):
        s.add(mem(ai_signals(holders=1500 + i * 10), 10 * i, days=i))
    res = s.search(ai_signals(), k=3, min_similarity=0.5)
    assert len(res) == 3
    assert res[0].memory.signals.narrative == "ai agents"


def test_no_lookahead_before_filter():
    s = store()
    s.add(mem(ai_signals(), 50, days=0))   # cierra T0+12h
    s.add(mem(ai_signals(), 50, days=10))  # cierra en el futuro
    res = s.search(ai_signals(), k=10, min_similarity=0.0, before=T0 + timedelta(days=1))
    assert len(res) == 1
    assert all(n.memory.exit_time < T0 + timedelta(days=1) for n in res)
