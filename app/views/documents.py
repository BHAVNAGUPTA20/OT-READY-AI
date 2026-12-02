"""Document Intelligence: repository, requirement extraction, vendor comparison."""
from __future__ import annotations

from collections import Counter

import altair as alt
import pandas as pd
import streamlit as st

from otready import services
from otready.ingestion.parsers import parse_document
from otready.models import Classification, DocRole, DocumentInput

from ..ui import components as U
from ..ui import data as D
from ..ui import theme as T
from .common import need_project, need_state, show_evidence

C = Classification
ROLE_LABEL = {"specification": "Specification", "vendor_technical": "Vendor technical submission",
              "vendor_quotation": "Vendor quotation", "infra_gas": "Medical gas package",
              "infra_electrical": "Electrical & UPS package", "other": "Other"}
ROLE_ICON = {"specification": "▤", "vendor_technical": "⚙", "vendor_quotation": "¤", "infra_gas": "◌",
             "infra_electrical": "ϟ", "other": "▢"}


@st.cache_data(show_spinner=False, max_entries=64)
def _parsed(path: str, sha: str, role: str, vendor: str | None, did: str):
    d = parse_document(DocumentInput(doc_id=did, role=role, vendor_id=vendor, path=path))
    return d.model_dump()


@st.cache_data(show_spinner=False, max_entries=64)
def _page_png(path: str, sha: str, page: int) -> bytes:
    import pymupdf

    with pymupdf.open(path) as doc:
        return doc[page - 1].get_pixmap(dpi=110).tobytes("png")


# =============================================================================== REPOSITORY
def repository():
    p = need_project()
    order = ["specification", "vendor_technical", "vendor_quotation", "infra_gas", "infra_electrical", "other"]
    docs = sorted(D.db().list_documents(p["id"]), key=lambda d: (order.index(d["role"]) if d["role"] in order else 9,
                                                                 d["vendor_id"] or "", d["filename"]))
    U.page_header("Document Intelligence", "Document Repository",
                  "Specifications, vendor submissions, quotations and infrastructure packages — hashed on intake",
                  U.env_chips(p))
    roles = Counter(d["role"] for d in docs)
    U.kpis([("Documents", len(docs), "in this workspace", T.TEAL),
            ("Specifications", roles.get("specification", 0), "requirement sources", T.BLUE),
            ("Vendor submissions", roles.get("vendor_technical", 0) + roles.get("vendor_quotation", 0),
             "technical + commercial", "#6d5bd0"),
            ("Infrastructure packages", roles.get("infra_gas", 0) + roles.get("infra_electrical", 0),
             "medical gas + electrical", "#d99a2b"),
            ("Vendors", len({d["vendor_id"] for d in docs if d["role"].startswith("vendor")}), "submitting", T.SLATE)])

    with U.card("upload", "Add documents", "Drag and drop PDF, DOCX, TXT or MD · up to 50 MB · type and content are "
                                           "validated · stored content-addressed so cited evidence is never overwritten"):
        with st.form("upload", clear_on_submit=True, border=False):
            files = st.file_uploader("Documents", type=["pdf", "docx", "txt", "md"], accept_multiple_files=True,
                                     label_visibility="collapsed")
            c1, c2, c3 = st.columns([1.2, 1, 0.6])
            role = c1.selectbox("Document role", [r.value for r in DocRole if r != DocRole.OTHER],
                                format_func=lambda r: ROLE_LABEL[r])
            vendor = c2.text_input("Vendor / contractor ID", placeholder="e.g. VENDOR-ALPHA")
            c3.write("")
            submitted = c3.form_submit_button("Upload", type="primary", width="stretch", icon=":material/upload:")
            if submitted:
                if not files:
                    st.warning("Choose at least one file.")
                elif role != DocRole.SPECIFICATION.value and not vendor.strip():
                    st.error("A vendor or contractor ID is required for submissions.")
                else:
                    ok, bad = 0, []
                    for f in files:
                        try:
                            services.save_upload(D.db(), p["id"], f.name, f.getvalue(), role, vendor.strip() or None)
                            ok += 1
                        except ValueError as exc:
                            bad.append(f"{f.name}: {exc}")
                    if ok:
                        st.toast(f"{ok} document(s) added — run the assessment to include them", icon=":material/check:")
                    for b in bad:
                        st.error(b)

    if not docs:
        U.empty_state("⇪", "No documents yet", "Upload a specification and at least one vendor submission.")
        return
    st.write("")
    U.md('<div class="ct">Repository</div><div class="cc">Select a document to preview its pages and the text the '
         'agents read</div>')
    sel_key = "doc_sel"
    cols = st.columns(3, gap="small")
    for i, d in enumerate(docs):
        with cols[i % 3], st.container(key=f"card_doc_{i}"):
            U.md(f'<div style="display:flex;justify-content:space-between;align-items:center">'
                 f'<span class="tag navy">{ROLE_ICON.get(d["role"], "▢")} {U.esc(ROLE_LABEL.get(d["role"], d["role"]))}</span>'
                 f'<span class="tag">{U.esc(d["vendor_id"] or "—")}</span></div>'
                 f'<div style="font-weight:700;color:{T.INK};margin:8px 0 2px 0;font-size:.9rem;word-break:break-all">'
                 f'{U.esc(d["filename"])}</div><div class="cc mono">sha256 {U.esc((d["sha256"] or "")[:16])}… · '
                 f'{U.esc(d["uploaded_at"][:10])}</div>')
            if st.button("Preview", key=f"pv_{d['id']}", width="stretch", type="tertiary", icon=":material/visibility:"):
                st.session_state[sel_key] = d["id"]
    sel = st.session_state.get(sel_key) or docs[0]["id"]
    d = next((x for x in docs if x["id"] == sel), docs[0])
    st.write("")
    with U.card("preview", f"Preview · {d['filename']}", f"{ROLE_LABEL.get(d['role'])} · {d['vendor_id'] or '—'}"):
        try:
            pd_ = _parsed(d["path"], d["sha256"] or "", d["role"], d["vendor_id"], d["id"])
        except Exception as exc:
            st.error(f"This document could not be parsed: {exc}")
            return
        segs = pd_["segments"]
        left, right = st.columns([1, 1.25], gap="medium")
        with left:
            if d["filename"].lower().endswith(".pdf") and pd_.get("page_count"):
                pg = st.slider("Page", 1, pd_["page_count"], 1, key=f"pg_{d['id']}") if pd_["page_count"] > 1 else 1
                st.image(_page_png(d["path"], d["sha256"] or "", pg), width="stretch")
            else:
                outline = "".join(
                    f'<div style="font-weight:{700 if s["section"] == s["text"] else 400};'
                    f'margin:{"10px 0 3px" if s["section"] == s["text"] else "2px 0"};font-size:.82rem;'
                    f'color:{T.INK if s["section"] == s["text"] else "#334155"}">{U.esc(s["text"])}</div>'
                    for s in segs[:120])
                U.md(f'<div style="background:#fff;border:1px solid #e3e9f1;border-radius:8px;padding:22px 26px;'
                     f'max-height:620px;overflow:auto;box-shadow:0 18px 30px -26px rgba(15,23,42,.5)">{outline}</div>')
        with right:
            q = st.text_input("Search text", key=f"q_{d['id']}", placeholder="Filter segments…")
            df = pd.DataFrame([{"#": s["index"], "Page": s["page"] or "", "Text": s["text"], "Section": s["section"]}
                               for s in segs])
            if q:
                df = df[df["Text"].str.contains(q, case=False, regex=False)]
            st.caption(f"{len(segs)} addressable segments · {pd_.get('page_count') or '—'} page(s) · every citation "
                       "points to one of these")
            st.dataframe(df, hide_index=True, width="stretch", height=560,
                         column_config={"Text": st.column_config.TextColumn(width="large")})
        if st.button("Remove document from workspace", key=f"rm_{d['id']}", type="tertiary",
                     icon=":material/delete:"):
            _confirm_remove(d)


@st.dialog("Remove document")
def _confirm_remove(d):
    st.write(f"Remove **{d['filename']}** from this workspace? Existing assessments keep their citations; the next "
             "assessment will no longer include it. The action is recorded in the audit trail.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", width="stretch"):
        st.rerun()
    if c2.button("Remove", type="primary", width="stretch"):
        D.db().remove_document(d["id"])
        st.session_state.pop("doc_sel", None)
        st.rerun()


# =============================================================================== REQUIREMENTS
def requirements():
    p = need_project()
    s = need_state()
    reqs = s["requirements"]
    U.page_header("Document Intelligence", "Requirement Extraction",
                  "Every requirement read from the specification, with its machine-readable rule and exact source",
                  U.env_chips(p))
    parsed = [r for r in reqs if r.parse_status == "parsed"]
    U.kpis([("Extracted", len(reqs), "requirement statements", T.TEAL),
            ("Machine-readable", len(parsed), "deterministic rule built", T.BLUE),
            ("Need human interpretation", len(reqs) - len(parsed), "never silently dropped", "#d99a2b"),
            ("Scope-qualified", sum(bool(r.qualifiers or (r.quantity or 0) > 1) for r in reqs),
             "qualifiers / quantities enforced", "#6d5bd0"),
            ("Gemini-assisted", sum(r.extraction_method == "llm" for r in reqs), "verified verbatim if used", T.SLATE)])
    cats = sorted({r.category or "—" for r in reqs})
    c1, c2, c3 = st.columns([1.6, 1, 1])
    pick = c1.pills("Category", cats, selection_mode="multi", default=cats, key="rq_cat")
    status = c2.segmented_control("Status", ["All", "Machine-readable", "Needs review"], default="All",
                                  key="rq_status")
    q = c3.text_input("Search", placeholder="ID, text, parameter…", key="rq_q")
    view = st.segmented_control("View", ["Cards", "Table"], default="Cards", key="rq_view",
                                label_visibility="collapsed")
    out = [r for r in reqs if (r.category or "—") in (pick or [])]
    if status == "Machine-readable":
        out = [r for r in out if r.parse_status == "parsed"]
    elif status == "Needs review":
        out = [r for r in out if r.parse_status != "parsed"]
    if q:
        out = [r for r in out if q.lower() in f"{r.requirement_id} {r.text} {r.parameter_key}".lower()]
    if not out:
        U.empty_state("⌕", "No requirements match these filters")
        return
    if view == "Table":
        st.dataframe(pd.DataFrame([{"ID": r.requirement_id, "Category": r.category, "Rule": r.expected_display,
                                    "Parameter": r.parameter_key, "Status": r.parse_status, "Text": r.text,
                                    "Source": f"{r.source.filename} · p.{r.source.page}" if r.source.page
                                    else r.source.filename, "Section": r.source.section,
                                    "Method": r.extraction_method} for r in out]),
                     hide_index=True, width="stretch", height=560)
        return
    cols = st.columns(2, gap="medium")
    for i, r in enumerate(out):
        ok = r.parse_status == "parsed"
        chips = f'<span class="tag teal">{U.esc(r.expected_display)}</span>' if ok else \
            '<span class="tag amber">Needs human interpretation</span>'
        for qf in r.qualifiers:
            chips += f' <span class="tag navy">scope: {U.esc(qf)}</span>'
        if r.quantity and r.quantity > 1:
            chips += f' <span class="tag navy">qty ≥ {r.quantity:g}</span>'
        if r.extraction_method == "llm":
            chips += ' <span class="tag">Gemini-assisted</span>'
        loc = " · ".join(x for x in [r.source.filename, f"p.{r.source.page}" if r.source.page else None,
                                      f"§ {r.source.section}" if r.source.section else None] if x)
        note = f'<div class="cc" style="color:#8a5a00;margin-top:6px">{U.esc(r.parse_note)}</div>' if not ok else ""
        with cols[i % 2]:
            U.md(f'<div class="rq" style="{"" if ok else "border-left:3px solid #d99a2b"}"><div class="top">'
                 f'<span class="id">{U.esc(r.requirement_id)}</span><span class="tag">{U.esc(r.category or "—")}'
                 f'{" · " + U.esc(r.parameter_key) if r.parameter_key else ""}</span></div>'
                 f'<div class="tx">{U.esc(r.text)}</div><div class="ft">{chips}</div>'
                 f'<div class="ft" style="margin-top:8px">▤ {U.esc(loc)}</div>{note}</div>')


# =============================================================================== VENDOR COMPARISON
def vendor_comparison():
    p = need_project()
    s = need_state()
    bids = s["bid_summaries"]
    summ = s["job"]["summary"]
    U.page_header("Document Intelligence", "Vendor Comparison",
                  "Normalised commercial scope, hidden exclusions and missing accessories — prices exactly as quoted",
                  U.env_chips(p))
    if not bids:
        U.empty_state("¤", "No quotations analysed", "Upload vendor quotations and run the assessment.")
        return
    cols = st.columns(len(bids), gap="medium")
    for col, b in zip(cols, bids):
        v = summ["vendors"].get(b.vendor_id, {})
        allv = list(b.scope.values()) + list(b.accessories.values())
        inc = sum(x == "Included" for x in allv)
        price = f"{b.currency or ''} {b.total_price:,.0f}" if b.total_price else "Not stated"
        like = ('<span class="tag teal">Like-for-like</span>' if b.price_comparable
                else '<span class="tag amber">Not like-for-like</span>')
        with col:
            U.md(f'<div class="vc"><div style="display:flex;justify-content:space-between;align-items:center">'
                 f'<span class="nm">{U.esc(b.vendor_id)}</span>{like}</div>'
                 f'<div class="pl" style="margin-top:12px">Quoted total (as stated)</div><div class="pr">{U.esc(price)}</div>'
                 f'<div style="display:flex;gap:14px;margin-top:10px;font-size:.78rem;color:{T.SLATE}">'
                 f'<span><b style="color:{T.INK}">{inc}/{len(allv)}</b> scope items included</span>'
                 f'<span><b style="color:{T.INK}">{len(b.exclusions)}</b> exclusions</span>'
                 f'<span><b style="color:{T.INK}">{v.get("readiness_pct", 0):.0f}%</b> overall readiness</span></div>'
                 f'<div class="cc" style="margin-top:8px">{U.esc(b.comparability_note or "All required scope confirmed.")}</div>'
                 f'</div>')
    st.write("")
    a, b_ = st.columns([1.5, 1], gap="medium")
    with a, U.card("scope_mx", "Scope & accessories — side by side",
                   "Normalised against the specification's commercial and accessory requirements"):
        keys = list(dict.fromkeys([k for x in bids for k in x.scope] + [k for x in bids for k in x.accessories]))
        cls_of = {"Included": "VERIFIED_COMPLIANT", "Excluded / not offered": "VERIFIED_NON_COMPLIANT",
                  "Not stated": "EVIDENCE_INSUFFICIENT", "Conflicting": "CONFLICTING_EVIDENCE",
                  "Excluded (hidden)": "VERIFIED_NON_COMPLIANT", "Conflicting (hidden exclusion)": "CONFLICTING_EVIDENCE"}
        head = "".join(f"<th>{U.esc(x.vendor_id)}</th>" for x in bids)
        rows = ""
        for i, k in enumerate(keys):
            if i == len([kk for kk in keys if any(kk in x.scope for x in bids)]):
                rows += f'<tr><td colspan="{len(bids) + 1}" style="background:#f6f8fb;font-size:.68rem;font-weight:700;' \
                        f'letter-spacing:.1em;color:{T.MUTED}">ACCESSORIES</td></tr>'
            cells = ""
            for x in bids:
                val = (x.scope | x.accessories).get(k, "—")
                cells += f"<td>{U.status_dot(cls_of.get(val, 'EVIDENCE_INSUFFICIENT'), val) if val != '—' else '—'}</td>"
            rows += f'<tr><td class="lbl">{U.esc(k)}</td>{cells}</tr>'
        U.md(f'<table class="mx"><tr><th>Scope item</th>{head}</tr>{rows}</table>')
    with b_, U.card("price", "Quoted totals", "As stated in each quotation. No cost is estimated for excluded items."):
        df = pd.DataFrame([{"Vendor": x.vendor_id.replace("VENDOR-", ""), "Total": x.total_price or 0,
                            "Comparable": "Like-for-like" if x.price_comparable else "Not like-for-like"} for x in bids])
        ch = alt.Chart(df).mark_bar(cornerRadius=5, height=30).encode(
            y=alt.Y("Vendor:N", title=None, axis=alt.Axis(labelFontWeight=700, ticks=False, domain=False)),
            x=alt.X("Total:Q", title=None, axis=alt.Axis(format="~s", grid=True)),
            color=alt.Color("Comparable:N", scale=alt.Scale(domain=["Like-for-like", "Not like-for-like"],
                                                            range=[T.TEAL, "#d99a2b"]),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["Vendor", alt.Tooltip("Total:Q", format=",.0f"), "Comparable"])
        txt = ch.mark_text(align="left", dx=6, fontWeight=700, color=T.INK).encode(text=alt.Text("Total:Q", format=",.0f"),
                                                                                    color=alt.value(T.INK))
        st.altair_chart((ch + txt).properties(height=60 * len(bids) + 40), width="stretch")
        for x in bids:
            if x.exclusions:
                with st.expander(f"{x.vendor_id} · {len(x.exclusions)} exclusion statement(s)"):
                    for e in x.exclusions:
                        U.md(f'<div class="src"><div class="src-x">{U.esc(e)}</div></div>')
    st.write("")
    with U.card("bid_tbl", "Commercial findings", "Select a row to open the full evidence trail"):
        fs = [f for f in s["findings"] if f.agent == "OT-BID"]
        vs = sorted({f.vendor_id for f in fs})
        pick = st.pills("Vendor", vs, selection_mode="multi", default=vs, key="bid_v")
        fs = [f for f in fs if f.vendor_id in (pick or [])]
        fs.sort(key=lambda f: (D.TIER_RANK[D.tier(f)], f.vendor_id, f.requirement_id))
        left, right = st.columns([1.2, 1], gap="medium")
        with left:
            fid = D.selectable_table(D.findings_frame(fs), "bid_table", 560,
                                     ["Tier", "Outcome", "Vendor", "Req", "Item", "Observed", "Assurance"])
        with right:
            show_evidence(fid, s)
