"""Consolidated procurement intelligence report: Markdown, DOCX and JSON."""
from __future__ import annotations

import io
import json
from collections import defaultdict

from .. import DISCLAIMER
from ..models import CLASS_LABELS, Classification, Finding, FindingType, ReviewStatus

C = Classification
ORDER = [C.VERIFIED_NON_COMPLIANT, C.CONFLICTING_EVIDENCE, C.EVIDENCE_INSUFFICIENT, C.VERIFIED_COMPLIANT]


def _loc(f: Finding) -> str:
    if not f.evidence:
        return "—"
    e = f.evidence[0]
    return f"{e.filename}" + (f", p.{e.page}" if e.page else "") + (f", § {e.section}" if e.section else "")


def report_data(project: dict, state: dict) -> dict:
    job = state["job"]
    return {"project": {k: project.get(k) for k in ("id", "name", "description", "is_synthetic", "config")},
            "job": {k: job.get(k) for k in ("id", "status", "created_at", "updated_at", "steps", "summary")},
            "disclaimer": DISCLAIMER,
            "requirements": [r.model_dump() for r in state["requirements"]],
            "bid_summaries": [b.model_dump() for b in state["bid_summaries"]],
            "findings": [f.model_dump(mode="json") for f in state["findings"]],
            "validation_issues": state.get("validation_issues", [])}


def to_json(project: dict, state: dict) -> str:
    return json.dumps(report_data(project, state), indent=2, default=str)


def to_markdown(project: dict, state: dict) -> str:
    job, findings, summary = state["job"], state["findings"], state["job"]["summary"]
    L = [f"# OT-READY AI — Procurement Intelligence Report", "",
         f"**Project:** {project['name']} ({project['id']})" + ("  \n**Illustrative Dataset · Evaluation Workspace** — not real vendor submissions or procurement outcomes"
                                                              if project.get("is_synthetic") else ""),
         f"**Analysis job:** {job['id']} — {job['status']} — {job['updated_at']}", "",
         f"> {DISCLAIMER}", "", "## 1. Executive summary", ""]
    L.append(f"- Requirements extracted: {summary.get('requirements_total')} "
             f"({summary.get('requirements_unparsed')} need manual interpretation)")
    L.append(f"- Findings: {summary.get('findings_total')}; awaiting human review: "
             f"{sum(1 for f in findings if f.human_review_status == ReviewStatus.PENDING)}")
    for c in C:
        L.append(f"- {CLASS_LABELS[c]}: {summary.get('by_classification', {}).get(c.value, 0)}")
    L += ["", "### Vendor overview", "", "| Vendor | Assessed | Compliant | Non-compliant | Insufficient | "
          "Conflicting | Readiness % | Quoted total | Like-for-like price? |", "|---|---|---|---|---|---|---|---|---|"]
    for v, s in summary.get("vendors", {}).items():
        price = f"{s['currency'] or ''} {s['total_price']:,.0f}" if s.get("total_price") else "not stated"
        comp = {True: "yes", False: "NO", None: "—"}[s.get("price_comparable")]
        L.append(f"| {v} | {s['assessed']} | {s['VERIFIED_COMPLIANT']} | {s['VERIFIED_NON_COMPLIANT']} | "
                 f"{s['EVIDENCE_INSUFFICIENT']} | {s['CONFLICTING_EVIDENCE']} | {s['readiness_pct']} | {price} | {comp} |")
    L += ["", "Readiness % = share of assessed items verified compliant from submitted documents. It is not a "
          "recommendation to award.", ""]

    L += ["## 2. Critical issues (non-compliant and conflicting)", ""]
    crit = [f for f in findings if f.classification in (C.VERIFIED_NON_COMPLIANT, C.CONFLICTING_EVIDENCE)]
    L += _table(sorted(crit, key=lambda f: (f.vendor_id or "", f.requirement_id)))
    L += ["", "## 3. Missing evidence register", ""]
    L += _table(sorted([f for f in findings if f.classification == C.EVIDENCE_INSUFFICIENT],
                       key=lambda f: (f.vendor_id or "", f.requirement_id)))
    L += ["", "## 4. Commercial comparison", ""]
    for b in state["bid_summaries"]:
        L.append(f"### {b.vendor_id}")
        L.append(f"- Quoted total: {b.currency or ''} {b.total_price:,.0f}" if b.total_price else
                 "- Quoted total: not stated")
        L.append(f"- Like-for-like: {'yes' if b.price_comparable else 'NO — ' + (b.comparability_note or '')}")
        for k, v in {**b.scope, **b.accessories}.items():
            L.append(f"  - {k}: {v}")
        if b.exclusions:
            L.append("- Exclusions found: " + "; ".join(f"“{x}”" for x in b.exclusions))
        L.append("")
    L += ["## 5. Infrastructure interface issues (qualified engineering review required)", ""]
    L += _table([f for f in findings if f.agent == "OT-INTERFACE" and f.classification != C.VERIFIED_COMPLIANT])
    L += ["", "## 6. Human review decisions", ""]
    reviewed = [f for f in findings if f.human_review_status in (ReviewStatus.APPROVED, ReviewStatus.REJECTED,
                                                                 ReviewStatus.OVERRIDDEN)]
    L += _table(reviewed) if reviewed else ["No findings have been reviewed yet."]
    L += ["", "## 7. Method", "",
          "- Requirements and vendor statements are extracted deterministically from the documents; Gemini is "
          "used only (if enabled) to read text the parser cannot, and its output is verified verbatim against "
          "the source before use.",
          "- Compliance is decided by deterministic rules (numeric limits, ranges, unit conversions).",
          "- Missing statements are classified ‘Evidence insufficient’ — never assumed compliant.",
          "- Every evidence excerpt was re-located verbatim in the cited document by the orchestrator.",
          f"- Validation issues: {len(state.get('validation_issues', []))}", ""]
    return "\n".join(L)


def _table(fs: list[Finding]) -> list[str]:
    if not fs:
        return ["None."]
    out = ["| Req ID | Vendor | Item | Classification | Expected | Observed | Source | Conf. | Review |",
           "|---|---|---|---|---|---|---|---|---|"]
    for f in fs:
        cells = [f.requirement_id, f.vendor_id or "—", f.title, CLASS_LABELS[f.classification],
                 f.expected_value or "—", f.observed_value or "—", _loc(f), f"{f.confidence:.2f}",
                 f.human_review_status.value]
        out.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells) + " |")
    return out


def to_docx(project: dict, state: dict) -> bytes:
    import docx
    from docx.shared import Pt, RGBColor

    md = to_markdown(project, state)
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10)
    table_rows: list[list[str]] = []

    def flush():
        if not table_rows:
            return
        t = d.add_table(rows=0, cols=len(table_rows[0]))
        t.style = "Light Grid Accent 1"
        for i, r in enumerate(table_rows):
            cells = t.add_row().cells
            for c, v in zip(cells, r):
                c.text = v
                for p in c.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(8)
                        run.bold = i == 0
        table_rows.clear()
        d.add_paragraph()

    for line in md.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= {"-"} for c in cells):
                continue
            table_rows.append(cells)
            continue
        flush()
        if line.startswith("# "):
            d.add_heading(line[2:], 0)
        elif line.startswith("## "):
            d.add_heading(line[3:], 1)
        elif line.startswith("### "):
            d.add_heading(line[4:], 2)
        elif line.startswith("> "):
            p = d.add_paragraph(line[2:])
            p.runs[0].italic = True
            p.runs[0].font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        elif line.strip().startswith("- "):
            d.add_paragraph(line.strip()[2:].replace("**", ""), style="List Bullet")
        elif line.strip():
            d.add_paragraph(line.replace("**", ""))
    flush()
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
