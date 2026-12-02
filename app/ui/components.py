"""Reusable presentation components. Every piece of document-, vendor- or user-supplied text is escaped
(audit fix S-06 is preserved: never interpolate raw text into HTML)."""
from __future__ import annotations

import html
from typing import Iterable, Optional

import altair as alt
import pandas as pd
import streamlit as st

from . import theme as T


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def md(html_str: str) -> None:
    st.markdown(html_str, unsafe_allow_html=True)


# ------------------------------------------------------------------------- headers
def page_header(eyebrow: str, title: str, subtitle: str = "", chips: Iterable[tuple[str, str]] = ()) -> None:
    chip_html = "".join(f'<span class="chip"><span class="dot" style="background:{c}"></span>{esc(t)}</span>'
                        for t, c in chips)
    md(f'<div class="ph"><div><div class="eyebrow">{esc(eyebrow)}</div><h1>{esc(title)}</h1>'
       f'<div class="sub">{esc(subtitle)}</div></div><div class="chips">{chip_html}</div></div>')


def env_chips(project: Optional[dict]) -> list[tuple[str, str]]:
    chips = [("Evaluation Workspace", T.TEAL)]
    if project and project.get("is_synthetic"):
        chips.append(("Illustrative Dataset", "#d99a2b"))
    return chips


def card(key: str, title: str = "", caption: str = ""):
    """A white card container; use as a context manager."""
    c = st.container(key=f"card_{key}")
    if title:
        c.markdown(f'<div class="ct">{esc(title)}</div><div class="cc">{esc(caption)}</div>', unsafe_allow_html=True)
    return c


# ------------------------------------------------------------------------- KPIs
def kpis(items: list[tuple]) -> None:
    """items: (label, value, sub, accent_colour)"""
    cells = "".join(
        f'<div class="kpi" style="--accent:{a}"><div class="l">{esc(l)}</div><div class="v">{esc(v)}</div>'
        f'<div class="s">{esc(s)}</div></div>' for l, v, s, a in items)
    md(f'<div class="kpis">{cells}</div>')


# ------------------------------------------------------------------------- badges
def cls_badge(cls: str) -> str:
    c = T.OUTCOME.get(cls, "#64748b")
    return f'<span class="badge cls" style="background:{c}">{esc(T.OUTCOME_LABEL.get(cls, cls))}</span>'


def assurance_badge(level: str) -> str:
    label, fg, bg, border, icon = T.ASSURANCE.get(level, (level, "#334155", "#f1f5f9", "#cbd5e1", "•"))
    return (f'<span class="badge" style="color:{fg};background:{bg};border-color:{border}" '
            f'title="Assurance level">{icon} {esc(label)}</span>')


def tier_badge(tier: str) -> str:
    c = T.TIER.get(tier, "#64748b")
    return f'<span class="badge" style="color:{c};background:{c}14;border-color:{c}55">{esc(tier)}</span>'


def status_dot(cls: str, text: Optional[str] = None) -> str:
    return (f'<span class="st"><i style="background:{T.OUTCOME.get(cls, "#94a3b8")}"></i>'
            f'{esc(text or T.OUTCOME_LABEL.get(cls, cls))}</span>')


# ------------------------------------------------------------------------- notices & empty states
def notice(text: str, kind: str = "warn") -> None:
    md(f'<div class="notice {"info" if kind == "info" else ""}">{esc(text)}</div>')


def empty_state(icon: str, title: str, subtitle: str = "") -> None:
    md(f'<div class="empty"><div class="i">{esc(icon)}</div><div class="t">{esc(title)}</div>'
       f'<div class="s">{esc(subtitle)}</div></div>')


def insight(color: str, title: str, text: str) -> str:
    return (f'<div class="insight"><div class="bar" style="background:{color}"></div><div>'
            f'<div class="tt">{esc(title)}</div><div class="tx">{esc(text)}</div></div></div>')


def timeline(items: list[tuple[str, str]]) -> None:
    if not items:
        empty_state("◷", "No activity yet")
        return
    md('<div class="tl">' + "".join(f'<div class="tl-i"><div class="a">{esc(a)}</div><div class="m">{esc(m)}</div></div>'
                                    for a, m in items) + "</div>")


def stepper(steps: list[dict]) -> None:
    color = {"completed": T.TEAL, "partial": "#d99a2b", "failed": "#d64545", "running": T.BLUE}
    parts = []
    for i, s in enumerate(steps):
        c = color.get(s.get("status"), "#94a3b8")
        mark = "✓" if s.get("status") == "completed" else ("!" if s.get("status") in ("partial", "failed") else "…")
        parts.append(f'<div class="s"><div class="c" style="background:{c}">{mark}</div>'
                     f'<div class="n">{esc(s.get("step"))}</div></div>')
        if i < len(steps) - 1:
            parts.append('<div class="ln"></div>')
    md('<div class="step">' + "".join(parts) + "</div>")


# ------------------------------------------------------------------------- evidence panel
def evidence_panel(f, requirement=None, roles: Optional[dict] = None, annotations: Optional[list] = None) -> None:
    """The key differentiator: full traceability for one finding."""
    roles = roles or {}
    ids = " · ".join(x for x in [f"Requirement {f.requirement_id}", f"Vendor {f.vendor_id}" if f.vendor_id else None,
                                  f"Agent {f.agent}", f"Finding {f.finding_id}"] if x)
    eng = ('<span class="tag amber">Qualified engineering review required</span>' if f.requires_engineering_review
           else "")
    machine = ""
    if f.machine_classification and f.machine_classification != f.classification:
        machine = (f'<span class="tag">Machine said: {esc(T.OUTCOME_LABEL[f.machine_classification.value])}</span>')
    carried = f'<span class="tag navy">Review carried from {esc(f.review_carried_from)}</span>' \
        if f.review_carried_from else ""
    conf_pct = int(round(f.confidence * 100))
    head = (f'<div class="ev-head"><div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">'
            f'{cls_badge(f.classification.value)} {assurance_badge(f.assurance_level.value)} {eng} {machine} {carried}</div>'
            f'<div class="t">{esc(f.title)}</div><div class="ids mono">{esc(ids)}</div></div>')
    req_txt = requirement.text if requirement is not None else (f.expected_value or "—")
    grid = (f'<div class="ev-grid">'
            f'<div class="ev-cell"><div class="k">Expected (requirement)</div><div class="v">{esc(f.expected_value or "—")}</div></div>'
            f'<div class="ev-cell"><div class="k">Observed (vendor response)</div><div class="v">{esc(f.observed_value or "—")}</div></div>'
            f'</div><div class="ev-grid">'
            f'<div class="ev-cell"><div class="k">Confidence in classification</div><div class="v">{conf_pct}%</div>'
            f'<div class="conf"><div style="width:{conf_pct}%"></div></div></div>'
            f'<div class="ev-cell"><div class="k">Human review</div><div class="v">{esc(f.human_review_status.value.replace("_", " ").title())}</div>'
            f'<div style="color:#64748b;font-size:.75rem;margin-top:3px">{esc((f.escalation_reason or "").capitalize())}</div></div></div>')
    srcs = []
    for e in f.evidence:
        role = roles.get(e.doc_id, "")
        is_req = role == "specification"
        loc = " · ".join(x for x in [f"page {e.page}" if e.page else None, f"§ {e.section}" if e.section else None] if x)
        ver = ('<span class="tag teal">✓ verified verbatim</span>' if e.verified
               else '<span class="tag red">not verified</span>')
        kind = "Specification" if is_req else ({"vendor_technical": "Vendor technical submission",
                                                "vendor_quotation": "Vendor quotation", "infra_gas": "Medical gas package",
                                                "infra_electrical": "Electrical package"}.get(role, "Source document"))
        srcs.append(f'<div class="src {"req" if is_req else ""}"><div class="src-h"><span><b>{esc(e.filename)}</b> · '
                    f'{esc(loc or "location n/a")}</span><span><span class="tag">{esc(kind)}</span> {ver}</span></div>'
                    f'<div class="src-x">{esc(e.excerpt)}</div></div>')
    if not srcs:
        srcs.append('<div class="notice">No document statement was found for this item. Missing evidence is '
                    'never treated as compliance.</div>')
    ann = ""
    if annotations:
        ann = '<div class="k">Reviewer actions</div>' + "".join(
            f'<div class="ev-reason">• {esc(a)}</div>' for a in annotations)
    body = (f'<div class="ev-body"><div class="k">Requirement</div><div class="ev-reason">{esc(req_txt)}</div>'
            f'<div class="k">Reasoning (deterministic rule)</div><div class="ev-reason">{esc(f.reasoning)}</div>'
            f'<div class="k">Evidence trail ({len(f.evidence)})</div>{"".join(srcs)}{ann}</div>')
    md(f'<div class="ev">{head}{grid}{body}</div>')


# ------------------------------------------------------------------------- charts
def donut(values: dict[str, float], colors: dict[str, str], center: str, sub: str, height: int = 210):
    df = pd.DataFrame({"k": list(values), "v": list(values.values())})
    df = df[df.v > 0]
    if df.empty:
        df = pd.DataFrame({"k": ["none"], "v": [1]})
        colors = {"none": "#e2e8f0"}
    base = alt.Chart(df).encode(theta=alt.Theta("v:Q", stack=True),
                                color=alt.Color("k:N", scale=alt.Scale(domain=list(colors), range=list(colors.values())),
                                                legend=None),
                                tooltip=[alt.Tooltip("k:N", title=""), alt.Tooltip("v:Q", title="Count")])
    ring = base.mark_arc(innerRadius=height * 0.31, outerRadius=height * 0.44, cornerRadius=3, padAngle=0.015)
    t1 = alt.Chart(pd.DataFrame({"t": [center]})).mark_text(fontSize=height * 0.13, fontWeight=800, color=T.INK, dy=-6) \
        .encode(text="t:N")
    t2 = alt.Chart(pd.DataFrame({"t": [sub]})).mark_text(fontSize=11, color=T.MUTED, dy=height * 0.09).encode(text="t:N")
    return (ring + t1 + t2).properties(height=height)


def legend_html(items: dict[str, str], counts: Optional[dict] = None) -> str:
    return "".join(f'<div style="display:flex;justify-content:space-between;font-size:.8rem;padding:3px 0">'
                   f'<span class="st"><i style="background:{c}"></i>{esc(k)}</span>'
                   f'<b style="color:{T.INK}">{esc((counts or {}).get(k, ""))}</b></div>' for k, c in items.items())


def csv_safe(df: pd.DataFrame) -> pd.DataFrame:
    """Audit fix S-08 (kept): neutralise spreadsheet formula injection in exports."""
    return df.map(lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v)
