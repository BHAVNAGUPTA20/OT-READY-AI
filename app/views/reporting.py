"""Reporting: boardroom-style report preview and exports (DOCX / Markdown / JSON / HTML)."""
from __future__ import annotations

from collections import Counter

import streamlit as st

from otready import DISCLAIMER
from otready.models import Classification, FindingType, ReviewStatus
from otready.reporting import report as R

from ..ui import components as U
from ..ui import data as D
from ..ui import theme as T
from .common import need_project, need_state

C = Classification


def report_html(p: dict, s: dict) -> str:
    fs = s["findings"]
    summ = s["job"]["summary"]
    vendors = summ.get("vendors", {})
    E = U.esc
    illustrative = bool(p.get("is_synthetic"))
    crit = sorted([f for f in fs if f.classification in (C.VERIFIED_NON_COMPLIANT, C.CONFLICTING_EVIDENCE)
                   and f.finding_type != FindingType.CROSS_AGENT_CONFLICT],
                  key=lambda f: (D.TIER_RANK[D.tier(f)], f.vendor_id or "", f.requirement_id))
    gaps = [f for f in fs if f.classification == C.EVIDENCE_INSUFFICIENT]
    iface = [f for f in fs if f.agent == "OT-INTERFACE" and f.classification != C.VERIFIED_COMPLIANT]
    reviewed = [f for f in fs if f.human_review_status in (ReviewStatus.APPROVED, ReviewStatus.REJECTED,
                                                           ReviewStatus.OVERRIDDEN)]

    def tbl(rows, head):
        return ('<table class="mx"><tr>' + "".join(f"<th>{E(h)}</th>" for h in head) + "</tr>" +
                "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")

    vrows = []
    for v, d in sorted(vendors.items(), key=lambda kv: -kv[1]["readiness_pct"]):
        price = f"{d['currency'] or ''} {d['total_price']:,.0f}" if d.get("total_price") else "not stated"
        vrows.append([f"<b>{E(v)}</b>", d["assessed"], d["VERIFIED_COMPLIANT"], d["VERIFIED_NON_COMPLIANT"],
                      d["EVIDENCE_INSUFFICIENT"], d["CONFLICTING_EVIDENCE"], f"<b>{d['readiness_pct']:.0f}%</b>", E(price),
                      "Yes" if d.get("price_comparable") else "<b style='color:#b45309'>No</b>"])
    crows = [[D.tier(f) and U.tier_badge(D.tier(f)), E(f.vendor_id or "—"), f"<span class='mono'>{E(f.requirement_id)}</span>",
              E(f.title), E(f.expected_value or "—"), E(f.observed_value or "—"),
              E((f.evidence[0].filename + (f" p.{f.evidence[0].page}" if f.evidence[0].page else "")) if f.evidence else "—"),
              U.assurance_badge(f.assurance_level.value)] for f in crit]
    gap_by = Counter(f.vendor_id or "Specification" for f in gaps)
    irows = [[U.status_dot(f.classification.value), E(f.vendor_id), E(f.title), E(f.observed_value or "—"),
              E({"infrastructure": "Infrastructure", "vendor": "Vendor", "compatibility": "Compatibility"}.get(
                  f.root_cause_party or "", "—"))] for f in sorted(iface, key=lambda f: (f.issue_key or "", f.vendor_id))]
    rrows = [[E(f.vendor_id or "—"), E(f.requirement_id), E(f.title), U.assurance_badge(f.assurance_level.value),
              U.cls_badge(f.classification.value)] for f in reviewed]
    ins = "".join(f"<li><b>{E(t)}.</b> {E(x)}</li>" for _, t, x in D.insights(s))
    cover_flag = ('<span class="tag amber">Illustrative Dataset — not real vendor submissions or procurement '
                  'outcomes</span>' if illustrative else "")
    return f"""<div class="rp">
<div class="cover"><div class="k">OT-READY AI · Procurement Intelligence Report</div>
<h1>{E(D.display_name(p))}</h1>
<div style="color:#475569">Operating theatre equipment &amp; infrastructure assurance · Assessment {E(s['job']['id'])}
 · {E(s['job']['updated_at'][:16].replace('T', ' '))} UTC</div>
<div style="margin-top:10px"><span class="tag teal">Evaluation Workspace</span> {cover_flag}</div></div>
<p class="disc">{E(DISCLAIMER)}</p>
<h2>1. Executive summary</h2>
<p>{summ.get('requirements_total', 0)} requirements were extracted ({summ.get('requirements_unparsed', 0)} need human
interpretation). Assessment produced {summ.get('findings_total', 0)} findings describing
{summ.get('unique_open_issues', 0)} unique open issues; {sum(1 for f in fs if f.human_review_status == ReviewStatus.PENDING)}
findings await qualified review.</p><ul>{ins}</ul>
<h2>2. Vendor overview</h2>
{tbl(vrows, ["Vendor", "Items", "Compliant", "Non-compliant", "Gaps", "Conflicting", "Readiness", "Quoted total", "Like-for-like"])}
<p class="disc">Readiness = items verified compliant from submitted documents ÷ items assessed (one count per item,
worst outcome across agents). It is not an award recommendation. Prices are shown exactly as quoted; no cost is
estimated for excluded items.</p>
<h2>3. Critical issues</h2>
{tbl(crows, ["Severity", "Vendor", "Req", "Item", "Expected", "Observed", "Source", "Assurance"]) if crows else "<p>None.</p>"}
<h2>4. Evidence gaps</h2>
<p>{len(gaps)} item(s) could not be established from the documents and are treated as gaps — never as compliance:
{E(', '.join(f'{v}: {n}' for v, n in gap_by.most_common()))}.</p>
<h2>5. Infrastructure interfaces (qualified engineering review required)</h2>
{tbl(irows, ["Outcome", "Vendor", "Check", "Observed", "Root cause"]) if irows else "<p>No open interface issues.</p>"}
<h2>6. Human review decisions</h2>
{tbl(rrows, ["Vendor", "Req", "Item", "Assurance", "Classification"]) if rrows else "<p>No decisions recorded yet.</p>"}
<h2>7. Method and limitations</h2>
<ul><li>Requirements and vendor statements are extracted deterministically; compliance is decided by explicit rules
(limits, ranges, unit conversions, scope qualifiers and quantities).</li>
<li>Missing statements are evidence gaps, never compliance. Every cited excerpt is re-located verbatim in its source.</li>
<li>Open items before institutional use: authentication and role-based access, independent validation on real
tenders, external anchoring of the audit trail, encryption at rest, live testing of language assistance.</li></ul>
</div>"""


def report():
    p = need_project()
    s = need_state()
    U.page_header("Reporting", "Procurement Intelligence Report",
                  "Boardroom-ready summary of the latest assessment, reflecting all recorded human decisions",
                  U.env_chips(p))
    html_body = report_html(p, s)
    c1, c2, c3, c4 = st.columns(4)
    c1.download_button("Word (.docx)", R.to_docx(p, s), f"{p['id']}_procurement_report.docx",
                       "application/vnd.openxmlformats-officedocument.wordprocessingml.document", width="stretch",
                       icon=":material/description:", type="primary")
    c2.download_button("Print-ready HTML", _standalone(html_body), f"{p['id']}_procurement_report.html", "text/html",
                       width="stretch", icon=":material/print:")
    c3.download_button("Markdown", R.to_markdown(p, s).encode(), f"{p['id']}_procurement_report.md", "text/markdown",
                       width="stretch", icon=":material/notes:")
    c4.download_button("JSON (machine-readable)", R.to_json(p, s).encode(), f"{p['id']}_procurement_report.json",
                       "application/json", width="stretch", icon=":material/data_object:")
    st.write("")
    U.md(html_body)


def _standalone(body: str) -> bytes:
    from ..ui.theme import CSS

    css = CSS.replace("<style>", "").replace("</style>", "")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>OT-READY AI report</title><style>{css}"
            "body{background:#f4f6fa;padding:30px;font-family:Inter,Segoe UI,Arial,sans-serif}"
            "@media print{body{background:#fff;padding:0}.rp{box-shadow:none;border:0}}</style></head>"
            f"<body>{body}</body></html>").encode()
