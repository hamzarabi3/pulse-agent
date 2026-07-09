"""Render the triaged report as one self-contained HTML file (inline SVG, no JS)."""
from datetime import date

CSS = """
:root {
  --surface: #fcfcfb; --page: #f9f9f7; --ink: #0b0b0b; --ink-2: #52514e;
  --muted: #898781; --grid: #e1e0d9; --border: rgba(11,11,11,0.10);
  --blue: #2a78d6; --aqua: #1baf7a; --red: #e34948; --good: #006300; --bad: #d03b3b;
}
@media (prefers-color-scheme: dark) {
  :root { --surface: #1a1a19; --page: #0d0d0d; --ink: #ffffff; --ink-2: #c3c2b7;
    --grid: #2c2c2a; --border: rgba(255,255,255,0.10);
    --blue: #3987e5; --aqua: #199e70; --red: #e66767; --good: #0ca30c; --bad: #e66767; }
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background: var(--page);
  color: var(--ink); line-height: 1.5; }
.wrap { max-width: 860px; margin: 0 auto; padding: 28px 18px; }
h1 { font-size: 21px; font-weight: 650; }
.date { font-size: 13px; color: var(--ink-2); margin-bottom: 14px; }
.brief { background: var(--surface); border: 1px solid var(--border); border-left: 3px solid var(--blue);
  border-radius: 8px; padding: 14px 18px; font-size: 14.5px; margin-bottom: 22px; }
h2 { font-size: 12px; font-weight: 600; color: var(--muted); text-transform: uppercase;
  letter-spacing: 0.8px; margin: 22px 0 10px; }
.attn { background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
  padding: 16px 18px; margin-bottom: 12px; }
.attn .head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.attn .headline { font-size: 15px; font-weight: 650; }
.attn .value { font-size: 15px; font-variant-numeric: tabular-nums; color: var(--ink-2); }
.attn .note { font-size: 13.5px; color: var(--ink-2); margin: 4px 0 10px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }
.tile { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 12px 16px; }
.tile .name { font-size: 11.5px; color: var(--ink-2); text-transform: uppercase; letter-spacing: 0.5px; }
.tile .headline { font-size: 12px; color: var(--muted); margin-top: 2px; }
.tile .value { font-size: 24px; font-weight: 700; margin: 2px 0; font-variant-numeric: tabular-nums; }
.delta { font-size: 12.5px; color: var(--muted); }
.delta.up { color: var(--good); } .delta.down { color: var(--bad); }
.quiet { font-size: 13px; color: var(--ink-2); background: var(--surface); border: 1px solid var(--border);
  border-radius: 8px; padding: 10px 16px; }
.quiet b { font-weight: 600; }
footer { font-size: 12px; color: var(--muted); margin-top: 22px; }
svg text { font-family: inherit; }
"""


def _fmt(v, unit=""):
    if v is None:
        return "–"
    a = abs(v)
    if a >= 1e6: s = f"{v/1e6:.2f}M"
    elif a >= 1e4: s = f"{v/1e3:.1f}K"
    elif a >= 100: s = f"{v:,.0f}"
    elif a >= 1: s = f"{v:,.2f}"
    else: s = f"{v:.4f}"
    return f"${s}" if unit == "$" else f"{s}{unit and ' ' + unit}"


def _delta(sig):
    pct = sig.get("change_pct")
    if pct is None:
        return ""
    cls = "up" if pct >= 0 else "down"
    return f'<span class="delta {cls}">{"▲" if pct >= 0 else "▼"} {abs(pct):.1f}%</span>'


def _spark(values, color="var(--blue)", w=130, h=34):
    if len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    pts = " ".join(f"{i * w / (len(values) - 1):.1f},{h - 3 - (v - lo) / span * (h - 6):.1f}"
                   for i, v in enumerate(values))
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linejoin="round" stroke-linecap="round"/></svg>')


def _chart(series, unit="", w=780, h=150):
    if len(series) < 2:
        return ""
    dates = [d for d, _ in series]
    values = [v for _, v in series]
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    left, right, top, bot = 8, 84, 8, 20
    iw, ih = w - left - right, h - top - bot
    pts = " ".join(f"{left + i * iw / (len(values) - 1):.1f},{top + ih - (v - lo) / span * ih:.1f}"
                   for i, v in enumerate(values))
    gy = [top, top + ih / 2, top + ih]
    grid = "".join(f'<line x1="{left}" y1="{y:.1f}" x2="{left+iw}" y2="{y:.1f}" '
                   f'stroke="var(--grid)" stroke-width="1"/>' for y in gy)
    labels = (f'<text x="{left+iw+6}" y="{top+4}" font-size="10.5" fill="var(--muted)">{_fmt(hi, unit)}</text>'
              f'<text x="{left+iw+6}" y="{top+ih+4}" font-size="10.5" fill="var(--muted)">{_fmt(lo, unit)}</text>'
              f'<text x="{left}" y="{h-4}" font-size="10.5" fill="var(--muted)">{dates[0]}</text>'
              f'<text x="{left+iw}" y="{h-4}" font-size="10.5" fill="var(--muted)" text-anchor="end">{dates[-1]}</text>')
    return (f'<svg width="100%" height="{h}" viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img">'
            f'{grid}<polyline points="{pts}" fill="none" stroke="var(--blue)" stroke-width="2" '
            f'stroke-linejoin="round"/>{labels}</svg>')


def render(cadence, brief, entries, out_path):
    """entries: [{metric, signals, series, prominence, display, headline, note}] in agent order."""
    attention = [e for e in entries if e["prominence"] == "attention"]
    tiles = [e for e in entries if e["prominence"] == "tile"]
    quiet = [e for e in entries if e["prominence"] == "quiet"]

    parts = [f'<h1>Pulse — {cadence.capitalize()} report</h1>',
             f'<div class="date">{date.today().strftime("%A, %B %d, %Y")}</div>',
             f'<div class="brief">{brief}</div>']

    if attention:
        parts.append("<h2>Needs attention</h2>")
        for e in attention:
            m, sig = e["metric"], e["signals"]
            parts.append(
                f'<div class="attn"><div class="head"><span class="headline">{e["headline"]}</span>'
                f'<span class="value">{m["name"]}: {_fmt(sig["latest"], m.get("unit", ""))} {_delta(sig)}</span></div>'
                f'<div class="note">{e["note"]}</div>'
                f'{_chart(e["series"][-30:], m.get("unit", ""))}</div>')

    if tiles:
        parts.append("<h2>Pulse</h2><div class='tiles'>")
        for e in tiles:
            m, sig = e["metric"], e["signals"]
            spark = _spark([v for _, v in e["series"][-30:]]) if e["display"] == "spark" else ""
            parts.append(
                f'<div class="tile"><div class="name">{m["name"]}</div>'
                f'<div class="value">{_fmt(sig["latest"], m.get("unit", ""))}</div>'
                f'<div>{_delta(sig)}</div>{spark}'
                f'<div class="headline">{e["headline"]}</div></div>')
        parts.append("</div>")

    if quiet:
        line = " · ".join(
            f'<b>{e["metric"]["name"]}</b> {_fmt(e["signals"]["latest"], e["metric"].get("unit", ""))}'
            + (f' ({e["signals"]["change_pct"]:+.1f}%)' if e["signals"]["change_pct"] is not None else "")
            for e in quiet)
        parts.append(f'<h2>Steady</h2><div class="quiet">Within normal range: {line}</div>')

    parts.append('<footer>Generated by pulse-agent — metrics chosen in natural language, '
                 'report triaged by the agent: only movers get charts, pinned metrics always show.</footer>')

    html = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1.0">'
            f'<title>Pulse — {cadence} report {date.today().isoformat()}</title>'
            f'<style>{CSS}</style></head><body><div class="wrap">{"".join(parts)}</div></body></html>')
    out_path.write_text(html)
    return out_path
