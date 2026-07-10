"""The two LLM roles, as LangChain structured-output chains.

The model proposes; typed Pydantic schemas and the rule checks in graph.py
dispose. Math is never delegated to the LLM — it sees deterministic signals
and full series and decides prominence, layout, and narrative.
"""
import os

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from sources import CATALOG, FETCHERS

DERIVES = "value (daily value as-is) | sum_7d (rolling 7-day total) | mean_7d (rolling 7-day average) | volatility_7d (rolling 7-day coefficient of variation, %)"


def build_llm():
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")  # route via Vertex AI with ADC
    return ChatGoogleGenerativeAI(
        model=os.environ.get("GENERATION_MODEL", "gemini-2.5-flash"),
        temperature=0.2,
    )


class MetricProposal(BaseModel):
    """A concrete, runnable metric derived from a natural-language wish."""
    id: str = Field(description="snake_case identifier, short")
    name: str = Field(description="short human name")
    source: str = Field(description="one of the catalog source keys")
    params: dict = Field(description="exactly the params that source needs")
    derive: str = Field(description="value | sum_7d | mean_7d | volatility_7d")
    unit: str = Field(description="display unit, e.g. $, %, mm, views/day, or empty")
    tier: str = Field(description="pinned (always in the report) | watch (report when notable) | quiet (only on major shifts)")
    formula: str = Field(description="one plain-English sentence: exactly how this number is computed")
    rationale: str = Field(description="one sentence: why this source/derivation fits the request")


class TriageItem(BaseModel):
    id: str
    prominence: str = Field(description="attention | tile | quiet")
    display: str = Field(description="number | spark | chart")
    headline: str = Field(description="<=8 words, the takeaway for this metric")
    note: str = Field(description="1-2 sentences for attention items, else empty string")


class TriageResult(BaseModel):
    brief: str = Field(description="2-3 sentences: the report in a nutshell, most important thing first")
    items: list[TriageItem] = Field(description="every metric exactly once, most attention-worthy first")


def suggest_metric(llm, wish, existing_ids):
    """Natural-language wish -> validated MetricProposal grounded in the catalog."""
    prompt = f"""You configure metrics for a monitoring agent. A user said what they want to watch;
propose ONE concrete metric using only the sources below.

{CATALOG}

Derivations that can be applied to a source's daily series:
{DERIVES}

Pick the tier yourself from how the request is phrased (e.g. "keep an eye on" -> quiet or watch,
"always show me" -> pinned). The id must not be one of {sorted(existing_ids)}.
If the request is ambiguous, choose the most useful interpretation.

User request: {wish}"""
    proposal = llm.with_structured_output(MetricProposal).invoke(prompt)
    if proposal.source not in FETCHERS:
        raise ValueError(f"agent proposed unknown source {proposal.source!r}")
    if proposal.tier not in ("pinned", "watch", "quiet"):
        proposal.tier = "watch"
    return proposal


TRIAGE_PROMPT = """You are the analyst writing a {cadence} monitoring report. You see every metric's
full recent series and deterministic change signals (change_pct vs previous {basis},
z_score vs trailing 30-day window). The reader is busy: surface only what matters or needs action.

Rules you must follow:
- tier "pinned": ALWAYS include, prominence "tile" at minimum; promote to "attention" only if it moved sharply.
- tier "watch": prominence "tile" when moving or interesting, else "quiet".
- tier "quiet": prominence "quiet" unless there is a major shift (|z| >= 2) -> then "attention".
- "attention" is reserved for things that matter: if a move is within the typical range (|z_score| < 2),
  it is NOT attention-worthy, no matter how large the day-over-day percentage looks — noisy count
  metrics swing wildly every day. If your note would say "within the typical range", the metric
  belongs in "tile" or "quiet", not "attention". An empty attention section is a fine outcome.
- "attention" items each get a chart and 1-2 sentences saying what happened and, if warranted, what to check or do.
- display: "number" for stable pinned values, "spark" to show shape cheaply, "chart" only for attention items.
- Never invent numbers not present in the data. Refer to values approximately ("about", "roughly") if rounding.
{feedback}
Metrics:
{metrics}"""
