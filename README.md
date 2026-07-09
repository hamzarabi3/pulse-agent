# pulse-agent

An agentic metric watcher. Tell it what to keep an eye on in plain English; it works out the formula, watches live public data, and sends you a **daily or weekly report that triages itself** — the one thing that moved gets a chart and an explanation, pinned essentials show as single numbers, and everything within normal range collapses to one line.

Dashboards show you everything and let you find what matters. Pulse decides what matters and shows you that.

## Demo

*(demo video)*

## How it works

**1. Configure metrics in natural language.** The agent reads a catalog of available data sources and turns your request into a concrete, inspectable metric definition — source, parameters, formula, and how prominently it should be reported:

```
$ python pulse.py add "keep an eye on how volatile bitcoin has been lately"

  proposed metric  Bitcoin 7-day Volatility  [btc_volatility_7d]
  source           coingecko  {"coin": "bitcoin", "vs": "usd"}
  formula          7-day rolling coefficient of variation of Bitcoin's daily closing price, in %.
  tier             watch
  why              volatility_7d directly measures "how volatile it has been lately"

add it? [y/n]
```

The proposal lands in `config.yaml`, which you can edit by hand — the agent proposes, you stay in control.

**2. Phrasing sets the reporting contract.** "Always show me…" → `pinned` (in every report, even when nothing changed — a single number is enough). "Keep an eye on…" → `watch` (reported when interesting). "Only bother me when…" → `quiet` (surfaces only on major shifts).

**3. Every run, the agent triages.** Deterministic code fetches the data, stores daily history in SQLite, and computes change signals (day/week deltas, z-scores vs a trailing window). The LLM sees every metric's full series and signals and decides the report layout: what needs attention (chart + what happened + what to check), what's a tile, what collapses into the "steady" line. Hard rules are enforced in code — pinned metrics can't be dropped, and "within normal range" can't be promoted to attention no matter how dramatic a day-over-day swing looks.

**4. Cadence is yours.** `cadence: daily` or `weekly` in the config changes both the comparison basis and the schedule; `python pulse.py schedule` prints the crontab line.

## Data sources (all public, no API keys)

| Source | What it provides |
|---|---|
| CoinGecko | daily crypto prices |
| Frankfurter (ECB) | daily foreign-exchange reference rates |
| Open-Meteo | daily weather for any coordinates |
| Wikipedia pageviews | daily article readership (public-interest proxy) |
| USGS | daily earthquake counts by magnitude |
| GitHub | repository stats (stars, issues, forks) |

Adding a source is one function in `sources.py` returning `(date, value)` pairs plus one line in the catalog the agent reads.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set GOOGLE_CLOUD_PROJECT

python pulse.py add "always show me the bitcoin price in dollars"
python pulse.py run --open
```

Requires a Google Cloud project with Vertex AI enabled and `gcloud auth application-default login` done (generation uses Gemini on Vertex AI; the data fetching itself needs no keys at all).

## Design notes

- **The model never does math.** Deltas, z-scores, and windows are computed in plain Python; the LLM interprets them and writes. A report can't contain a number that wasn't in the data.
- **The agent proposes, code disposes.** Both LLM roles (metric synthesis, report triage) return JSON that is validated against hard rules before it takes effect.
- **Reports are self-contained HTML** — inline SVG charts, no JavaScript, no CDN, dark-mode aware. They render in any browser and can be attached to an email as-is.
- **No frameworks** — plain Python + `google-genai` + `requests`, ~600 lines total. Read `pulse.py` top to bottom and you've read the app.
