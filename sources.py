"""Fetch daily series from public, keyless data APIs.

Every fetcher returns a list of (date_iso, value) sorted by date. Snapshot-only
sources (no history endpoint) return a single point for today; history builds
up run by run.
"""
from collections import Counter
from datetime import date, timedelta

import requests

UA = {"User-Agent": "pulse-agent/0.1 (metric watcher demo)"}

# What the LLM sees when proposing a metric from a natural-language request.
CATALOG = """
Available sources and their params:

- coingecko: daily crypto prices. params: {"coin": "<coingecko id, e.g. bitcoin, ethereum>", "vs": "usd"}
- frankfurter: daily ECB foreign-exchange reference rates. params: {"base": "EUR", "symbol": "USD"} (any ISO currency pair)
- open_meteo: daily weather for a place. params: {"lat": <float>, "lon": <float>, "field": "temperature_2m_max" | "precipitation_sum" | "wind_speed_10m_max"}
- wikipedia: daily pageviews of an article (proxy for public interest). params: {"article": "<Article_Title_With_Underscores>"}
- usgs_quakes: daily count of earthquakes worldwide at or above a magnitude. params: {"min_magnitude": <float>}
- github: repository stats, snapshot only (history accumulates run by run). params: {"repo": "<owner/name>", "field": "stargazers_count" | "open_issues_count" | "forks_count"}
"""


def fetch(source, params, days=30):
    return FETCHERS[source](params, days)


def _coingecko(p, days):
    r = requests.get(
        f"https://api.coingecko.com/api/v3/coins/{p['coin']}/market_chart",
        params={"vs_currency": p.get("vs", "usd"), "days": days, "interval": "daily"},
        headers=UA, timeout=30)
    r.raise_for_status()
    out = {}
    for ts, price in r.json()["prices"]:  # last point is the live partial day; dict keeps latest per date
        out[date.fromtimestamp(ts / 1000).isoformat()] = price
    return sorted(out.items())


def _frankfurter(p, days):
    start = (date.today() - timedelta(days=days)).isoformat()
    r = requests.get(
        f"https://api.frankfurter.dev/v1/{start}..",
        params={"base": p["base"], "symbols": p["symbol"]},
        headers=UA, timeout=30)
    r.raise_for_status()
    rates = r.json()["rates"]
    return sorted((d, v[p["symbol"]]) for d, v in rates.items())


def _open_meteo(p, days):
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={"latitude": p["lat"], "longitude": p["lon"], "daily": p["field"],
                "past_days": min(days, 92), "forecast_days": 1, "timezone": "UTC"},
        headers=UA, timeout=30)
    r.raise_for_status()
    d = r.json()["daily"]
    return [(t, v) for t, v in zip(d["time"], d[p["field"]]) if v is not None]


def _wikipedia(p, days):
    end = date.today() - timedelta(days=1)  # pageview stats lag ~a day
    start = end - timedelta(days=days)
    r = requests.get(
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        f"en.wikipedia/all-access/user/{p['article']}/daily/"
        f"{start.strftime('%Y%m%d')}00/{end.strftime('%Y%m%d')}00",
        headers=UA, timeout=30)
    r.raise_for_status()
    return [(i["timestamp"][:4] + "-" + i["timestamp"][4:6] + "-" + i["timestamp"][6:8], i["views"])
            for i in r.json()["items"]]


def _usgs_quakes(p, days):
    start = (date.today() - timedelta(days=days)).isoformat()
    r = requests.get(
        "https://earthquake.usgs.gov/fdsnws/event/1/query",
        params={"format": "geojson", "starttime": start,
                "minmagnitude": p["min_magnitude"], "limit": 20000},
        headers=UA, timeout=60)
    r.raise_for_status()
    counts = Counter(date.fromtimestamp(f["properties"]["time"] / 1000).isoformat()
                     for f in r.json()["features"])
    # a day with no quakes is a real zero, not a gap — but exclude today:
    # a partial day would read as a phantom drop in the count
    all_days = [(date.today() - timedelta(days=i)).isoformat() for i in range(days, 0, -1)]
    return [(d, float(counts.get(d, 0))) for d in all_days]


def _github(p, days):
    r = requests.get(f"https://api.github.com/repos/{p['repo']}", headers=UA, timeout=30)
    r.raise_for_status()
    return [(date.today().isoformat(), float(r.json()[p["field"]]))]


FETCHERS = {
    "coingecko": _coingecko,
    "frankfurter": _frankfurter,
    "open_meteo": _open_meteo,
    "wikipedia": _wikipedia,
    "usgs_quakes": _usgs_quakes,
    "github": _github,
}
