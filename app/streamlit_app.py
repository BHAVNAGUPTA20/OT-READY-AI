"""OT-READY AI — enterprise dashboard.   Run:  streamlit run app/streamlit_app.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import html

import altair as alt
import pandas as pd
import streamlit as st

from otready import DISCLAIMER, __version__, services
from otready.config import get_settings
from otready.domain.lexicon import available_packs, load_pack
from otready.ingestion.parsers import parse_document
from otready.models import CLASS_LABELS, Classification, DocRole, DocumentInput, FindingType, ReviewStatus
from otready.reporting import report

st.set_page_config(page_title="OT-READY AI", page_icon="🏥", layout="wide", initial_sidebar_state="expanded")

C = Classification
COLORS = {C.VERIFIED_COMPLIANT.value: "#1f9d6b", C.VERIFIED_NON_COMPLIANT.value: "#d64545",
          C.EVIDENCE_INSUFFICIENT.value: "#e0a030", C.CONFLICTING_EVIDENCE.value: "#7b4fd6"}
SHORT = {C.VERIFIED_COMPLIANT.value: "Compliant", C.VERIFIED_NON_COMPLIANT.value: "Non-compliant",
         C.EVIDENCE_INSUFFICIENT.value: "Insufficient", C.CONFLICTING_EVIDENCE.value: "Conflicting"}
ICON = {C.VERIFIED_COMPLIANT.value: "✅", C.VERIFIED_NON_COMPLIANT.value: "❌",
        C.EVIDENCE_INSUFFICIENT.value: "⚠️", C.CONFLICTING_EVIDENCE.value: "🔀"}

st.markdown("""
<style>
:root { --navy:#0d1b2a; --ink:#1b263b; --accent:#2a9d8f; --muted:#6b7a8f; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0d1b2a 0%,#1b263b 100%); }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *, [data-testid="stSidebar"] label,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] *, [data-testid="stSidebar"] h2 { color:#e6edf5 !important; }
[data-testid="stSidebar"] .stButton button { background:#2a9d8f; border:0; color:white !important; font-weight:600; }
.block-container { padding-top: 1.6rem; max-width: 1500px; }
h1, h2, h3 { color: var(--ink); letter-spacing:-0.01em; }
.ot-hero { background: linear-gradient(120deg,#0d1b2a,#24476b); color:#fff; padding:18px 24px; border-radius:14px;
           margin-bottom:14px; }
.ot-hero h1 { color:#fff; margin:0; font-size:1.55rem; } .ot-hero p { margin:2px 0 0 0; color:#c9d6e3; }
.kpi { background:#fff; border:1px solid #e6ebf1; border-radius:12px; padding:14px 16px; box-shadow:0 1px 3px rgba(13,27,42,.06); }
.kpi .v { font-size:1.7rem; font-weight:700; color:var(--ink); } .kpi .l { color:var(--muted); font-size:.82rem; text-transform:uppercase; letter-spacing:.04em; }
.pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:.75rem; font-weight:600; color:white; }
.synthetic { background:#fff4e5; border:1px solid #f0c27b; color:#7a4b00; padding:8px 12px; border-radius:8px; font-size:.85rem; }
.evidence { background:#f6f8fb; border-left:4px solid #2a9d8f; padding:8px 12px; border-radius:6px; font-family:ui-monospace,monospace; font-size:.83rem; }
</style>""", unsafe_allow_html=True)

PAGES = ["Executive dashboard", "Project management", "Document upload", "Requirement extraction",
         "Vendor comparison", "Technical compliance", "Medical gas interface", "Electrical interface",
         "Risk & missing evidence", "Agent execution history", "Human review queue", "Procurement report"]


# ============================================================================ helpers
@st.cache_resource
def _db():
    return services.get_db()


def db():
    return _db()


def kpi(col, label, value):
    col.markdown(f'<div class="kpi"><div class="l">{esc(label)}</div><div class="v">{esc(value)}</div></div>',
                 unsafe_allow_html=True)


def pill(cls: str) -> str:
    return f'<span class="pill" style="background:{COLORS[cls]}">{SHORT[cls]}</span>'


def esc(x) -> str:
    """Audit fix S-06: document/vendor/user text must never be rendered as raw HTML (stored XSS)."""
    return html.escape(str(x if x is not None else ""))


def hero(title, subtitle):
    st.markdown(f'<div class="ot-hero"><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>', unsafe_allow_html=True)


def csv_safe(df: pd.DataFrame) -> pd.DataFrame:
    """Audit fix S-08: neutralise spreadsheet formula injection in exported CSV."""
    return df.map(lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v)


def state():
    pid = st.session_state.get("project_id")
    return services.latest_state(db(), pid) if pid else None


def need_analysis():
    s = state()
    if not s:
        st.info("No analysis yet for this project. Use **Run analysis** in the sidebar.")
        st.stop()
    return s


def need_project():
    if not st.session_state.get("project_id"):
        st.info("Create or select a project first (Project management), or load the PROJECT ORION demo.")
        st.stop()
    return db().get_project(st.session_state["project_id"])


def findings_df(findings) -> pd.DataFrame:
    df = pd.DataFrame(services.findings_table(findings))
    if not df.empty:
        df.insert(0, "", df["Classification"].map(ICON))
    return df


def evidence_panel(f):
    st.markdown(f"**{esc(f.title)}** — {pill(f.classification.value)} &nbsp; confidence **{f.confidence:.2f}** "
                f"&nbsp; review: `{f.human_review_status.value}` &nbsp; assurance: `{f.assurance_level.value}`",
                unsafe_allow_html=True)
    if f.machine_classification and f.machine_classification != f.classification:
        st.caption(f"Machine classification was {f.machine_classification.value}; changed by human review.")
    c1, c2 = st.columns(2)
    c1.text(f"Expected: {f.expected_value or '—'}")
    c2.text(f"Observed: {f.observed_value or '—'}")
    st.text(f"Reasoning: {f.reasoning}")
    if f.escalation_reason:
        st.caption(f"Escalation: {f.escalation_reason}")
    for e in f.evidence:
        loc = ", ".join(x for x in [f"p.{e.page}" if e.page else None, f"§ {e.section}" if e.section else None] if x)
        badge = "✔ verified verbatim" if e.verified else "✖ NOT verified"
        st.markdown(f'<div class="evidence"><b>{esc(e.filename)}</b> · {esc(loc or "—")} · {badge}<br>'
                    f'{esc(e.excerpt)}</div>', unsafe_allow_html=True)


def class_filter(key: str):
    opts = [c.value for c in C]
    return st.multiselect("Classification", opts, default=opts, format_func=lambda x: SHORT[x], key=key)


# ============================================================================ sidebar
with st.sidebar:
    st.markdown("## 🏥 OT-READY AI")
    st.caption("Operating Theatre Intelligence & Procurement Assurance")
    projects = db().list_projects()
    if not projects:
        if st.button("Load PROJECT ORION demo", width="stretch"):
            with st.spinner("Generating synthetic project documents…"):
                st.session_state["project_id"] = services.load_demo_project(db())
            st.rerun()
    else:
        ids = [p["id"] for p in projects]
        cur = st.session_state.get("project_id")
        idx = ids.index(cur) if cur in ids else 0
        st.session_state["project_id"] = st.selectbox(
            "Project", ids, index=idx, format_func=lambda i: next(p["name"] for p in projects if p["id"] == i))
    page = st.radio("Navigate", PAGES, label_visibility="collapsed")
    s = get_settings()
    use_llm = st.toggle("Gemini assistance", value=s.use_llm and s.llm_available, disabled=not s.llm_available,
                        help="Gemini reads text the deterministic parser cannot. Compliance is always decided by "
                             "deterministic rules." + ("" if s.llm_available else " Set GEMINI_API_KEY to enable."))
    if st.session_state.get("project_id"):
        if st.button("▶ Run analysis", width="stretch"):
            with st.spinner("Agents running: OT-SPEC → OT-BID → OT-INTERFACE → validation…"):
                r = services.run_project(db(), st.session_state["project_id"], use_llm)
            st.success(f"Job {r.job_id}: {r.status} · {len(r.findings)} findings")
    st.divider()
    st.caption(f"v{__version__} · LLM: {'configured' if s.llm_available else 'not configured (deterministic)'}")
    st.caption(DISCLAIMER)


# ============================================================================ pages
def page_dashboard():
    proj = need_project()
    hero("Executive dashboard", f"{proj['name']} — from procurement specifications to evidence-backed "
                                "operating theatre readiness")
    if proj.get("is_synthetic"):
        st.markdown('<div class="synthetic">⚠ SYNTHETIC DEMONSTRATION PROJECT — vendors, models, prices and '
                    'requirement values are fictitious.</div>', unsafe_allow_html=True)
        st.write("")
    s = need_analysis()
    summ = s["job"]["summary"]
    bc = summ["by_classification"]
    cols = st.columns(6)
    kpi(cols[0], "Requirements", f"{summ['requirements_parsed']}/{summ['requirements_total']}")
    kpi(cols[1], "Findings", summ["findings_total"])
    kpi(cols[2], "Non-compliant", bc[C.VERIFIED_NON_COMPLIANT.value])
    kpi(cols[3], "Missing evidence", bc[C.EVIDENCE_INSUFFICIENT.value])
    kpi(cols[4], "Conflicts", bc[C.CONFLICTING_EVIDENCE.value])
    kpi(cols[5], "Pending review", sum(1 for f in s["findings"] if f.human_review_status == ReviewStatus.PENDING))
    st.write("")
    left, right = st.columns([3, 2])
    rows = []
    for v, d in summ["vendors"].items():
        for c in C:
            rows.append({"Vendor": v, "Outcome": SHORT[c.value], "Count": d[c.value], "cls": c.value})
    df = pd.DataFrame(rows)
    with left:
        st.subheader("Vendor readiness profile")
        chart = alt.Chart(df).mark_bar().encode(
            y=alt.Y("Vendor:N", title=None), x=alt.X("Count:Q", stack="normalize", title="Share of assessed items"),
            color=alt.Color("Outcome:N", scale=alt.Scale(domain=[SHORT[c.value] for c in C],
                                                         range=[COLORS[c.value] for c in C]),
                            legend=alt.Legend(orient="bottom")),
            tooltip=["Vendor", "Outcome", "Count"]).properties(height=60 * max(1, len(summ["vendors"])) + 40)
        st.altair_chart(chart, width="stretch")
    with right:
        st.subheader("Vendor scorecard")
        sc = pd.DataFrame([{"Vendor": v, "Readiness %": d["readiness_pct"], "Critical": d["critical_issues"],
                            "Pending review": d["pending_review"],
                            "Quoted total": f"{d['currency'] or ''} {d['total_price']:,.0f}" if d["total_price"] else "not stated",
                            "Like-for-like price": {True: "Yes", False: "No", None: "—"}[d["price_comparable"]]}
                           for v, d in summ["vendors"].items()])
        st.dataframe(sc, hide_index=True, width="stretch")
        st.caption("Readiness % = items verified compliant from documents ÷ items assessed. Not an award recommendation.")
    st.subheader("Top critical issues")
    crit = [f for f in s["findings"] if f.classification in (C.VERIFIED_NON_COMPLIANT, C.CONFLICTING_EVIDENCE)]
    if crit:
        st.dataframe(findings_df(crit)[["", "Vendor ID", "Requirement ID", "Item", "Expected", "Observed",
                                        "Source document", "Page/Section", "Agent"]],
                     hide_index=True, width="stretch", height=320)
    else:
        st.success("No non-compliant or conflicting findings.")


def page_projects():
    hero("Project management", "Create projects, set the theatre equipment configuration and domain pack")
    c1, c2 = st.columns([2, 3])
    with c1:
        st.subheader("New project")
        with st.form("new_project"):
            name = st.text_input("Project name")
            desc = st.text_area("Description", height=80)
            pack = st.selectbox("Domain pack", available_packs(), index=available_packs().index("ot_healthcare"))
            st.caption("Equipment per operating theatre (used for interface checks)")
            a, b, c = st.columns(3)
            aw = a.number_input("Anaesthesia workstations", 0, 4, 1)
            vt = b.number_input("Ventilators", 0, 4, 1)
            pm = c.number_input("Patient monitors", 0, 6, 1)
            if st.form_submit_button("Create project", type="primary") and name.strip():
                pid = db().create_project(name.strip(), desc, config={
                    "room_config": {"AW": aw, "VT": vt, "PM": pm}, "domain_pack": pack})
                st.session_state["project_id"] = pid
                st.rerun()
        st.divider()
        if st.button("Load / refresh PROJECT ORION demo"):
            st.session_state["project_id"] = services.load_demo_project(db())
            st.rerun()
    with c2:
        st.subheader("Projects")
        ps = db().list_projects()
        if ps:
            st.dataframe(pd.DataFrame([{"ID": p["id"], "Name": p["name"], "Synthetic": bool(p["is_synthetic"]),
                                        "Room config": p["config"].get("room_config"),
                                        "Domain pack": p["config"].get("domain_pack", "ot_healthcare"),
                                        "Created": p["created_at"]} for p in ps]),
                         hide_index=True, width="stretch")
        pid = st.session_state.get("project_id")
        if pid:
            p = db().get_project(pid)
            st.text(f"Selected: {p['name']}\n{p['description'] or ''}")
            pack = load_pack(p["config"].get("domain_pack", "ot_healthcare"))
            st.caption(f"Domain pack: {pack.title} — {len(pack.parameters)} parameters in vocabulary")


def page_documents():
    proj = need_project()
    hero("Document upload", "Specifications, vendor submissions, quotations and infrastructure packages (PDF/DOCX)")
    with st.form("upload", clear_on_submit=True):
        files = st.file_uploader("Documents", type=["pdf", "docx", "txt", "md"], accept_multiple_files=True)
        c1, c2 = st.columns(2)
        role = c1.selectbox("Document role", [r.value for r in DocRole if r != DocRole.OTHER])
        vendor = c2.text_input("Vendor / contractor ID", help="Required for submissions, e.g. VENDOR-ALPHA")
        if st.form_submit_button("Upload", type="primary") and files:
            if role != DocRole.SPECIFICATION.value and not vendor.strip():
                st.error("A vendor/contractor ID is required for submissions.")
            else:
                for f in files:
                    services.save_upload(db(), proj["id"], f.name, f.getvalue(), role, vendor.strip() or None)
                st.success(f"Uploaded {len(files)} file(s). Run the analysis to include them.")
    docs = db().list_documents(proj["id"])
    st.subheader(f"Project documents ({len(docs)})")
    if docs:
        st.dataframe(pd.DataFrame([{"Doc ID": d["id"], "File": d["filename"], "Role": d["role"],
                                    "Vendor": d["vendor_id"] or "—", "SHA-256": (d["sha256"] or "")[:16] + "…",
                                    "Uploaded": d["uploaded_at"]} for d in docs]),
                     hide_index=True, width="stretch")
        sel = st.selectbox("Preview parsed text", [d["id"] for d in docs],
                           format_func=lambda i: next(d["filename"] for d in docs if d["id"] == i))
        d = next(x for x in docs if x["id"] == sel)
        try:
            pd_ = parse_document(DocumentInput(doc_id=d["id"], role=d["role"], vendor_id=d["vendor_id"],
                                               path=d["path"], filename=d["filename"]))
            st.caption(f"{len(pd_.segments)} segments · {pd_.page_count or '—'} pages")
            st.dataframe(pd.DataFrame([{"#": s.index, "Page": s.page, "Section": s.section, "Text": s.text}
                                       for s in pd_.segments]), hide_index=True, width="stretch", height=360)
        except Exception as exc:
            st.error(f"Could not parse: {exc}")
        with st.expander("Remove a document"):
            rm = st.selectbox("Document", [d["id"] for d in docs], key="rm")
            if st.button("Remove"):
                db().remove_document(rm)
                st.rerun()


def page_requirements():
    need_project()
    hero("Requirement extraction", "Requirements read from the specification, each traceable to page and text")
    s = need_analysis()
    reqs = s["requirements"]
    parsed = [r for r in reqs if r.parse_status == "parsed"]
    c = st.columns(4)
    kpi(c[0], "Extracted", len(reqs))
    kpi(c[1], "Machine-readable", len(parsed))
    kpi(c[2], "Need human interpretation", len(reqs) - len(parsed))
    kpi(c[3], "Gemini-assisted", sum(r.extraction_method == "llm" for r in reqs))
    st.write("")
    df = pd.DataFrame([{"Status": "✅" if r.parse_status == "parsed" else "⚠️", "Requirement ID": r.requirement_id,
                        "Category": r.category, "Parameter": r.parameter_key, "Rule": r.expected_display,
                        "Text": r.text, "Page": r.source.page, "Section": r.source.section,
                        "Method": r.extraction_method, "Note": r.parse_note or ""} for r in reqs])
    st.dataframe(df, hide_index=True, width="stretch", height=520)
    st.caption("Unparsed requirements are never silently dropped: they appear in the review queue for manual "
               "assessment.")


def page_vendor_comparison():
    need_project()
    hero("Vendor comparison", "Commercial scope normalisation, hidden exclusions and missing accessories (OT-BID)")
    s = need_analysis()
    bids = s["bid_summaries"]
    if not bids:
        st.warning("No quotations analysed.")
        return
    cols = st.columns(len(bids))
    for col, b in zip(cols, bids):
        price = f"{b.currency or ''} {b.total_price:,.0f}" if b.total_price else "not stated"
        kpi(col, b.vendor_id, price)
        col.caption("✅ like-for-like" if b.price_comparable else f"⚠ {b.comparability_note}")
    st.write("")
    items = sorted({k for b in bids for k in list(b.scope) + list(b.accessories)},
                   key=lambda k: (k not in bids[0].scope, k))
    matrix = pd.DataFrame({b.vendor_id: [(b.scope | b.accessories).get(k, "—") for k in items] for b in bids},
                          index=items)

    def color(v):
        if v == "Included":
            return "background-color:#e3f6ee"
        if "Conflict" in v:
            return "background-color:#efe7fb"
        if "Excluded" in v or "not offered" in v:
            return "background-color:#fbe5e5"
        return "background-color:#fff4dc"

    st.subheader("Normalised scope & accessories matrix")
    st.dataframe(matrix.style.map(color), width="stretch")
    st.subheader("Exclusions found in quotations")
    for b in bids:
        with st.expander(f"{b.vendor_id} — {len(b.exclusions)} exclusion statement(s)"):
            for x in b.exclusions:
                st.markdown(f'<div class="evidence">{esc(x)}</div>', unsafe_allow_html=True)
            if b.line_items:
                st.dataframe(pd.DataFrame(b.line_items), hide_index=True, width="stretch")
    st.subheader("Evidence")
    fs = [f for f in s["findings"] if f.agent == "OT-BID"]
    df = findings_df(fs)
    st.dataframe(df[["", "Vendor ID", "Requirement ID", "Item", "Type", "Expected", "Observed", "Source document",
                     "Confidence", "Human review"]], hide_index=True, width="stretch", height=300)
    fid = st.selectbox("Inspect finding", [f.finding_id for f in fs],
                       format_func=lambda i: next(f"{f.vendor_id} · {f.requirement_id} · {f.title}" for f in fs if f.finding_id == i))
    evidence_panel(next(f for f in fs if f.finding_id == fid))


def page_compliance():
    need_project()
    hero("Technical compliance", "Requirement × vendor matrix with cited evidence (OT-SPEC, deterministic rules)")
    s = need_analysis()
    fs = [f for f in s["findings"] if f.agent == "OT-SPEC" and f.vendor_id]
    if not fs:
        st.warning("No technical findings.")
        return
    df = pd.DataFrame([{"Requirement": f.requirement_id, "Vendor": f.vendor_id.replace("VENDOR-", ""), "Item": f.title,
                        "Outcome": SHORT[f.classification.value], "cls": f.classification.value,
                        "Observed": f.observed_value, "Confidence": f.confidence} for f in fs])
    heat = alt.Chart(df).mark_rect(stroke="white", strokeWidth=2).encode(
        x=alt.X("Vendor:N", title=None, axis=alt.Axis(orient="top", labelAngle=0, labelOverlap=False)),
        y=alt.Y("Requirement:N", title=None, sort=None, axis=alt.Axis(labelOverlap=False)),
        color=alt.Color("Outcome:N", scale=alt.Scale(domain=[SHORT[c.value] for c in C],
                                                     range=[COLORS[c.value] for c in C]),
                        legend=alt.Legend(orient="bottom")),
        tooltip=["Requirement", "Item", "Vendor", "Outcome", "Observed", "Confidence"]
    ).properties(height=max(300, 22 * df["Requirement"].nunique()))
    c1, c2 = st.columns([2, 3])
    c1.altair_chart(heat, width="stretch")
    with c2:
        vendors = sorted({f.vendor_id for f in fs})
        v = st.selectbox("Vendor", vendors)
        sel = class_filter("comp_filter")
        vf = [f for f in fs if f.vendor_id == v and f.classification.value in sel]
        st.dataframe(findings_df(vf)[["", "Requirement ID", "Item", "Expected", "Observed", "Page/Section",
                                      "Confidence"]], hide_index=True, width="stretch", height=330)
        if vf:
            fid = st.selectbox("Evidence for", [f.finding_id for f in vf],
                               format_func=lambda i: next(f"{f.requirement_id} · {f.title}" for f in vf if f.finding_id == i))
            evidence_panel(next(f for f in vf if f.finding_id == fid))


def _interface_page(domain: str, title: str, subtitle: str):
    need_project()
    hero(title, subtitle)
    s = need_analysis()
    fs = [f for f in s["findings"] if f.agent == "OT-INTERFACE" and f.domain == domain]
    st.markdown('<div class="synthetic">Interface findings flag issues for <b>qualified engineering review</b>. '
                'They do not certify the installation.</div>', unsafe_allow_html=True)
    st.write("")
    if not fs:
        st.info("No interface checks in this domain (infrastructure or equipment interface data missing?).")
        return
    pivot = pd.DataFrame([{"Check": f.title, "Vendor": f.vendor_id,
                           "Result": ICON[f.classification.value] + " " + SHORT[f.classification.value]} for f in fs])
    st.dataframe(pivot.pivot_table(index="Check", columns="Vendor", values="Result", aggfunc="first").fillna("—"),
                 width="stretch")
    st.dataframe(findings_df(fs)[["", "Vendor ID", "Requirement ID", "Item", "Expected", "Observed", "Type",
                                  "Engineering review"]], hide_index=True, width="stretch")
    fid = st.selectbox("Inspect", [f.finding_id for f in fs],
                       format_func=lambda i: next(f"{f.vendor_id} · {f.title}" for f in fs if f.finding_id == i))
    evidence_panel(next(f for f in fs if f.finding_id == fid))


def page_risk():
    need_project()
    hero("Risk & missing evidence register", "Every non-compliance, conflict and evidence gap in one register")
    s = need_analysis()
    fs = [f for f in s["findings"] if f.classification != C.VERIFIED_COMPLIANT]
    c1, c2, c3 = st.columns(3)
    sel = class_filter("risk_cls")
    vendors = sorted({f.vendor_id or "—" for f in fs})
    vsel = c1.multiselect("Vendor", vendors, default=vendors)
    agents = sorted({f.agent for f in fs})
    asel = c2.multiselect("Agent", agents, default=agents)
    pend = c3.toggle("Only pending review")
    out = [f for f in fs if f.classification.value in sel and (f.vendor_id or "—") in vsel and f.agent in asel
           and (not pend or f.human_review_status == ReviewStatus.PENDING)]
    st.caption(f"{len(out)} item(s)")
    df = findings_df(out)
    if not df.empty:
        st.dataframe(df.drop(columns=["Finding ID"]), hide_index=True, width="stretch", height=520)
        st.download_button("Download register (CSV)", csv_safe(df).to_csv(index=False).encode(), "risk_register.csv", "text/csv")


def page_history():
    proj = need_project()
    hero("Agent execution history", "Job state, per-agent steps and the tamper-evident audit log")
    jobs = db().list_jobs(proj["id"])
    if not jobs:
        st.info("No jobs yet.")
        return
    st.dataframe(pd.DataFrame([{"Job": j["id"], "Status": j["status"], "Started": j["created_at"],
                                "Updated": j["updated_at"], "Findings": j["summary"].get("findings_total"),
                                "LLM used": j["summary"].get("llm_used")} for j in jobs]),
                 hide_index=True, width="stretch")
    jid = st.selectbox("Job", [j["id"] for j in jobs])
    j = next(x for x in jobs if x["id"] == jid)
    st.subheader("Steps")
    st.dataframe(pd.DataFrame(j["steps"]).astype(str), hide_index=True, width="stretch")
    warn = j["summary"].get("warnings", [])
    if warn:
        with st.expander(f"Agent warnings ({len(warn)})"):
            for w in warn:
                st.write("•", w)
    issues = db().get_artifact(jid, "validation_issues") or []
    st.markdown(f"**Orchestrator validation issues:** {len(issues)}")
    for i in issues:
        st.write("•", i)
    ok, broken = db().verify_audit_chain()
    st.subheader("Audit log")
    (st.success if ok else st.error)("Hash chain intact — no audit entries altered." if ok else
                                     f"Audit chain broken at entry {broken}!")
    entries = db().audit_entries(jid)
    st.dataframe(pd.DataFrame([{"#": e["id"], "Time": e["ts"], "Actor": e["actor"], "Action": e["action"],
                                "Details": e["details_json"][:300], "Hash": e["hash"][:12] + "…"} for e in entries]),
                 hide_index=True, width="stretch", height=360)


def page_review():
    need_project()
    hero("Human review queue", "Escalated findings awaiting a qualified reviewer's decision")
    s = need_analysis()
    pending = [f for f in s["findings"] if f.human_review_status == ReviewStatus.PENDING]
    done = [f for f in s["findings"] if f.human_review_status in (ReviewStatus.APPROVED, ReviewStatus.REJECTED,
                                                                   ReviewStatus.OVERRIDDEN)]
    c = st.columns(3)
    kpi(c[0], "Pending", len(pending))
    kpi(c[1], "Reviewed", len(done))
    kpi(c[2], "Engineering review", sum(f.requires_engineering_review for f in pending))
    st.write("")
    if not pending:
        st.success("Queue is empty.")
    else:
        order = {C.CONFLICTING_EVIDENCE: 0, C.VERIFIED_NON_COMPLIANT: 1, C.EVIDENCE_INSUFFICIENT: 2,
                 C.VERIFIED_COMPLIANT: 3}
        pending.sort(key=lambda f: (order[f.classification], f.vendor_id or "", f.requirement_id))
        fid = st.selectbox("Finding", [f.finding_id for f in pending], format_func=lambda i: next(
            f"{ICON[f.classification.value]} {f.vendor_id or '—'} · {f.requirement_id} · {f.title}"
            for f in pending if f.finding_id == i))
        f = next(x for x in pending if x.finding_id == fid)
        evidence_panel(f)
        with st.form("review"):
            reviewer = st.text_input("Reviewer name / role", value=st.session_state.get("reviewer", ""))
            decision = st.radio("Decision", ["APPROVED", "REJECTED", "OVERRIDDEN"], horizontal=True,
                                help="Approve = agree with the finding. Reject = finding is wrong. Override = set the "
                                     "correct classification.")
            override = st.selectbox("Correct classification (override only)", [c.value for c in C],
                                    format_func=lambda x: CLASS_LABELS[C(x)])
            note = st.text_area("Rationale (recorded in audit log)")
            if st.form_submit_button("Submit decision", type="primary"):
                if not reviewer.strip():
                    st.error("Reviewer name is required.")
                else:
                    st.session_state["reviewer"] = reviewer
                    db().set_review(fid, ReviewStatus(decision), reviewer.strip(), note,
                                    override if decision == "OVERRIDDEN" else None)
                    st.rerun()
    if done:
        st.subheader("Decisions")
        st.dataframe(findings_df(done)[["", "Vendor ID", "Requirement ID", "Item", "Classification", "Human review"]],
                     hide_index=True, width="stretch")


def page_report():
    proj = need_project()
    hero("Procurement report", "Consolidated, evidence-backed procurement intelligence report")
    s = need_analysis()
    md = report.to_markdown(proj, s)
    c1, c2, c3 = st.columns(3)
    c1.download_button("⬇ Word (.docx)", report.to_docx(proj, s), f"{proj['id']}_procurement_report.docx",
                       "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                       width="stretch")
    c2.download_button("⬇ Markdown", md.encode(), f"{proj['id']}_procurement_report.md", "text/markdown",
                       width="stretch")
    c3.download_button("⬇ JSON (machine-readable)", report.to_json(proj, s).encode(),
                       f"{proj['id']}_procurement_report.json", "application/json", width="stretch")
    st.divider()
    st.markdown(md)


ROUTES = dict(zip(PAGES, [page_dashboard, page_projects, page_documents, page_requirements, page_vendor_comparison,
                          page_compliance,
                          lambda: _interface_page("medical_gas", "Medical gas interface assessment",
                                                  "Gas inlets, outlets, pipeline pressure and scavenging dependencies"),
                          lambda: _interface_page("electrical", "Electrical interface assessment",
                                                  "Voltage, UPS capacity, UPS outlets and data dependencies"),
                          page_risk, page_history, page_review, page_report]))
ROUTES[page]()
