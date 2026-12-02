"""Read-side helpers for the UI. All business logic stays in the audited `otready` package; this module
only selects, groups and phrases what the backend already produced."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional

import pandas as pd
import streamlit as st

from otready import services
from otready.models import Classification, Finding, FindingType, ReviewStatus

C = Classification
WORKSPACE_NAME = "PROJECT ORION"

TIER_OF = {C.VERIFIED_NON_COMPLIANT: "Critical", C.CONFLICTING_EVIDENCE: "High",
           C.EVIDENCE_INSUFFICIENT: "Moderate", C.VERIFIED_COMPLIANT: "Assured"}
TIER_RANK = {"Critical": 0, "High": 1, "Moderate": 2, "Assured": 3}
DOMAIN_LABEL = {"anaesthesia_workstation": "Anaesthesia workstation", "ventilator": "Ventilator",
                "patient_monitor": "Patient monitor", "documentation": "Documentation", "commercial": "Commercial",
                "medical_gas": "Medical gas", "electrical": "Electrical & UPS"}
ANNOTATION_ACTIONS = {"finding.clarification_requested": "Clarification requested",
                      "finding.escalated": "Escalated"}


@st.cache_resource
def _db():
    return services.get_db()


def db():
    return _db()


def project_id() -> Optional[str]:
    return st.session_state.get("project_id")


def project() -> Optional[dict]:
    pid = project_id()
    return db().get_project(pid) if pid else None


def display_name(p: Optional[dict]) -> str:
    if not p:
        return "No workspace"
    # never surface the internal dataset label; the classification is shown separately
    return p["name"].replace(" (synthetic)", "").replace("(synthetic)", "").strip()


def state() -> Optional[dict]:
    pid = project_id()
    return services.latest_state(db(), pid) if pid else None


def doc_roles(pid: Optional[str]) -> dict[str, str]:
    return {d["id"]: d["role"] for d in db().list_documents(pid)} if pid else {}


def requirement_map(st_: dict) -> dict:
    out = {}
    for r in st_["requirements"]:
        out.setdefault(r.requirement_id.split("#")[0], r)
    return out


def tier(f: Finding) -> str:
    return TIER_OF[f.classification]


def annotations(job_id: str) -> dict[str, list[str]]:
    """Clarification/escalation actions are recorded in the audit trail (no status change)."""
    out: dict[str, list[str]] = defaultdict(list)
    import json

    for e in reversed(db().audit_entries(job_id, limit=2000)):
        if e["action"] in ANNOTATION_ACTIONS:
            d = json.loads(e["details_json"] or "{}")
            out[d.get("finding_id")].append(f"{ANNOTATION_ACTIONS[e['action']]} by {e['actor'].replace('human:', '')} "
                                            f"({e['ts'][:16].replace('T', ' ')}): {d.get('note', '')}")
    return out


def findings_frame(fs: list[Finding]) -> pd.DataFrame:
    rows = []
    for f in fs:
        e = next((x for x in f.evidence), None)
        rows.append({
            "Tier": tier(f), "Outcome": OUT[f.classification.value], "Assurance": ASSUR[f.assurance_level.value],
            "Vendor": f.vendor_id or "—", "Req": f.requirement_id, "Item": f.title,
            "Expected": f.expected_value or "—", "Observed": f.observed_value or "—",
            "Source": (e.filename + (f" · p.{e.page}" if e.page else "")) if e else "—",
            "Confidence": f.confidence, "Review": f.human_review_status.value.replace("_", " ").title(),
            "Agent": f.agent.replace("OT-", ""), "Domain": DOMAIN_LABEL.get(f.domain or "", f.domain or "—"),
            "Issue group": f.issue_key or "—", "_id": f.finding_id})
    return pd.DataFrame(rows)


OUT = {"VERIFIED_COMPLIANT": "● Compliant", "VERIFIED_NON_COMPLIANT": "● Non-compliant",
       "EVIDENCE_INSUFFICIENT": "● Evidence gap", "CONFLICTING_EVIDENCE": "● Conflicting"}
ASSUR = {"MACHINE_ASSESSED": "◇ Machine-assessed", "EVIDENCE_VERIFIED": "◆ Evidence-verified",
         "HUMAN_APPROVED": "✔ Human-approved", "HUMAN_OVERRIDDEN": "✎ Human-overridden",
         "HUMAN_REJECTED": "✕ Human-rejected"}

COLUMN_CONFIG = {
    "Confidence": st.column_config.ProgressColumn("Confidence", min_value=0, max_value=1, format="%.2f", width="small"),
    "Item": st.column_config.TextColumn("Item", width="medium"),
    "Req": st.column_config.TextColumn("Req", width="small"),
    "_id": None,
}


def style_frame(df: pd.DataFrame):
    tier_c = {"Critical": "#d64545", "High": "#6d5bd0", "Moderate": "#b7791f", "Assured": "#0f9f8f"}
    out_c = {OUT[k]: c for k, c in {"VERIFIED_COMPLIANT": "#0f9f8f", "VERIFIED_NON_COMPLIANT": "#d64545",
                                    "EVIDENCE_INSUFFICIENT": "#b7791f", "CONFLICTING_EVIDENCE": "#6d5bd0"}.items()}
    as_c = {ASSUR["MACHINE_ASSESSED"]: "#64748b", ASSUR["EVIDENCE_VERIFIED"]: "#0f766e",
            ASSUR["HUMAN_APPROVED"]: "#0b1f3a", ASSUR["HUMAN_OVERRIDDEN"]: "#b45309", ASSUR["HUMAN_REJECTED"]: "#b91c1c"}
    sty = df.style
    if "Tier" in df:
        sty = sty.map(lambda v: f"color:{tier_c.get(v, '#334155')};font-weight:700", subset=["Tier"])
    if "Outcome" in df:
        sty = sty.map(lambda v: f"color:{out_c.get(v, '#334155')};font-weight:600", subset=["Outcome"])
    if "Assurance" in df:
        sty = sty.map(lambda v: f"color:{as_c.get(v, '#334155')};font-weight:600", subset=["Assurance"])
    return sty


def selectable_table(df: pd.DataFrame, key: str, height: int = 380, columns: Optional[list[str]] = None):
    """Interactive table; returns the selected finding id (row click) or None."""
    if df.empty:
        return None
    view = df[columns + ["_id"]] if columns else df
    ev = st.dataframe(style_frame(view), key=key, hide_index=True, width="stretch", height=height,
                      column_config=COLUMN_CONFIG, on_select="rerun", selection_mode="single-row")
    rows = ev.selection.rows if ev and ev.selection else []
    return view.iloc[rows[0]]["_id"] if rows else None


# ------------------------------------------------------------------------- executive insight
def insights(st_: dict) -> list[tuple[str, str, str]]:
    """Plain-language risk statements composed deterministically from findings (no LLM)."""
    fs: list[Finding] = st_["findings"]
    summ = st_["job"]["summary"]
    out: list[tuple[str, str, str]] = []
    vendors = summ.get("vendors", {})
    if vendors:
        best = max(vendors.items(), key=lambda kv: kv[1]["readiness_pct"])
        worst = max(vendors.items(), key=lambda kv: kv[1]["critical_issues"])
        out.append(("#0d9488", f"{best[0]} shows the strongest documentary readiness",
                    f"{best[1]['readiness_pct']}% of assessed items are verified compliant from submitted documents, "
                    f"with {best[1]['critical_issues']} critical or conflicting item(s) still to resolve. This is not an "
                    "award recommendation."))
        if worst[1]["critical_issues"]:
            nc = [f for f in fs if f.vendor_id == worst[0] and f.classification == C.VERIFIED_NON_COMPLIANT
                  and f.agent != "OT-ORCHESTRATOR"]
            eg = ", ".join(sorted({f.title for f in nc})[:4])
            out.append(("#d64545", f"{worst[0]} carries the largest deviation load",
                        f"{worst[1]['critical_issues']} non-compliant or conflicting items" +
                        (f", including {eg}." if eg else ".")))
    infra = {f.issue_key for f in fs if f.root_cause_party == "infrastructure" and f.classification != C.VERIFIED_COMPLIANT}
    if infra:
        items = sorted({f.title for f in fs if f.issue_key in infra})
        out.append(("#6d5bd0", f"{len(infra)} infrastructure issue(s) affect every vendor",
                    f"These sit in the medical gas or electrical packages, not in the equipment offers: "
                    f"{', '.join(items[:4])}. Resolve them with the infrastructure contractors before award."))
    hidden = [f for f in fs if f.finding_type == FindingType.HIDDEN_EXCLUSION and f.classification != C.VERIFIED_COMPLIANT]
    if hidden:
        vs = Counter(f.vendor_id for f in hidden)
        out.append(("#d99a2b", f"{len(hidden)} exclusion(s) hidden in terms and notes",
                    "Quoted prices are not like-for-like until clarified: " +
                    ", ".join(f"{v} ({n})" for v, n in vs.most_common()) + "."))
    xc = [f for f in fs if f.finding_type == FindingType.CROSS_AGENT_CONFLICT]
    if xc:
        out.append(("#6d5bd0", f"{len(xc)} technical-versus-commercial contradiction(s)",
                    "; ".join(f"{f.vendor_id}: {f.title.replace('Cross-document conflict: ', '')}" for f in xc[:3]) + "."))
    pending = sum(1 for f in fs if f.human_review_status == ReviewStatus.PENDING)
    if pending:
        out.append(("#2563eb", f"{pending} finding(s) await expert review",
                    "Every non-compliant, conflicting, low-confidence or engineering-relevant finding is held for a "
                    "qualified reviewer. Machine output is decision support, not a decision."))
    return out
