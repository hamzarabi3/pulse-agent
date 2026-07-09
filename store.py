"""Persist daily observations per metric in SQLite, one row per metric-day."""
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, path="pulse.db"):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS obs (metric_id TEXT, d TEXT, value REAL, "
            "PRIMARY KEY (metric_id, d))")

    def upsert(self, metric_id, series):
        self.db.executemany(
            "INSERT INTO obs (metric_id, d, value) VALUES (?, ?, ?) "
            "ON CONFLICT (metric_id, d) DO UPDATE SET value = excluded.value",
            [(metric_id, d, v) for d, v in series])
        self.db.commit()

    def series(self, metric_id, limit=60):
        rows = self.db.execute(
            "SELECT d, value FROM obs WHERE metric_id = ? ORDER BY d DESC LIMIT ?",
            (metric_id, limit)).fetchall()
        return sorted(rows)


def derive(series, kind):
    """Turn a raw daily series into the metric's series (the 'formula')."""
    if not kind or kind == "value":
        return series
    out = []
    for i in range(len(series)):
        window = [v for _, v in series[max(0, i - 6):i + 1]]
        d = series[i][0]
        if kind == "sum_7d":
            out.append((d, sum(window)))
        elif kind == "mean_7d":
            out.append((d, sum(window) / len(window)))
        elif kind == "volatility_7d":  # coefficient of variation, in percent
            m = sum(window) / len(window)
            sd = (sum((v - m) ** 2 for v in window) / len(window)) ** 0.5
            out.append((d, 100 * sd / m if m else 0.0))
        else:
            raise ValueError(f"unknown derive: {kind}")
    return out


def signals(series, cadence="daily"):
    """Deterministic change stats for one metric; the agent decides what they mean."""
    if not series:
        return None
    values = [v for _, v in series]
    latest_date, latest = series[-1]
    lag = 7 if cadence == "weekly" else 1
    prev = values[-1 - lag] if len(values) > lag else None
    window = values[:-1][-30:]
    mean = sum(window) / len(window) if window else None
    std = (sum((v - mean) ** 2 for v in window) / len(window)) ** 0.5 if window else None
    return {
        "latest_date": latest_date,
        "latest": latest,
        "previous": prev,
        "change_pct": 100 * (latest - prev) / abs(prev) if prev not in (None, 0) else None,
        "window_mean": mean,
        "window_std": std,
        "z_score": (latest - mean) / std if std else None,
        "window_min": min(window) if window else None,
        "window_max": max(window) if window else None,
        "points": len(values),
    }
