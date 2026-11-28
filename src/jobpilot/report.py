"""A one-page HTML report: what was applied to, what needs you, and the best matches."""

from __future__ import annotations

from html import escape
from pathlib import Path

from jobpilot.db import Tracker

STATUS_LABEL = {
    "applied": ("Applied", "ok"),
    "needs_manual": ("Needs you", "warn"),
    "external": ("Apply on company site", "info"),
    "failed": ("Failed", "bad"),
    "skipped": ("Skipped", "muted"),
    "ask_you": ("Waiting for your OK", "warn"),
    None: ("Not yet", "muted"),
}


def write(tracker: Tracker, path: Path, min_score: int) -> Path:
    rows = [r for r in tracker.rows() if r["status"] or (not r["rejected"] and r["score"] >= min_score)]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"] or "pending"] = counts.get(r["status"] or "pending", 0) + 1

    body = []
    for r in rows:
        label, cls = STATUS_LABEL.get(r["status"], (r["status"], "muted"))
        link = r["apply_url"] if r["status"] == "external" and r["apply_url"] else r["url"]
        body.append(
            f"<tr data-status='{escape(r['status'] or 'pending')}'>"
            f"<td><span class='tag {cls}'>{escape(label)}</span></td>"
            f"<td class='num'>{r['score']}</td>"
            f"<td><a href='{escape(link)}' target='_blank'>{escape(r['title'])}</a>"
            f"<div class='muted'>{escape(r['reasons'] or '')}</div></td>"
            f"<td>{escape(r['company'])}</td><td>{escape(r['source'])}</td>"
            f"<td class='muted'>{escape(r['detail'] or '')}<br>{escape(r['status_at'] or '')}</td></tr>"
        )

    def summary_label(k: str) -> str:
        return "matches not tried" if k == "pending" else STATUS_LABEL.get(k, (k,))[0]

    summary = " · ".join(f"<b>{v}</b> {escape(summary_label(k))}" for k, v in sorted(counts.items()))
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>jobpilot report</title>
<style>
:root {{ --bg:#f7f7f5; --panel:#fff; --ink:#18181b; --muted:#6b6b73; --line:#e6e5e1; --ok:#0f766e;
  --warn:#b45309; --bad:#b91c1c; --info:#1d4ed8; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#111113; --panel:#19191c; --ink:#ececee;
  --muted:#9d9da6; --line:#2a2a2f; --ok:#2dd4bf; --warn:#fbbf24; --bad:#f87171; --info:#93c5fd; }} }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:14px/1.5 system-ui, sans-serif; }}
main {{ max-width:1200px; margin:0 auto; padding:24px 16px; }}
h1 {{ margin:0 0 4px; }} a {{ color:var(--ink); font-weight:600; }}
.filters {{ margin:14px 0; display:flex; gap:6px; flex-wrap:wrap; }}
.filters button {{ border:1px solid var(--line); background:var(--panel); color:var(--ink);
  border-radius:99px; padding:5px 12px; cursor:pointer; }}
.filters button.on {{ border-color:var(--ok); color:var(--ok); }}
.wrap {{ overflow-x:auto; background:var(--panel); border:1px solid var(--line); border-radius:12px; }}
table {{ width:100%; border-collapse:collapse; }}
td, th {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--line); vertical-align:top; }}
th {{ font-size:12px; color:var(--muted); text-transform:uppercase; }}
.muted {{ color:var(--muted); font-size:12.5px; }} .num {{ font-variant-numeric:tabular-nums; }}
.tag {{ font-size:12px; font-weight:600; padding:2px 8px; border-radius:99px; white-space:nowrap;
  border:1px solid currentColor; }}
.ok {{ color:var(--ok); }} .warn {{ color:var(--warn); }} .bad {{ color:var(--bad); }}
.info {{ color:var(--info); }}
</style></head><body><main>
<h1>jobpilot</h1><p class="muted">{summary}</p>
<div class="filters">
  <button class="on" data-f="all">All</button><button data-f="applied">Applied</button>
  <button data-f="ask_you">Waiting for your OK</button>
  <button data-f="needs_manual">Needs you</button><button data-f="external">Company site</button>
  <button data-f="pending">Not tried yet</button><button data-f="failed">Failed</button>
</div>
<div class="wrap"><table><thead><tr><th>Status</th><th>Score</th><th>Job</th><th>Company</th>
<th>Site</th><th>Details</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>
</main><script>
document.querySelectorAll('.filters button').forEach(b => b.onclick = () => {{
  document.querySelectorAll('.filters button').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('tbody tr').forEach(tr =>
    tr.hidden = b.dataset.f !== 'all' && tr.dataset.status !== b.dataset.f);
}});
</script></body></html>"""
    path.write_text(html, encoding="utf-8")
    return path
