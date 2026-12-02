"""Risk & Governance: risk register, agent activity & audit trail, human review centre, validation status."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

from otready.models import Classification, ReviewStatus

from ..ui import components as U
from ..ui import data as D
from ..ui import theme as T
from .common import need_project, need_state, show_evidence

C = Classification
ROOT = Path(__file__).resolve().parents[2]


# =============================================================================== RISK REGISTER
def risk_register():
    p = need_project()
    s = need_state()
    U.page_header("Risk & Governance", "Risk Register",
                  "Every non-compliance, conflict and evidence gap, prioritised by severity and grouped by root issue",
                  U.env_chips(p))
    fs = [f for f in s["findings"] if f.classification != C.VERIFIED_COMPLIANT]
    tiers = Counter(D.tier(f) for f in fs)
    issues = {}
    for f in fs:
        issues.setdefault(f.issue_key, []).append(f)
    itiers = Counter(min((D.tier(x) for x in v), key=D.TIER_RANK.get) for v in issues.values())
    U.kpis([("Critical", itiers.get("Critical", 0), f"{tiers.get('Critical', 0)} findings · non-compliant", T.TIER["Critical"]),
            ("High", itiers.get("High", 0), f"{tiers.get('High', 0)} findings · conflicting", T.TIER["High"]),
            ("Moderate", itiers.get("Moderate", 0), f"{tiers.get('Moderate', 0)} findings · evidence gaps", T.TIER["Moderate"]),
            ("Unique open issues", len(issues), f"from {len(fs)} findings", "#0b1f3a"),
            ("Engineering review", sum(f.requires_engineering_review for f in fs), "qualified engineer needed", T.BLUE)])
    with U.card("risk_filters"):
        c1, c2 = st.columns([1, 2.2])
        tsel = c1.pills("Severity", ["Critical", "High", "Moderate"], selection_mode="multi",
                        default=["Critical", "High", "Moderate"], key="rk_t")
        vendors = sorted({f.vendor_id or "—" for f in fs})
        vsel = c2.pills("Vendor", vendors, selection_mode="multi", default=vendors, key="rk_v")
        domains = sorted({D.DOMAIN_LABEL.get(f.domain or "", "Other") for f in fs})
        c3, c4 = st.columns([2.2, 1])
        dsel = c3.multiselect("Domain", domains, default=domains, key="rk_d")
        q = c4.text_input("Search", placeholder="item, ID, text…", key="rk_q")
        c5, c6, c7 = st.columns([1, 1, 2])
        grouped = c5.toggle("Group by underlying issue", value=True, key="rk_g",
                            help="One row per root issue (e.g. an infrastructure defect affecting every vendor). "
                                 "All underlying findings remain available.")
        pend = c6.toggle("Pending review only", key="rk_p")
    out = [f for f in fs if D.tier(f) in (tsel or []) and (f.vendor_id or "—") in (vsel or [])
           and D.DOMAIN_LABEL.get(f.domain or "", "Other") in dsel
           and (not pend or f.human_review_status == ReviewStatus.PENDING)
           and (not q or q.lower() in f"{f.requirement_id} {f.title} {f.observed_value} {f.reasoning}".lower())]
    out.sort(key=lambda f: (D.TIER_RANK[D.tier(f)], -int(f.requires_engineering_review), f.vendor_id or "",
                            f.requirement_id))
    df = D.findings_frame(out)
    if grouped and not df.empty:
        n = df.groupby("Issue group")["_id"].transform("count")
        vend = df.groupby("Issue group")["Vendor"].transform(lambda x: ", ".join(sorted(set(x))))
        df = df.assign(Findings=n, Vendors=vend).drop_duplicates("Issue group")
        cols = ["Tier", "Outcome", "Vendors", "Item", "Observed", "Findings", "Assurance"]
    else:
        cols = ["Tier", "Outcome", "Vendor", "Req", "Item", "Observed", "Source", "Confidence", "Assurance"]
    st.caption(f"{len(df)} row(s) · sorted by severity, then engineering relevance")
    left, right = st.columns([1.3, 1], gap="medium")
    with left:
        if df.empty:
            U.empty_state("✓", "Nothing matches these filters")
            fid = None
        else:
            fid = D.selectable_table(df, "risk_table", 600, cols)
            exp = D.findings_frame(out).drop(columns=["_id"])
            st.download_button("Export register (CSV)", U.csv_safe(exp).to_csv(index=False).encode(),
                               "ot_ready_risk_register.csv", "text/csv", icon=":material/download:")
    with right:
        if fid and grouped:
            key = next(f.issue_key for f in out if f.finding_id == fid)
            sib = [f for f in out if f.issue_key == key]
            if len(sib) > 1:
                fid = st.selectbox("Finding in this issue group", [f.finding_id for f in sib],
                                   format_func=lambda i: next(f"{f.vendor_id} · {f.agent} · {f.requirement_id}"
                                                              for f in sib if f.finding_id == i))
        show_evidence(fid, s)


# =============================================================================== ACTIVITY
LABEL = {"job.started": "Assessment started", "job.completed": "Assessment completed", "agent.started": "Agent started",
         "agent.finished": "Agent finished", "documents.ingested": "Documents ingested and hashed",
         "finding.reviewed": "Human review decision", "reviews.carried_forward": "Reviews carried forward",
         "document.added": "Document added", "document.removed": "Document removed",
         "project.created": "Workspace created", "project.config_updated": "Workspace configuration updated",
         "finding.clarification_requested": "Clarification requested", "finding.escalated": "Finding escalated",
         "job.failed": "Assessment failed"}


def activity():
    p = need_project()
    U.page_header("Risk & Governance", "Agent Activity & Audit Trail",
                  "Job state for every assessment and a tamper-evident, hash-chained record of every action",
                  U.env_chips(p))
    jobs = D.db().list_jobs(p["id"])
    ok, broken = D.db().verify_audit_chain()
    if not jobs:
        U.empty_state("◷", "No assessments yet", "Run an assessment from the sidebar.")
        return
    j0 = jobs[0]
    U.kpis([("Assessments run", len(jobs), f"latest {j0['status']}", T.TEAL),
            ("Findings (latest)", j0["summary"].get("findings_total", "—"),
             f"{j0['summary'].get('unique_open_issues', '—')} unique open issues", T.BLUE),
            ("Audit chain", "Intact" if ok else "BROKEN", "every hash recomputed now" if ok else f"at entry {broken}",
             T.TEAL if ok else "#d64545"),
            ("Audit entries", len(D.db().audit_entries(limit=100000)), "workspace-wide", T.SLATE)])
    jid = st.selectbox("Assessment", [j["id"] for j in jobs],
                       format_func=lambda i: next(f"{j['id']} · {j['status']} · {j['created_at'][:16].replace('T', ' ')}"
                                                  for j in jobs if j["id"] == i))
    j = next(x for x in jobs if x["id"] == jid)
    with U.card("pipeline", "Agent pipeline", "OT-ORCHESTRATOR coordinates three independent specialist agents"):
        U.stepper(j["steps"])
        rows = [{"Step": x.get("step"), "Status": x.get("status"), "Findings": x.get("findings", ""),
                 "Warnings": x.get("warnings", ""), "Detail": ", ".join(f"{k}={v}" for k, v in x.items()
                                                                       if k not in ("step", "status", "at", "findings",
                                                                                    "warnings") and v not in ([], None)),
                 "At": (x.get("at") or "")[11:19]} for x in j["steps"]]
        st.dataframe(pd.DataFrame(rows).astype(str), hide_index=True, width="stretch")
    a, b = st.columns([1, 1.3], gap="medium")
    with a:
        with U.card("val", "Validation", "Orchestrator checks on this assessment"):
            issues = D.db().get_artifact(jid, "validation_issues") or []
            if issues:
                for i in issues:
                    U.md(f'<div class="notice" style="margin-bottom:6px">{U.esc(i)}</div>')
            else:
                U.md('<div class="notice info">No validation issues: every cited excerpt was re-located verbatim in its '
                     'source document.</div>')
            warns = j["summary"].get("warnings", [])
            if warns:
                with st.expander(f"Agent warnings ({len(warns)})"):
                    for w in warns:
                        st.text(f"• {w}")
        st.write("")
        with U.card("tl", "Timeline", "Most recent first"):
            entries = D.db().audit_entries(jid, limit=40)
            U.timeline([(f"{LABEL.get(e['action'], e['action'])} · {e['actor'].replace('human:', 'reviewer ')}",
                         e["ts"][:19].replace("T", " ") + " UTC") for e in entries[:14]])
    with b, U.card("audit", "Audit log", "Each entry's hash covers its content and the previous hash"):
        entries = D.db().audit_entries(None, limit=400)
        actors = sorted({e["actor"] for e in entries})
        asel = st.multiselect("Actor", actors, default=actors, key="au_a")
        df = pd.DataFrame([{"#": e["id"], "Time (UTC)": e["ts"][:19].replace("T", " "), "Actor": e["actor"],
                            "Action": LABEL.get(e["action"], e["action"]), "Details": e["details_json"][:240],
                            "Hash": e["hash"][:14] + "…", "Prev": (e["prev_hash"] or "")[:10] + "…"}
                           for e in entries if e["actor"] in asel])
        st.dataframe(df, hide_index=True, width="stretch", height=640)


# =============================================================================== REVIEW CENTRE
DECISIONS = {"Approve": "APPROVED", "Reject": "REJECTED", "Override": "OVERRIDDEN",
             "Request clarification": "clarification", "Escalate": "escalate"}


def review_centre():
    p = need_project()
    s = need_state()
    U.page_header("Risk & Governance", "Human Review Centre",
                  "Qualified reviewers confirm, reject or override machine findings. Every decision is audited.",
                  U.env_chips(p))
    fs = s["findings"]
    pending = [f for f in fs if f.human_review_status == ReviewStatus.PENDING]
    done = [f for f in fs if f.human_review_status in (ReviewStatus.APPROVED, ReviewStatus.REJECTED,
                                                       ReviewStatus.OVERRIDDEN)]
    U.kpis([("Awaiting review", len(pending), "escalated by policy", T.BLUE),
            ("Decided", len(done), f"{sum(bool(f.review_carried_from) for f in done)} carried from earlier runs", "#0b1f3a"),
            ("Engineering review", sum(f.requires_engineering_review for f in pending), "in the queue",
             T.OUTCOME["EVIDENCE_INSUFFICIENT"]),
            ("Critical in queue", sum(D.tier(f) == "Critical" for f in pending), "non-compliant",
             T.TIER["Critical"])])
    U.notice("Reviewer identity is typed, not authenticated, and there is no role separation yet (open audit items "
             "S-01, S-02, H-05). Use this workflow for evaluation only.")
    st.write("")
    tab_q, tab_d = st.tabs([f"Queue ({len(pending)})", f"Decisions ({len(done)})"])
    with tab_q:
        if not pending:
            U.empty_state("✓", "Queue is clear", "No findings await review.")
        else:
            c1, c2 = st.columns([1, 2])
            tsel = c1.pills("Severity", ["Critical", "High", "Moderate", "Assured"], selection_mode="multi",
                            default=["Critical", "High", "Moderate", "Assured"], key="rv_t")
            vs = sorted({f.vendor_id or "—" for f in pending})
            vsel = c2.pills("Vendor", vs, selection_mode="multi", default=vs, key="rv_v")
            q = [f for f in pending if D.tier(f) in (tsel or []) and (f.vendor_id or "—") in (vsel or [])]
            q.sort(key=lambda f: (D.TIER_RANK[D.tier(f)], f.vendor_id or "", f.requirement_id))
            left, mid = st.columns([1, 1.35], gap="medium")
            with left:
                fid = D.selectable_table(D.findings_frame(q), "rv_table", 640, ["Tier", "Vendor", "Req", "Item"])
                fid = fid or (q[0].finding_id if q else None)
            with mid:
                show_evidence(fid, s)
                if fid:
                    _decision_form(next(f for f in q if f.finding_id == fid), s)
    with tab_d:
        if done:
            fid = D.selectable_table(D.findings_frame(done), "rv_done", 380,
                                     ["Outcome", "Assurance", "Vendor", "Req", "Item", "Review"])
            if fid:
                show_evidence(fid, s)
        else:
            U.empty_state("☐", "No decisions yet")


def _decision_form(f, s):
    with U.card("decide", "Reviewer decision", "Recorded in the hash-chained audit trail with your rationale"):
        reviewer = st.text_input("Reviewer name and role", value=st.session_state.get("reviewer", ""),
                                 placeholder="e.g. Dr A. Sharma, Biomedical Engineering", key=f"rvn_{f.finding_id}")
        action = st.segmented_control("Action", list(DECISIONS), default="Approve", key=f"rva_{f.finding_id}")
        override = None
        if action == "Override":
            override = st.selectbox("Correct classification", [c.value for c in C if c != f.classification],
                                    index=None, placeholder="Choose the classification the evidence supports…",
                                    format_func=lambda x: T.OUTCOME_LABEL[x], key=f"rvo_{f.finding_id}")
        note = st.text_area("Rationale (required)", key=f"rvr_{f.finding_id}", height=80,
                            placeholder="What evidence supports this decision?")
        if st.button("Submit decision…", type="primary", width="stretch", key=f"rvs_{f.finding_id}"):
            if not reviewer.strip():
                st.error("Enter the reviewer's name and role.")
            elif not note.strip():
                st.error("A rationale is required for every decision.")
            elif action == "Override" and not override:
                st.error("Choose the corrected classification explicitly — there is no default for overrides.")
            else:
                st.session_state["reviewer"] = reviewer.strip()
                _confirm(f.finding_id, f.title, f.vendor_id, action, override, reviewer.strip(), note.strip(),
                         s["job"]["id"])


@st.dialog("Confirm reviewer decision")
def _confirm(fid, title, vendor, action, override, reviewer, note, job_id):
    what = {"Approve": "agree with the machine finding", "Reject": "mark the machine finding as wrong",
            "Override": f"replace the classification with “{T.OUTCOME_LABEL.get(override or '', '')}”",
            "Request clarification": "record that vendor clarification is required (finding stays pending)",
            "Escalate": "escalate to a senior reviewer (finding stays pending)"}[action]
    st.markdown(f"You are about to **{what}** for:\n\n**{title}** · {vendor or '—'}")
    if action == "Override":
        st.warning("Overrides change the classification shown everywhere, including the report. The machine "
                   "classification is preserved and the override is audited.")
    st.caption(f"Reviewer: {reviewer} · Rationale: {note}")
    st.caption("This is written to the audit trail and cannot be edited.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", width="stretch"):
        st.rerun()
    if c2.button("Confirm", type="primary", width="stretch"):
        code = DECISIONS[action]
        if code in ("clarification", "escalate"):
            act = "finding.clarification_requested" if code == "clarification" else "finding.escalated"
            D.db().audit(job_id, f"human:{reviewer}", act, {"finding_id": fid, "note": note})
        else:
            D.db().set_review(fid, ReviewStatus(code), reviewer, note, override)
        st.toast("Decision recorded", icon=":material/check:")
        st.rerun()


# =============================================================================== VALIDATION & LIMITATIONS
OPEN_ITEMS = [
    ("S-01", "Critical", "No authentication on dashboard or API", "Open — required before any networked use"),
    ("S-02", "High", "No role-based access or separation of duties", "Open"),
    ("H-05", "High", "Reviewer identity is free text; no four-eyes rule", "Open — depends on S-01/S-02"),
    ("H-06", "High", "Confident ‘compliant’ findings are not sampled for human review", "Open"),
    ("S-09", "High", "Audit chain not anchored externally; findings not chained", "Open"),
    ("P1-1", "High", "No independent, held-out validation on real (redacted) tenders", "Open — required for any accuracy claim"),
    ("S-10", "Medium", "No encryption at rest or retention policy", "Open"),
    ("S-12", "Medium", "Gemini assistance not yet tested against the live API", "Open — keep disabled"),
    ("A-12", "Medium", "European thousands separators (e.g. ‘1.500 mL’) misread", "Open — tracked by test"),
    ("R-03/R-04", "Medium", "Per-gas pressures, supply frequency, inrush and diversity not modelled", "Open"),
    ("A-10b", "Medium", "Exclusions are not qualifier-aware (conservatively flagged as conflicting)", "Open"),
    ("CLIN-1", "Decision", "Partial-scope policy (insufficient vs non-compliant) awaits clinical sign-off", "Open"),
]


def validation_status():
    p = D.project()
    U.page_header("Risk & Governance", "Validation & Limitations",
                  "What this build is, what it is not, and what remains open from the independent audit",
                  U.env_chips(p))
    U.md('<div class="hero" style="padding:20px 26px"><div class="eyebrow">Deployment status</div>'
         '<h1 style="font-size:1.45rem">Evaluation build — not approved for institutional deployment</h1>'
         '<div class="sub">OT-READY AI is procurement and engineering decision support. It does not make clinical '
         'decisions or certify equipment safety. “Verified” means verified against the documents submitted. '
         'Findings require confirmation by qualified procurement, biomedical and engineering staff.</div></div>')
    a, b = st.columns([1, 1.2], gap="medium")
    with a, U.card("assur", "Assurance levels", "Shown on every finding throughout the platform"):
        expl = {"MACHINE_ASSESSED": "Deterministic rule output whose citations have not all been re-verified "
                                    "(e.g. a dependency with no document statement).",
                "EVIDENCE_VERIFIED": "Every cited excerpt was independently re-located verbatim in its source "
                                     "document. Still a machine judgement.",
                "HUMAN_APPROVED": "A named reviewer agreed with the finding.",
                "HUMAN_OVERRIDDEN": "A named reviewer replaced the machine classification; the original is preserved.",
                "HUMAN_REJECTED": "A named reviewer judged the finding wrong."}
        U.md("".join(f'<div style="display:flex;gap:12px;align-items:flex-start;margin:8px 0">'
                     f'<div style="min-width:150px">{U.assurance_badge(k)}</div>'
                     f'<div style="font-size:.84rem;color:#334155">{U.esc(v)}</div></div>' for k, v in expl.items()))
    with b, U.card("open", "Open audit items", "From docs/AUDIT_REPORT.md — must be resolved before institutional use"):
        sev = {"Critical": "red", "High": "amber", "Medium": "", "Decision": "navy"}
        U.md('<table class="mx"><tr><th>ID</th><th>Severity</th><th>Item</th><th>Status</th></tr>' + "".join(
            f'<tr><td class="mono">{U.esc(i)}</td><td><span class="tag {sev.get(s_, "")}">{U.esc(s_)}</span></td>'
            f'<td>{U.esc(t)}</td><td style="color:#64748b">{U.esc(st_)}</td></tr>' for i, s_, t, st_ in OPEN_ITEMS)
            + "</table>")
    st.write("")
    with U.card("evalm", "Measured evaluation (Illustrative Dataset)",
                "From scripts/run_evaluation.py. Small, constructed datasets written by the development team; the "
                "‘blind’ set has since been examined during the audit. Not evidence of performance on real tenders."):
        rows = []
        for label, path in [("Original build", ROOT / "reports/baseline_v0.1.0/evaluation_results.json"),
                            ("After audit remediation", ROOT / "reports/after_audit/evaluation_results.json")]:
            if path.exists():
                r = json.loads(path.read_text())
                for ds in ("blind", "dev"):
                    c = r[ds]["classification"]
                    rows.append({"Build": label, "Dataset": {"blind": "Held-out (now examined)",
                                                             "dev": "Development"}[ds],
                                 "Items": c["n"], "Correct": c["correct"], "Accuracy": c["accuracy"],
                                 "Missing evidence called compliant":
                                     len(r[ds]["safety_invariants"]["missing_evidence_called_compliant"]),
                                 "Compliant precision": c["per_class"]["VERIFIED_COMPLIANT"]["precision"]})
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                         column_config={"Accuracy": st.column_config.ProgressColumn(min_value=0, max_value=1,
                                                                                     format="%.3f")})
        else:
            U.empty_state("∅", "No evaluation results found")
