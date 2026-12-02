"""Overview: Executive Intelligence and Project Workspace."""
from __future__ import annotations

from collections import Counter

import altair as alt
import pandas as pd
import streamlit as st

from otready import services
from otready.domain.lexicon import available_packs, load_pack
from otready.models import Classification, ReviewStatus

from ..ui import components as U
from ..ui import data as D
from ..ui import theme as T

C = Classification


def _need_project():
    p = D.project()
    if not p:
        U.page_header("Overview", "Welcome to OT-READY AI", "Operating Theatre Intelligence & Procurement Assurance")
        U.empty_state("◈", "No workspace open",
                      "Open the PROJECT ORION evaluation workspace from the sidebar to explore the platform.")
        st.stop()
    return p


def _need_state(p):
    s = D.state()
    if not s:
        U.empty_state("▶", "No assessment has been run for this workspace",
                      "Use “Run assessment” in the sidebar. The agents extract requirements, check vendor evidence and "
                      "infrastructure interfaces, then verify every citation.")
        st.stop()
    return s


# =============================================================================== EXECUTIVE
def executive():
    p = _need_project()
    s = _need_state(p)
    fs = s["findings"]
    summ = s["job"]["summary"]
    vendors = summ.get("vendors", {})
    docs = D.db().list_documents(p["id"])
    assessed = sum(d["assessed"] for d in vendors.values())
    compliant = sum(d[C.VERIFIED_COMPLIANT.value] for d in vendors.values())
    readiness = round(100 * compliant / assessed) if assessed else 0
    verified_ev = sum(e.verified for f in fs for e in f.evidence)
    total_ev = sum(len(f.evidence) for f in fs) or 1
    pending = sum(1 for f in fs if f.human_review_status == ReviewStatus.PENDING)
    ts = s["job"]["updated_at"][:16].replace("T", " ")
    badges = '<span class="hb teal">Evaluation Workspace</span>'
    if p.get("is_synthetic"):
        badges += '<span class="hb amber">Illustrative Dataset</span>'
    badges += '<span class="hb">Active Assessment</span>'
    U.md(f'''<div class="hero"><div class="hero-badges">{badges}</div>
      <div class="eyebrow">Procurement intelligence overview</div>
      <h1>{U.esc(D.display_name(p))}</h1>
      <div class="sub">Operating theatre equipment &amp; infrastructure assurance · {len(vendors)} vendors ·
        {len(docs)} documents · {summ.get("requirements_total", 0)} requirements</div>
      <div class="meta"><div>Last assessment<b>{U.esc(ts)} UTC</b></div>
        <div>Assessment job<b class="mono">{U.esc(s["job"]["id"])}</b></div>
        <div>Decision engine<b>Deterministic rules{" + Gemini extraction" if summ.get("llm_used") else ""}</b></div>
        <div>Citations verified verbatim<b>{verified_ev}/{total_ev}</b></div>
        <div>Signature<b>Intelligence Before Installation</b></div></div></div>''')
    if p.get("is_synthetic"):
        U.notice("Illustrative Dataset: vendors, models, prices and requirement values in this workspace are "
                 "constructed for evaluation. Nothing shown here is a real vendor submission or a validated "
                 "procurement outcome.", "info")
        st.write("")

    bc = summ["by_classification"]
    U.kpis([
        ("Procurement readiness", f"{readiness}%", f"{compliant} of {assessed} vendor items verified", T.TEAL),
        ("Requirements assessed", f"{summ['requirements_parsed']}/{summ['requirements_total']}",
         f"{summ['requirements_unparsed']} need human interpretation", T.BLUE),
        ("Compliant findings", bc[C.VERIFIED_COMPLIANT.value], "verified against documents", T.OUTCOME["VERIFIED_COMPLIANT"]),
        ("Non-compliant", bc[C.VERIFIED_NON_COMPLIANT.value], "documented deviations", T.OUTCOME["VERIFIED_NON_COMPLIANT"]),
        ("Evidence gaps", bc[C.EVIDENCE_INSUFFICIENT.value], "never assumed compliant", T.OUTCOME["EVIDENCE_INSUFFICIENT"]),
        ("Conflicting evidence", bc[C.CONFLICTING_EVIDENCE.value], "contradictory statements", T.OUTCOME["CONFLICTING_EVIDENCE"]),
        ("Pending expert review", pending, f"{summ.get('unique_open_issues', 0)} unique open issues", "#0b1f3a"),
    ])

    # ------------------------------------------------------------ vendor readiness + insight
    left, right = st.columns([1.35, 1], gap="medium")
    with left, U.card("vendor_ready", "Vendor readiness comparison",
                      "Share of each vendor's assessed items by outcome (one count per item, worst outcome across agents)"):
        rows = []
        for v, d in vendors.items():
            for c in C:
                rows.append({"Vendor": v.replace("VENDOR-", ""), "Outcome": T.OUTCOME_LABEL[c.value], "Items": d[c.value],
                             "ord": list(C).index(c)})
        df = pd.DataFrame(rows)
        ready = pd.DataFrame([{"Vendor": v.replace("VENDOR-", ""), "r": d["readiness_pct"],
                               "lbl": f"{d['readiness_pct']:.0f}% ready"} for v, d in vendors.items()])
        bars = alt.Chart(df).mark_bar(cornerRadius=4, height=26).encode(
            y=alt.Y("Vendor:N", title=None, sort=list(ready.sort_values("r", ascending=False)["Vendor"]),
                    axis=alt.Axis(labelFontWeight=700, labelColor=T.INK, labelFontSize=12, ticks=False, domain=False)),
            x=alt.X("sum(Items):Q", stack="normalize", title=None, axis=alt.Axis(format="%", grid=False, labels=False,
                                                                                 ticks=False, domain=False)),
            color=alt.Color("Outcome:N", scale=alt.Scale(domain=list(T.OUTCOME_LABEL.values()),
                                                         range=list(T.OUTCOME.values())),
                            legend=alt.Legend(orient="bottom", title=None)),
            order="ord:Q", tooltip=["Vendor", "Outcome", "Items"])
        st.altair_chart(bars.properties(height=56 * max(1, len(vendors)) + 30), width="stretch")
        cols = st.columns(len(vendors) or 1)
        for col, (v, d) in zip(cols, sorted(vendors.items(), key=lambda kv: -kv[1]["readiness_pct"])):
            price = f"{d['currency'] or ''} {d['total_price']:,.0f}" if d.get("total_price") else "Price not stated"
            like = "like-for-like" if d.get("price_comparable") else "not like-for-like"
            col.markdown(f'<div style="font-size:.74rem;color:{T.MUTED}"><b style="color:{T.INK};font-size:.86rem">'
                         f'{U.esc(v.replace("VENDOR-", ""))}</b> · {d["readiness_pct"]:.0f}%<br>{U.esc(price)} · '
                         f'<span style="color:{"#0f766e" if d.get("price_comparable") else "#b45309"}">{like}</span></div>',
                         unsafe_allow_html=True)
    with right, U.card("insight", "Executive insight",
                       "Plain-language summary composed deterministically from the findings — not generated text"):
        ins = D.insights(s)
        U.md("".join(U.insight(c, t, x) for c, t, x in ins[:5]) or "<p>No material risks identified.</p>")

    # ------------------------------------------------------------ risk distribution + infrastructure
    a, b = st.columns([1, 1], gap="medium")
    with a, U.card("risk_dist", "Critical risk distribution",
                   "Open issues by domain and display tier (Critical = non-compliant, High = conflicting, "
                   "Moderate = evidence gap)"):
        open_f = [f for f in fs if f.classification != C.VERIFIED_COMPLIANT]
        seen, rows = set(), []
        for f in open_f:  # count underlying issues, not duplicate findings
            if f.issue_key in seen:
                continue
            seen.add(f.issue_key)
            rows.append({"Domain": D.DOMAIN_LABEL.get(f.domain or "", "Other"), "Tier": D.tier(f)})
        if rows:
            df = pd.DataFrame(rows).value_counts().reset_index(name="Issues")
            tiers = ["Critical", "High", "Moderate"]
            base = alt.Chart(df).encode(
                x=alt.X("Tier:N", sort=tiers, title=None, axis=alt.Axis(orient="top", labelFontWeight=700, ticks=False,
                                                                       domain=False, labelAngle=0)),
                y=alt.Y("Domain:N", title=None, sort="-x", axis=alt.Axis(ticks=False, domain=False, labelLimit=220)))
            heat = base.mark_rect(cornerRadius=6, stroke="white", strokeWidth=3).encode(
                color=alt.Color("Tier:N", scale=alt.Scale(domain=tiers, range=[T.TIER[t] for t in tiers]), legend=None),
                opacity=alt.Opacity("Issues:Q", scale=alt.Scale(range=[0.35, 1]), legend=None),
                tooltip=["Domain", "Tier", "Issues"])
            txt = base.mark_text(fontWeight=800, fontSize=14, color="white").encode(text="Issues:Q")
            st.altair_chart((heat + txt).properties(height=34 * df["Domain"].nunique() + 40), width="stretch")
        else:
            U.empty_state("✓", "No open issues")
    with b, U.card("infra", "Infrastructure compatibility",
                   "Equipment interface checks against the medical gas and electrical packages"):
        inf = [f for f in fs if f.agent == "OT-INTERFACE"]
        if inf:
            rows = []
            for f in inf:
                short = (f.title.replace(" vs pipeline pressure", "").replace("Anaesthetic gas scavenging (AGSS) terminal", "AGSS terminal").replace(" rated voltage vs supply", " voltage")
                         .replace("Anaesthesia workstation", "AW").replace("Ventilator", "VT").replace("Patient monitor", "PM")
                         .replace(" for connected equipment", "").replace(" vs UPS-backed equipment load", " vs load"))
                rows.append({"Vendor": f.vendor_id.replace("VENDOR-", ""),
                             "Check": ("Gas · " if f.domain == "medical_gas" else "Power · ") + short,
                             "Outcome": T.OUTCOME_LABEL[f.classification.value], "Detail": f.title,
                             "Observed": f.observed_value})
            df = pd.DataFrame(rows)
            ch = alt.Chart(df).mark_rect(cornerRadius=4, stroke="white", strokeWidth=3).encode(
                x=alt.X("Vendor:N", title=None, axis=alt.Axis(orient="top", labelFontWeight=700, ticks=False, domain=False,
                                                              labelAngle=0)),
                y=alt.Y("Check:N", title=None, axis=alt.Axis(ticks=False, domain=False, labelFontSize=11, labelLimit=260)),
                color=alt.Color("Outcome:N", scale=alt.Scale(domain=list(T.OUTCOME_LABEL.values()),
                                                             range=list(T.OUTCOME.values())),
                                legend=alt.Legend(orient="bottom", title=None)),
                tooltip=["Vendor", "Detail", "Outcome", "Observed"])
            st.altair_chart(ch.properties(height=24 * df["Check"].nunique() + 70), width="stretch")
        else:
            U.empty_state("⌁", "No interface checks", "Upload infrastructure packages to enable these checks.")

    # ------------------------------------------------------------ evidence gaps, review status, activity
    x, y, z = st.columns([1.1, 0.9, 1], gap="medium")
    with x, U.card("gaps", "Evidence gaps", "Items where documents do not establish compliance — by vendor"):
        gaps = [f for f in fs if f.classification == C.EVIDENCE_INSUFFICIENT and f.vendor_id]
        if gaps:
            df = pd.DataFrame([{"Vendor": f.vendor_id.replace("VENDOR-", ""),
                                "Domain": D.DOMAIN_LABEL.get(f.domain or "", "Other")} for f in gaps])
            df = df.value_counts().reset_index(name="Gaps")
            base = alt.Chart(df).encode(
                x=alt.X("Vendor:N", title=None, axis=alt.Axis(orient="top", labelAngle=0, labelFontWeight=700,
                                                              ticks=False, domain=False)),
                y=alt.Y("Domain:N", title=None, axis=alt.Axis(ticks=False, domain=False, labelLimit=220)))
            ch = base.mark_rect(cornerRadius=5, stroke="white", strokeWidth=3).encode(
                color=alt.Color("Gaps:Q", scale=alt.Scale(range=["#f6e3bd", "#c27c0e"]), legend=None),
                tooltip=["Vendor", "Domain", "Gaps"]) + base.mark_text(fontWeight=800, color="#4a3200").encode(text="Gaps:Q")
            st.altair_chart(ch.properties(height=34 * df["Domain"].nunique() + 40), width="stretch")
        else:
            U.empty_state("✓", "No evidence gaps")
    with y, U.card("review", "Human review status", "Assurance level of every finding"):
        lv = Counter(f.assurance_level.value for f in fs)
        reviewed = sum(lv.get(k, 0) for k in ("HUMAN_APPROVED", "HUMAN_OVERRIDDEN", "HUMAN_REJECTED"))
        states = {"Awaiting review": pending, "Human decision recorded": reviewed,
                  "No review required": len(fs) - pending - reviewed}
        scol = {"Awaiting review": T.BLUE, "Human decision recorded": "#0b1f3a", "No review required": "#99e0d6"}
        st.altair_chart(U.donut(states, scol, f"{pending}", "awaiting review", 180), width="stretch")
        U.md(U.legend_html(scol, states) + '<div class="cc" style="margin:10px 0 4px 0">Assurance level of all findings</div>'
             + "".join(f'<div style="display:flex;justify-content:space-between;padding:3px 0">{U.assurance_badge(k)}'
                       f'<b style="font-size:.8rem">{lv.get(k, 0)}</b></div>' for k in T.ASSURANCE)
             + '<div class="cc" style="margin-top:6px">Reviewer identity is not yet authenticated (audit H-05).</div>')
    with z, U.card("activity", "Recent agent activity", "From the hash-chained audit trail"):
        entries = D.db().audit_entries(limit=9)
        label = {"job.started": "Assessment started", "job.completed": "Assessment completed",
                 "agent.started": "Agent started", "agent.finished": "Agent finished",
                 "documents.ingested": "Documents ingested", "finding.reviewed": "Finding reviewed",
                 "reviews.carried_forward": "Reviews carried forward", "document.added": "Document added",
                 "project.created": "Workspace created", "finding.clarification_requested": "Clarification requested",
                 "finding.escalated": "Finding escalated"}
        U.timeline([(f"{label.get(e['action'], e['action'])} · {e['actor'].replace('human:', 'reviewer ')}",
                     e["ts"][:19].replace("T", " ") + " UTC") for e in entries[:7]])


# =============================================================================== WORKSPACE
def workspace():
    p = D.project()
    U.page_header("Overview", "Project Workspace",
                  "Workspaces, operating-theatre configuration and search across projects, documents and findings",
                  U.env_chips(p))
    left, right = st.columns([1.5, 1], gap="large")
    with left:
        with U.card("ws_list", "Workspaces"):
            ps = D.db().list_projects()
            if ps:
                rows = []
                for x in ps:
                    job = D.db().latest_job(x["id"])
                    rows.append({"Workspace": D.display_name(x), "ID": x["id"],
                                 "Data classification": "Illustrative Dataset" if x["is_synthetic"] else "Project documents",
                                 "Status": "Active Assessment" if job else "Awaiting assessment",
                                 "Documents": len(D.db().list_documents(x["id"])),
                                 "Equipment / theatre": ", ".join(f"{k}×{v}" for k, v in
                                                                 x["config"].get("room_config", {}).items()),
                                 "Created": x["created_at"][:10]})
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            else:
                U.empty_state("◈", "No workspaces yet")
        with U.card("search", "Search", "Projects, documents, requirements and findings"):
            q = st.text_input("Search", placeholder="e.g. NIBP, UPS, VENDOR-BRAVO, warranty, AW-001",
                              label_visibility="collapsed")
            if q:
                _search(q.strip().lower())
    with right:
        with U.card("ws_new", "Create workspace"):
            with st.form("new_ws", border=False):
                name = st.text_input("Workspace name", placeholder="e.g. Block C operating theatres")
                desc = st.text_area("Description", height=70)
                pack = st.selectbox("Domain vocabulary", available_packs(),
                                    index=available_packs().index("ot_healthcare"),
                                    help="Defines how parameters are named; contains no thresholds.")
                st.caption("Equipment per operating theatre (drives interface checks)")
                c1, c2, c3 = st.columns(3)
                aw = c1.number_input("Anaesthesia", 0, 4, 1)
                vt = c2.number_input("Ventilators", 0, 4, 1)
                pm = c3.number_input("Monitors", 0, 6, 1)
                if st.form_submit_button("Create workspace", type="primary", width="stretch"):
                    if not name.strip():
                        st.error("A workspace name is required.")
                    else:
                        pid = D.db().create_project(name.strip(), desc, config={
                            "room_config": {"AW": aw, "VT": vt, "PM": pm}, "domain_pack": pack})
                        st.session_state["project_id"] = pid
                        st.toast("Workspace created", icon=":material/check:")
                        st.rerun()
        if p:
            with U.card("ws_cur", "Current workspace"):
                pack = load_pack(p["config"].get("domain_pack", "ot_healthcare"))
                U.md(f'<div style="font-weight:700;font-size:1.05rem">{U.esc(D.display_name(p))}</div>'
                     f'<div class="cc">{U.esc(p["description"] or "")}</div>'
                     f'<span class="tag teal">Evaluation Workspace</span> '
                     + ('<span class="tag amber">Illustrative Dataset</span> ' if p["is_synthetic"] else "")
                     + f'<span class="tag">{U.esc(pack.title)}</span>')
                if st.button("Reload PROJECT ORION evaluation documents", width="stretch"):
                    services.load_demo_project(D.db())
                    st.toast("Workspace documents refreshed")


def _search(q: str):
    hits = []
    for p in D.db().list_projects():
        if q in (p["name"] + " " + (p["description"] or "")).lower():
            hits.append(("Workspace", D.display_name(p), p["id"]))
        for d in D.db().list_documents(p["id"]):
            if q in f"{d['filename']} {d['role']} {d['vendor_id'] or ''}".lower():
                hits.append(("Document", d["filename"], f"{d['role']} · {d['vendor_id'] or '—'}"))
    s = D.state()
    if s:
        for r in s["requirements"]:
            if q in f"{r.requirement_id} {r.text} {r.parameter_key or ''}".lower():
                hits.append(("Requirement", r.requirement_id, r.text[:110]))
        for f in s["findings"]:
            if q in f"{f.requirement_id} {f.vendor_id or ''} {f.title} {f.observed_value or ''}".lower():
                hits.append(("Finding", f"{f.vendor_id or '—'} · {f.requirement_id} · {f.title}",
                             T.OUTCOME_LABEL[f.classification.value]))
    if not hits:
        U.empty_state("⌕", "No matches", "Try a requirement ID, vendor, parameter or document name.")
        return
    st.caption(f"{len(hits)} result(s)")
    st.dataframe(pd.DataFrame(hits, columns=["Type", "Match", "Context"]), hide_index=True, width="stretch",
                 height=min(420, 38 + 35 * len(hits)))
