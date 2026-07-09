"""The two LLM roles: turn a wish into a metric, and turn numbers into a report.

Everything the agent decides arrives as JSON and is validated here; math is
never delegated to the model — it sees deterministic signals and full series
and decides prominence, layout, and narrative.
"""
import json
import os

from google import genai

from sources import CATALOG, FETCHERS

DERIVES = "value (daily value as-is) | sum_7d (rolling 7-day total) | mean_7d (rolling 7-day average) | volatility_7d (rolling 7-day coefficient of variation, %)"


def get_client():
    return genai.Client(
        vertexai=True,
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
    )


def _json_call(client, prompt):
    response = client.models.generate_content(
        model=os.environ.get("GENERATION_MODEL", "gemini-2.5-flash"),
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    return json.loads(response.text)


def suggest_metric(client, wish, existing_ids):
    """Natural-language wish -> concrete metric proposal grounded in the catalog."""
    prompt = f"""You configure metrics for a monitoring agent. A user said what they want to watch;
propose ONE concrete metric using only the sources below.

{CATALOG}

Derivations that can be applied to a source's daily series:
{DERIVES}

Reply as JSON:
{{
 "id": "snake_case, short, not one of {sorted(existing_ids)}",
 "name": "short human name",
 "source": "<source key>",
 "params": {{...exactly the params that source needs...}},
 "derive": "value|sum_7d|mean_7d|volatility_7d",
 "unit": "display unit, e.g. $, %, mm, views, quakes/day, or empty",
 "tier": "pinned (always in the report) | watch (report when notable) | quiet (only on major shifts)",
 "formula": "one plain-English sentence: exactly how this number is computed",
 "rationale": "one sentence: why this source/derivation fits the request"
}}

Pick the tier yourself from how the request is phrased (e.g. "keep an eye on" -> quiet or watch,
"always show me" -> pinned). If the request is ambiguous, choose the most useful interpretation.

User request: {wish}"""
    proposal = _json_call(client, prompt)
    if proposal["source"] not in FETCHERS:
        raise ValueError(f"agent proposed unknown source {proposal['source']!r}")
    if proposal["tier"] not in ("pinned", "watch", "quiet"):
        proposal["tier"] = "watch"
    return proposal


def triage(client, cadence, metrics):
    """Decide, per metric, how much of the reader's attention it deserves today.

    metrics: [{id, name, unit, tier, formula, signals: {...}, series: [[date, value], ...]}]
    """
    prompt = f"""You are the analyst writing a {cadence} monitoring report. You see every metric's
full recent series and deterministic change signals (change_pct vs previous {"week" if cadence == "weekly" else "day"},
z_score vs trailing 30-day window). The reader is busy: surface only what matters or needs action.

Rules you must follow:
- tier "pinned": ALWAYS include, prominence "tile" at minimum; promote to "attention" only if it moved sharply.
- tier "watch": prominence "tile" when moving or interesting, else "quiet".
- tier "quiet": prominence "quiet" unless there is a major shift (|z| >= 2) -> then "attention".
- "attention" is reserved for things that matter: if a move is within the typical range (|z_score| < 2),
  it is NOT attention-worthy, no matter how large the day-over-day percentage looks — noisy count
  metrics swing wildly every day. If your note would say "within the typical range", the metric
  belongs in "tile" or "quiet", not "attention". An empty attention section is a fine outcome.
- prominence "attention" items each get a chart and 1-2 sentences saying what happened and, if warranted, what to check or do.
- display: "number" for stable pinned values, "spark" to show shape cheaply, "chart" only for attention items.
- Never invent numbers not present in the data. Refer to values approximately ("about", "roughly") if rounding.

Reply as JSON:
{{
 "brief": "2-3 sentences: the report in a nutshell, leading with the single most important thing",
 "items": [
   {{"id": "<metric id>", "prominence": "attention|tile|quiet",
     "display": "number|spark|chart",
     "headline": "<=8 words, the takeaway for this metric",
     "note": "1-2 sentences for attention items, else empty string"}}
 ]
}}
Order "items" by how much attention each deserves, most first. Include every metric exactly once.

Metrics:
{json.dumps(metrics, indent=1)}"""
    result = _json_call(client, prompt)
    # the agent proposes, the code disposes: enforce hard rules
    by_id = {m["id"]: m for m in metrics}
    seen = set()
    items = []
    for item in result.get("items", []):
        m = by_id.get(item.get("id"))
        if not m or m["id"] in seen:
            continue
        seen.add(m["id"])
        if m["tier"] == "pinned" and item.get("prominence") == "quiet":
            item["prominence"] = "tile"
        if item.get("prominence") not in ("attention", "tile", "quiet"):
            item["prominence"] = "tile" if m["tier"] == "pinned" else "quiet"
        items.append(item)
    for mid in by_id:  # anything the model forgot still shows up
        if mid not in seen:
            items.append({"id": mid, "prominence": "tile" if by_id[mid]["tier"] == "pinned" else "quiet",
                          "display": "number", "headline": by_id[mid]["name"], "note": ""})
    result["items"] = items
    return result
