"""The report pipeline as a LangGraph state machine.

    fetch (fan-out, one branch per metric via Send)
      └─> gather ──> triage (LLM) ──> check ──┬─> render
                        ^                     │
                        └── feedback ─────────┘  (one retry if rules were violated)

Deterministic work (fetching, signal math, rendering) lives in nodes as plain
code; the LLM appears in exactly one node and its output is checked before it
can shape the report.
"""
import json
import operator
from datetime import date
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agent import TRIAGE_PROMPT, TriageResult, build_llm
from render import render
from sources import fetch
from store import Store, derive, signals


class State(TypedDict, total=False):
    cadence: str
    metrics: list            # metric configs from config.yaml
    entries: Annotated[list, operator.add]   # fan-in: one entry per fetched metric
    triage: dict
    feedback: str            # rule violations fed back to the triage node
    retries: int
    report_path: str


def fan_out(state):
    return [Send("fetch_metric", {"metric": m, "cadence": state["cadence"]})
            for m in state["metrics"]]


def fetch_metric(state):
    m, cadence = state["metric"], state["cadence"]
    store = Store()
    try:
        store.upsert(m["id"], fetch(m["source"], m["params"]))
    except Exception as e:  # a dead source shouldn't kill the report
        print(f'    warning: fetch failed for {m["id"]} ({e}); using stored history')
    series = derive(store.series(m["id"]), m.get("derive", "value"))
    if not series:
        print(f'    warning: no data at all for {m["id"]}, skipping')
        return {"entries": []}
    return {"entries": [{"metric": m, "series": series,
                         "signals": signals(series, cadence)}]}


def triage_node(state):
    llm = build_llm().with_structured_output(TriageResult)
    payload = [
        {"id": e["metric"]["id"], "name": e["metric"]["name"],
         "unit": e["metric"].get("unit", ""), "tier": e["metric"]["tier"],
         "formula": e["metric"]["formula"], "signals": e["signals"],
         "series": [[d, round(v, 4)] for d, v in e["series"][-30:]]}
        for e in state["entries"]]
    feedback = ""
    if state.get("feedback"):
        feedback = f"\nYour previous answer broke these rules — fix them:\n{state['feedback']}\n"
    result = llm.invoke(TRIAGE_PROMPT.format(
        cadence=state["cadence"],
        basis="week" if state["cadence"] == "weekly" else "day",
        feedback=feedback,
        metrics=json.dumps(payload, indent=1)))
    return {"triage": result.model_dump(), "retries": state.get("retries", 0) + 1}


def check_node(state):
    """Validate the LLM's plan against the hard rules; report violations."""
    by_id = {e["metric"]["id"]: e for e in state["entries"]}
    items = state["triage"]["items"]
    problems = []
    seen = [i["id"] for i in items]
    for mid in by_id:
        if mid not in seen:
            problems.append(f'metric "{mid}" is missing from items')
    for i in items:
        m = by_id.get(i["id"])
        if not m:
            problems.append(f'item "{i["id"]}" is not a configured metric')
        elif m["metric"]["tier"] == "pinned" and i["prominence"] == "quiet":
            problems.append(f'pinned metric "{i["id"]}" was demoted to quiet')
        if i["prominence"] not in ("attention", "tile", "quiet"):
            problems.append(f'item "{i["id"]}" has invalid prominence "{i["prominence"]}"')
    return {"feedback": "\n".join(problems)}


def route_after_check(state):
    if state["feedback"] and state["retries"] < 2:
        return "triage"          # one shot at self-correction
    return "render"


def render_node(state):
    by_id = {e["metric"]["id"]: e for e in state["entries"]}
    seen = set()
    ordered = []
    for i in state["triage"]["items"]:  # after a failed retry, still repair mechanically
        e = by_id.get(i["id"])
        if not e or i["id"] in seen:
            continue
        seen.add(i["id"])
        prominence = i["prominence"]
        if e["metric"]["tier"] == "pinned" and prominence == "quiet":
            prominence = "tile"
        if prominence not in ("attention", "tile", "quiet"):
            prominence = "tile" if e["metric"]["tier"] == "pinned" else "quiet"
        ordered.append({**e, "prominence": prominence, "display": i["display"],
                        "headline": i["headline"], "note": i["note"]})
    for mid, e in by_id.items():
        if mid not in seen:
            ordered.append({**e, "prominence": "tile" if e["metric"]["tier"] == "pinned" else "quiet",
                            "display": "number", "headline": e["metric"]["name"], "note": ""})
    out_dir = Path("reports"); out_dir.mkdir(exist_ok=True)
    path = render(state["cadence"], state["triage"]["brief"], ordered,
                  out_dir / f'pulse-{date.today().isoformat()}.html')
    return {"report_path": str(path)}


def build_graph():
    g = StateGraph(State)
    g.add_node("fetch_metric", fetch_metric)
    g.add_node("triage", triage_node)
    g.add_node("check", check_node)
    g.add_node("render", render_node)
    g.add_conditional_edges(START, fan_out, ["fetch_metric"])
    g.add_edge("fetch_metric", "triage")
    g.add_edge("triage", "check")
    g.add_conditional_edges("check", route_after_check, {"triage": "triage", "render": "render"})
    g.add_edge("render", END)
    return g.compile()
