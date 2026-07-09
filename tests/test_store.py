from store import derive, signals


def series(values):
    return [(f"2026-01-{i+1:02d}", v) for i, v in enumerate(values)]


def test_derive_sum_7d_uses_trailing_window():
    out = derive(series([1.0] * 10), "sum_7d")
    assert out[0][1] == 1.0    # first day: window of one
    assert out[6][1] == 7.0    # full window from day 7
    assert out[9][1] == 7.0


def test_derive_value_passthrough():
    s = series([1.0, 2.0])
    assert derive(s, "value") == s


def test_signals_change_and_z():
    s = series([10.0] * 29 + [20.0])
    sig = signals(s, "daily")
    assert sig["previous"] == 10.0
    assert sig["change_pct"] == 100.0
    assert sig["z_score"] is None  # flat window has zero std
    assert sig["window_mean"] == 10.0


def test_signals_weekly_lag():
    s = series([float(i) for i in range(10)])
    sig = signals(s, "weekly")
    assert sig["previous"] == 2.0  # 7 days before the latest


def test_signals_empty():
    assert signals([]) is None
