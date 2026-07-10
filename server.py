"""Web app for pulse-agent: configure metrics in natural language, run the
report pipeline with live progress, and read reports — all in the browser.

    uvicorn server:app --port 8600
"""
import json
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from agent import build_llm, suggest_metric
from graph import build_graph
from pulse import CONFIG, load_config, load_env

load_env()
app = FastAPI(title="pulse-agent")
ROOT = Path(__file__).parent


def save_config(cfg):
    CONFIG.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/state")
def state():
    cfg = load_config()
    reports = sorted((p.name for p in (ROOT / "reports").glob("pulse-*.html")), reverse=True)
    return {"cadence": cfg["cadence"], "metrics": cfg["metrics"], "reports": reports}


class Wish(BaseModel):
    wish: str


@app.post("/api/suggest")
def api_suggest(w: Wish):
    cfg = load_config()
    proposal = suggest_metric(build_llm(), w.wish, [m["id"] for m in cfg["metrics"]])
    return {**proposal.model_dump(), "added_from": w.wish}


class Proposal(BaseModel):
    id: str; name: str; source: str; params: dict; derive: str
    unit: str; tier: str; formula: str; added_from: str = ""


@app.post("/api/metrics")
def add_metric(p: Proposal):
    cfg = load_config()
    if any(m["id"] == p.id for m in cfg["metrics"]):
        raise HTTPException(409, f"metric id {p.id!r} already exists")
    cfg["metrics"].append(p.model_dump())
    save_config(cfg)
    return {"ok": True, "count": len(cfg["metrics"])}


@app.delete("/api/metrics/{metric_id}")
def delete_metric(metric_id: str):
    cfg = load_config()
    kept = [m for m in cfg["metrics"] if m["id"] != metric_id]
    if len(kept) == len(cfg["metrics"]):
        raise HTTPException(404, "no such metric")
    cfg["metrics"] = kept
    save_config(cfg)
    return {"ok": True, "count": len(kept)}


class Cadence(BaseModel):
    cadence: str


@app.patch("/api/cadence")
def set_cadence(c: Cadence):
    if c.cadence not in ("daily", "weekly"):
        raise HTTPException(422, "cadence must be daily or weekly")
    cfg = load_config()
    cfg["cadence"] = c.cadence
    save_config(cfg)
    return {"ok": True}


@app.post("/api/run")
def run():
    """Run the LangGraph pipeline, streaming one event per completed node."""
    cfg = load_config()
    if not cfg["metrics"]:
        raise HTTPException(400, "no metrics configured")

    def events():
        def sse(obj):
            return f"data: {json.dumps(obj)}\n\n"
        yield sse({"step": "start", "total": len(cfg["metrics"])})
        try:
            for update in build_graph().stream(
                    {"cadence": cfg["cadence"], "metrics": cfg["metrics"]},
                    stream_mode="updates"):
                for node, data in update.items():
                    if node == "fetch_metric":
                        for e in (data or {}).get("entries", []):
                            yield sse({"step": "fetched", "id": e["metric"]["id"]})
                    elif node == "triage":
                        yield sse({"step": "triage"})
                    elif node == "check":
                        yield sse({"step": "check", "feedback": (data or {}).get("feedback", "")})
                    elif node == "render":
                        yield sse({"step": "done", "report": Path(data["report_path"]).name})
        except Exception as e:
            yield sse({"step": "error", "message": str(e)})

    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/reports/{name}")
def report(name: str):
    path = (ROOT / "reports" / name).resolve()
    if path.parent != (ROOT / "reports").resolve() or not path.exists():
        raise HTTPException(404, "no such report")
    return FileResponse(path)
