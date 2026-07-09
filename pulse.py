"""pulse — an agentic metric watcher.

  python pulse.py add "watch bitcoin price, always show it"   propose & save a metric
  python pulse.py list                                        show configured metrics
  python pulse.py run [--open]                                fetch, triage, write the report
  python pulse.py schedule                                    print the crontab line for your cadence
"""
import json
import os
import sys
import webbrowser
from pathlib import Path

import yaml

from agent import get_client, suggest_metric, triage
from render import render
from sources import fetch
from store import Store, derive, signals

CONFIG = Path("config.yaml")


def load_env():
    if Path(".env").exists():
        for line in Path(".env").read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def load_config():
    cfg = yaml.safe_load(CONFIG.read_text()) if CONFIG.exists() else {}
    cfg.setdefault("cadence", "daily")
    cfg.setdefault("metrics", [])
    return cfg


def cmd_add(wish):
    cfg = load_config()
    client = get_client()
    proposal = suggest_metric(client, wish, [m["id"] for m in cfg["metrics"]])
    print(f'\n  proposed metric  {proposal["name"]}  [{proposal["id"]}]')
    print(f'  source           {proposal["source"]}  {json.dumps(proposal["params"])}')
    print(f'  formula          {proposal["formula"]}')
    print(f'  tier             {proposal["tier"]}')
    print(f'  why              {proposal["rationale"]}\n')
    if input("add it? [y/n] ").strip().lower() not in ("y", "yes"):
        print("skipped.")
        return
    proposal["added_from"] = wish
    proposal.pop("rationale", None)
    cfg["metrics"].append(proposal)
    CONFIG.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    print(f'saved. {len(cfg["metrics"])} metric(s) configured.')


def cmd_list():
    cfg = load_config()
    print(f'cadence: {cfg["cadence"]}')
    for m in cfg["metrics"]:
        print(f'  [{m["tier"]:6}] {m["id"]:22} {m["formula"]}')


def cmd_run(open_report=False):
    cfg = load_config()
    if not cfg["metrics"]:
        sys.exit("no metrics configured — add one with: python pulse.py add \"...\"")
    store = Store()
    entries = []
    for m in cfg["metrics"]:
        print(f'  fetching {m["id"]} ...')
        try:
            store.upsert(m["id"], fetch(m["source"], m["params"]))
        except Exception as e:  # a dead source shouldn't kill the report
            print(f'    warning: fetch failed ({e}); using stored history')
        series = derive(store.series(m["id"]), m.get("derive", "value"))
        if not series:
            print(f'    warning: no data at all for {m["id"]}, skipping')
            continue
        entries.append({"metric": m, "series": series,
                        "signals": signals(series, cfg["cadence"])})

    print("  triaging with the agent ...")
    client = get_client()
    result = triage(client, cfg["cadence"], [
        {"id": e["metric"]["id"], "name": e["metric"]["name"],
         "unit": e["metric"].get("unit", ""), "tier": e["metric"]["tier"],
         "formula": e["metric"]["formula"], "signals": e["signals"],
         "series": [[d, round(v, 4)] for d, v in e["series"][-30:]]}
        for e in entries])

    by_id = {e["metric"]["id"]: e for e in entries}
    ordered = [{**by_id[i["id"]], "prominence": i["prominence"],
                "display": i["display"], "headline": i["headline"], "note": i["note"]}
               for i in result["items"] if i["id"] in by_id]

    out_dir = Path("reports"); out_dir.mkdir(exist_ok=True)
    from datetime import date
    path = render(cfg["cadence"], result["brief"], ordered,
                  out_dir / f'pulse-{date.today().isoformat()}.html')
    print(f'  report: {path}')
    if open_report:
        webbrowser.open(path.resolve().as_uri())


def cmd_schedule():
    cfg = load_config()
    here = Path.cwd()
    line = ("0 8 * * *" if cfg["cadence"] == "daily" else "0 8 * * 1")
    print("add this line to your crontab (crontab -e):\n")
    print(f'{line} cd {here} && .venv/bin/python pulse.py run')


if __name__ == "__main__":
    load_env()
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__.strip())
    cmd = args[0]
    if cmd == "add" and len(args) > 1:
        cmd_add(" ".join(args[1:]))
    elif cmd == "list":
        cmd_list()
    elif cmd == "run":
        cmd_run(open_report="--open" in args)
    elif cmd == "schedule":
        cmd_schedule()
    else:
        sys.exit(__doc__.strip())
