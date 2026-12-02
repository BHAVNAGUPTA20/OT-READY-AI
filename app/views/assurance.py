"""Technical Assurance: compliance matrix, medical gas and electrical/UPS interface readiness."""
from __future__ import annotations

from collections import Counter

import altair as alt
import pandas as pd
import streamlit as st

from otready.models import Classification, FindingType

from ..ui import components as U
from ..ui import data as D
from ..ui import theme as T
from .common import need_project, need_state, show_evidence

C = Classification
CAT_ORDER = ["AW", "VT", "PM", "DOC"]


# =============================================================================== COMPLIANCE
def compliance():
    p = need_project()
    s = need_state()
    U.page_header("Technical Assurance", "Technical Compliance",
                  "Requirement × vendor matrix. Deterministic rules decide; click any cell for the evidence trail.",
                  U.env_chips(p))
    fs = [f for f in s["findings"] if f.agent == "OT-SPEC" and f.vendor_id]
    if not fs:
        U.empty_state("◇", "No technical findings", "Add vendor technical submissions and run the assessment.")
        return
    cnt = Counter(f.classification.value for f in fs)
    U.kpis([("Assessments", len(fs), f"{len({f.requirement_id for f in fs})} requirements × "
                                     f"{len({f.vendor_id for f in fs})} vendors", T.TEAL),
            ("Compliant", cnt[C.VERIFIED_COMPLIANT.value], "verified against documents", T.OUTCOME["VERIFIED_COMPLIANT"]),
            ("Non-compliant", cnt[C.VERIFIED_NON_COMPLIANT.value], "documented deviation", T.OUTCOME["VERIFIED_NON_COMPLIANT"]),
            ("Evidence gaps", cnt[C.EVIDENCE_INSUFFICIENT.value], "not established", T.OUTCOME["EVIDENCE_INSUFFICIENT"]),
            ("Conflicting", cnt[C.CONFLICTING_EVIDENCE.value], "contradictory statements", T.OUTCOME["CONFLICTING_EVIDENCE"])])
    reqmap = D.requirement_map(s)
    order = sorted({f.requirement_id for f in fs},
                   key=lambda r: (CAT_ORDER.index(r.split("-")[0]) if r.split("-")[0] in CAT_ORDER else 9, r))
    df = pd.DataFrame([{"Requirement": f.requirement_id, "Vendor": f.vendor_id.replace("VENDOR-", ""),
                        "Item": f.title, "Outcome": T.OUTCOME_LABEL[f.classification.value],
                        "Observed": f.observed_value, "Expected": f.expected_value,
                        "Assurance": D.ASSUR[f.assurance_level.value], "fid": f.finding_id,
                        "human": "✔" if f.assurance_level.value.startswith("HUMAN") else ""} for f in fs])
    left, right = st.columns([1, 1.15], gap="medium")
    with left, U.card("heat", "Compliance matrix", "Colour = outcome · ✔ = human decision recorded · click a cell"):
        sel = alt.selection_point(name="cell", fields=["fid"], on="click", empty=False)
        base = alt.Chart(df).encode(
            x=alt.X("Vendor:N", title=None, axis=alt.Axis(orient="top", labelAngle=0, labelFontWeight=700,
                                                          ticks=False, domain=False)),
            y=alt.Y("Requirement:N", sort=order, title=None, axis=alt.Axis(ticks=False, domain=False, labelFontSize=10.5,
                                                                           labelOverlap=False,
                                                                           labelFont="JetBrains Mono, monospace")))
        rect = base.mark_rect(cornerRadius=4, stroke="white", strokeWidth=2.5).encode(
            color=alt.Color("Outcome:N", scale=alt.Scale(domain=list(T.OUTCOME_LABEL.values()),
                                                         range=list(T.OUTCOME.values())),
                            legend=alt.Legend(orient="bottom", title=None)),
            opacity=alt.condition(sel, alt.value(1), alt.value(0.88)),
            strokeWidth=alt.condition(sel, alt.value(3), alt.value(2.5)),
            tooltip=["Requirement", "Item", "Vendor", "Outcome", "Expected", "Observed", "Assurance"]).add_params(sel)
        mark = base.mark_text(color="white", fontWeight=800, fontSize=11).encode(text="human:N")
        ev = st.altair_chart((rect + mark).properties(height=max(320, 22 * len(order) + 60)), width="stretch",
                             on_select="rerun", key="heat_sel", selection_mode="cell")
        picked = None
        try:
            pts = ev.selection.get("cell") or []
            picked = pts[0].get("fid") if pts else None
        except Exception:
            picked = None
    with right:
        with U.card("comp_tbl", "Findings", "Or select from the table · filtered by vendor and outcome"):
            vs = sorted({f.vendor_id for f in fs})
            v = st.selectbox("Vendor", vs, key="comp_v")
            outs = st.pills("Outcome", list(T.OUTCOME_LABEL.values()), selection_mode="multi",
                            default=list(T.OUTCOME_LABEL.values()), key="comp_o")
            vf = [f for f in fs if f.vendor_id == v and T.OUTCOME_LABEL[f.classification.value] in (outs or [])]
            vf.sort(key=lambda f: (D.TIER_RANK[D.tier(f)], f.requirement_id))
            fid = D.selectable_table(D.findings_frame(vf), "comp_table", 300,
                                     ["Outcome", "Req", "Item", "Expected", "Observed", "Assurance"])
        st.write("")
        show_evidence(fid or picked, s, "Click a matrix cell or a table row to open the evidence trail.")


# =============================================================================== INTERFACES
def medical_gas():
    _interface("medical_gas", "Medical Gas Interface",
               "Gas inlets versus pendant outlets, inlet pressure versus pipeline pressure, and scavenging dependencies")


def electrical():
    _interface("electrical", "Electrical & UPS Interface",
               "Rated voltage versus supply (including tolerance), UPS capacity and outlets, and network dependencies")


ROOT_LABEL = {"infrastructure": "Infrastructure package", "vendor": "Vendor submission",
              "compatibility": "Equipment ↔ infrastructure", None: "—"}


def _interface(domain: str, title: str, subtitle: str):
    p = need_project()
    s = need_state()
    U.page_header("Technical Assurance", title, subtitle, U.env_chips(p))
    fs = [f for f in s["findings"] if f.agent == "OT-INTERFACE" and f.domain == domain]
    U.notice("Interface findings identify issues for qualified engineering review. They do not certify an "
             "installation; nameplate values are used without diversity factors, and W is never converted to VA.")
    st.write("")
    if not fs:
        U.empty_state("⌁", "No interface checks in this domain",
                      "Requires equipment interface data and the corresponding infrastructure package.")
        return
    cnt = Counter(f.classification.value for f in fs)
    infra_issues = {f.issue_key for f in fs if f.root_cause_party == "infrastructure" and
                    f.classification != C.VERIFIED_COMPLIANT}
    dep = sum(f.finding_type == FindingType.UNDOCUMENTED_DEPENDENCY for f in fs)
    U.kpis([("Interface checks", len(fs), f"{len({f.vendor_id for f in fs})} vendors", T.TEAL),
            ("Compatible", cnt[C.VERIFIED_COMPLIANT.value], "documented match", T.OUTCOME["VERIFIED_COMPLIANT"]),
            ("Incompatible", cnt[C.VERIFIED_NON_COMPLIANT.value], "documented mismatch", T.OUTCOME["VERIFIED_NON_COMPLIANT"]),
            ("Undocumented dependencies", dep, "information missing", T.OUTCOME["EVIDENCE_INSUFFICIENT"]),
            ("Conflicting", cnt[C.CONFLICTING_EVIDENCE.value], "contradictory statements", T.OUTCOME["CONFLICTING_EVIDENCE"]),
            ("Infrastructure-rooted issues", len(infra_issues), "affect every vendor", "#0b1f3a")])

    vendors = sorted({f.vendor_id for f in fs})
    cols = st.columns(len(vendors), gap="medium")
    for col, v in zip(cols, vendors):
        vf = [f for f in fs if f.vendor_id == v]
        vc = Counter(T.OUTCOME_LABEL[f.classification.value] for f in vf)
        ok = vc.get("Compliant", 0)
        with col, U.card(f"ifv_{domain}_{v}", v, "Infrastructure readiness for this offer"):
            st.altair_chart(U.donut(dict(vc), dict(zip(T.OUTCOME_LABEL.values(), T.OUTCOME.values())),
                                    f"{round(100 * ok / len(vf))}%", f"{ok}/{len(vf)} compatible", 170), width="stretch")
            U.md(U.legend_html({k: c for k, c in zip(T.OUTCOME_LABEL.values(), T.OUTCOME.values()) if vc.get(k)},
                               dict(vc)))
    st.write("")
    a, b = st.columns([1.25, 1], gap="medium")
    with a, U.card(f"ifmx_{domain}", "Check matrix", "Outcome per check and vendor · root cause shown on the right"):
        checks = list(dict.fromkeys(f.title for f in sorted(fs, key=lambda f: f.requirement_id)))
        head = "".join(f"<th>{U.esc(v.replace('VENDOR-', ''))}</th>" for v in vendors)
        rows = ""
        for ck in checks:
            cells, roots = "", set()
            for v in vendors:
                f = next((x for x in fs if x.vendor_id == v and x.title == ck), None)
                if f:
                    roots.add(f.root_cause_party)
                cells += f"<td>{U.status_dot(f.classification.value) if f else '—'}</td>"
            root = next((r for r in ["infrastructure", "vendor", "compatibility"] if r in roots), None)
            tag = {"infrastructure": "navy", "vendor": "amber", "compatibility": ""}.get(root, "")
            rows += (f'<tr><td class="lbl">{U.esc(ck)}</td>{cells}<td>'
                     f'{"<span class=" + chr(34) + "tag " + tag + chr(34) + ">" + U.esc(ROOT_LABEL[root]) + "</span>" if root else ""}'
                     f'</td></tr>')
        U.md(f'<table class="mx"><tr><th>Check</th>{head}<th>Root cause</th></tr>{rows}</table>')
    with b:
        with U.card(f"iftbl_{domain}", "Findings", "Select a row to open its evidence"):
            ff = sorted(fs, key=lambda f: (D.TIER_RANK[D.tier(f)], f.vendor_id, f.requirement_id))
            fid = D.selectable_table(D.findings_frame(ff), f"if_table_{domain}", 300,
                                     ["Outcome", "Vendor", "Item", "Observed"])
        st.write("")
        show_evidence(fid, s)
