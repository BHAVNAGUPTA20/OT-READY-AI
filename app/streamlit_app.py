"""OT-READY AI 2.0 — Operating Theatre Intelligence & Procurement Assurance.

Run:  streamlit run app/streamlit_app.py
The interface is presentation only: every classification, rule and audit record comes from the audited
`otready` backend, unchanged.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

ASSETS = ROOT / "app" / "assets"
st.set_page_config(page_title="OT-READY AI · Operating Theatre Intelligence", page_icon=str(ASSETS / "icon.svg"),
                   layout="wide", initial_sidebar_state="expanded")

from app.ui import theme  # noqa: E402  (registers chart theme)
from app.ui import data as D  # noqa: E402
from app.ui.components import esc  # noqa: E402
from app.views import assurance, documents, governance, overview, reporting  # noqa: E402
from otready import __version__, services  # noqa: E402
from otready.config import get_settings  # noqa: E402

theme.apply()
st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")

# ------------------------------------------------------------------------------ navigation
PAGES = {
    "Overview": [
        ("executive", overview.executive, "Executive Intelligence", ":material/insights:"),
        ("workspace", overview.workspace, "Project Workspace", ":material/workspaces:"),
    ],
    "Document Intelligence": [
        ("repository", documents.repository, "Document Repository", ":material/folder_open:"),
        ("requirements", documents.requirements, "Requirement Extraction", ":material/fact_check:"),
        ("vendors", documents.vendor_comparison, "Vendor Comparison", ":material/compare_arrows:"),
    ],
    "Technical Assurance": [
        ("compliance", assurance.compliance, "Technical Compliance", ":material/verified:"),
        ("gas", assurance.medical_gas, "Medical Gas Interface", ":material/air:"),
        ("electrical", assurance.electrical, "Electrical & UPS Interface", ":material/bolt:"),
    ],
    "Risk & Governance": [
        ("risk", governance.risk_register, "Risk Register", ":material/report:"),
        ("activity", governance.activity, "Agent Activity & Audit Trail", ":material/history:"),
        ("review", governance.review_centre, "Human Review Centre", ":material/rate_review:"),
        ("limitations", governance.validation_status, "Validation & Limitations", ":material/policy:"),
    ],
    "Reporting": [
        ("report", reporting.report, "Procurement Intelligence Report", ":material/description:"),
    ],
}
forced = st.session_state.get("_page")  # used by automated UI tests
nav = st.navigation({section: [st.Page(fn, title=title, icon=icon, url_path=key,
                                       default=(key == forced) if forced else key == "executive")
                               for key, fn, title, icon in items]
                     for section, items in PAGES.items()}, position="sidebar", expanded=True)

# ------------------------------------------------------------------------------ sidebar: workspace & environment
with st.sidebar:
    projects = D.db().list_projects()
    if not projects:
        if st.button("Open PROJECT ORION evaluation workspace", width="stretch", icon=":material/rocket_launch:"):
            with st.spinner("Preparing evaluation workspace…"):
                st.session_state["project_id"] = services.load_demo_project(D.db())
            st.rerun()
    else:
        ids = [p["id"] for p in projects]
        if st.session_state.get("project_id") not in ids:
            st.session_state["project_id"] = "PRJ-ORION" if "PRJ-ORION" in ids else ids[0]
        cur = st.session_state["project_id"]
        # the widget has its own key (keyed by the current workspace) so pages may switch workspace
        # programmatically without "modified after instantiation" errors
        picked = st.selectbox("Workspace", ids, index=ids.index(cur), key=f"ws_select_{cur}",
                              format_func=lambda i: D.display_name(next(p for p in projects if p["id"] == i)))
        if picked != cur:
            st.session_state["project_id"] = picked
            st.rerun()
        proj = D.project()
        job = D.db().latest_job(proj["id"]) if proj else None
        dataset = "Illustrative Dataset" if proj and proj.get("is_synthetic") else "Project documents"
        status = "Active Assessment" if job else "Awaiting first assessment"
        st.markdown(f'<div class="sb-env"><div class="k">Environment</div><div class="v">Evaluation Workspace</div>'
                    f'<div class="k">Data classification</div><div class="v">{esc(dataset)}</div>'
                    f'<div class="k">Project status</div><div class="v">{esc(status)}</div></div>',
                    unsafe_allow_html=True)
        s = get_settings()
        use_llm = st.toggle("Gemini language assistance", value=s.use_llm and s.llm_available,
                            disabled=not s.llm_available,
                            help="Reads text the deterministic parser cannot. Compliance is always decided by "
                                 "deterministic rules." + ("" if s.llm_available else " Not configured."))
        if st.button("Run assessment", width="stretch", icon=":material/play_arrow:"):
            with st.status("Running assessment…", expanded=True) as stt:
                st.write("OT-SPEC · OT-BID · OT-INTERFACE · validation · deduplication")
                r = services.run_project(D.db(), proj["id"], use_llm)
                stt.update(label=f"Assessment {r.status} · {len(r.findings)} findings", state="complete",
                           expanded=False)
            st.toast(f"Assessment complete — {r.summary['unique_open_issues']} open issues", icon=":material/check:")
    st.markdown(f'<div class="sb-foot">OT-READY AI {esc(__version__)} · decision support only.<br>'
                f'<b>Not validated for institutional deployment.</b> Authentication, role-based access and independent '
                f'validation remain open — see Validation &amp; Limitations.</div>', unsafe_allow_html=True)

nav.run()
