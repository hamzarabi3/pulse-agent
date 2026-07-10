# pulse-agent

An agentic metric watcher. Tell it what to keep an eye on in plain English; it works out the formula, watches live public data, and sends you a **daily or weekly report that triages itself** — the one thing that moved gets a chart and an explanation, pinned essentials show as single numbers, and everything within normal range collapses to one line.

Dashboards show you everything and let you find what matters. Pulse decides what matters and shows you that.

## Demo

<!-- DEMO-VIDEO-PLACEHOLDER: replace this whole comment with the github user-attachments URL of meta/pulse-web-demo.mp4 on its own line (see meta/TODO.md) -->
*Demo video coming shortly.*

The demo: four market metrics configured in plain English (Bitcoin & Ethereum prices pinned, BTC volatility on watch, EUR/USD on quiet), a fifth — *"watch the dollar against the japanese yen"* — added live from the sidebar, then **Run report now**: the LangGraph pipeline streams its progress node by node, and the first report appears with pinned tiles, a volatility sparkline, and the quiet metric correctly collapsed into one "steady" line.

## How it works

**1. Configure metrics in natural language.** Type what you want to watch into the web app — *"keep an eye on how volatile bitcoin has been lately"* — and the agent reads a catalog of available data sources and answers with a concrete, inspectable proposal: the source, the parameters, the formula in plain English, and how prominently it should be reported. One click adds it. Every proposal lands in `config.yaml`, which you can still edit by hand — the agent proposes, you stay in control. (A CLI with the same flow exists: `python pulse.py add "..."`.)

**2. Phrasing sets the reporting contract.** "Always show me…" → `pinned` (in every report, even when nothing changed — a single number is enough). "Keep an eye on…" → `watch` (reported when interesting). "Only bother me when…" → `quiet` (surfaces only on major shifts).

**3. Every run, a LangGraph pipeline builds the report.** The run is a state machine: a fan-out fetch (one branch per metric via LangGraph's `Send`), deterministic signal math (day/week deltas, z-scores vs a trailing window, stored in SQLite), a single LLM triage node, a rule checker, and a renderer:

```
fetch (one branch per metric)
  └─> triage (LLM) ──> check ──┬─> render
          ^                    │
          └──── feedback ──────┘   one self-correction retry if rules were broken
```

The LLM sees every metric's full series and signals and decides the report layout: what needs attention (chart + what happened + what to check), what's a tile, what collapses into the "steady" line. The check node validates the plan against hard rules — pinned metrics can't be dropped, "within normal range" can't be promoted to attention — and violations are fed back to the triage node for one retry before code repairs the rest mechanically.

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

uvicorn server:app --port 8600   # web app on http://localhost:8600
```

Add metrics in the sidebar, hit **Run report now**, and watch the pipeline stream its progress (each LangGraph node reports as it completes) before the report appears. Prefer the terminal? `python pulse.py add "..."` and `python pulse.py run --open` do the same thing.

Requires a Google Cloud project with Vertex AI enabled and `gcloud auth application-default login` done (generation uses Gemini on Vertex AI; the data fetching itself needs no keys at all).

## Design notes

- **Built on LangChain + LangGraph.** Both LLM roles return typed Pydantic models via LangChain structured output (`with_structured_output`); the run pipeline is a LangGraph `StateGraph` with fan-out fetching and a validation/retry loop. Generation is Gemini on Vertex AI through `langchain-google-genai`.
- **The model never does math.** Deltas, z-scores, and windows are computed in plain Python; the LLM interprets them and writes. A report can't contain a number that wasn't in the data.
- **The agent proposes, code disposes.** LLM output is validated against hard rules (in the graph's check node) before it can shape the report — and the agent gets one chance to fix its own rule violations before code repairs them mechanically.
- **Reports are self-contained HTML** — inline SVG charts, no JavaScript, no CDN, dark-mode aware. They render in any browser and can be attached to an email as-is.
