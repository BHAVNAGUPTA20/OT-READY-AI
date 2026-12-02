"""Visual identity: design tokens, global CSS and the Altair chart theme."""
from __future__ import annotations

import altair as alt
import streamlit as st

# ----------------------------------------------------------------------------- design tokens
NAVY = "#0b1424"
NAVY_2 = "#13213a"
INK = "#0f172a"
SLATE = "#475569"
MUTED = "#64748b"
LINE = "#e2e8f0"
TEAL = "#0d9488"
TEAL_BRIGHT = "#2dd4bf"
BLUE = "#2563eb"

# outcome palette (restrained; risk colours used only for risk)
OUTCOME = {
    "VERIFIED_COMPLIANT": "#0f9f8f",
    "VERIFIED_NON_COMPLIANT": "#d64545",
    "EVIDENCE_INSUFFICIENT": "#d99a2b",
    "CONFLICTING_EVIDENCE": "#6d5bd0",
}
OUTCOME_LABEL = {
    "VERIFIED_COMPLIANT": "Compliant",
    "VERIFIED_NON_COMPLIANT": "Non-compliant",
    "EVIDENCE_INSUFFICIENT": "Evidence gap",
    "CONFLICTING_EVIDENCE": "Conflicting",
}
ASSURANCE = {  # label, fg, bg, border, icon
    "MACHINE_ASSESSED": ("Machine-assessed", "#475569", "#f1f5f9", "#cbd5e1", "◇"),
    "EVIDENCE_VERIFIED": ("Evidence-verified", "#0f766e", "#e6f7f5", "#99e0d6", "◆"),
    "HUMAN_APPROVED": ("Human-approved", "#ffffff", "#0b1f3a", "#0b1f3a", "✔"),
    "HUMAN_OVERRIDDEN": ("Human-overridden", "#8a4b00", "#fff4e0", "#f3c27a", "✎"),
    "HUMAN_REJECTED": ("Human-rejected", "#a32727", "#fdeceb", "#f2b5b2", "✕"),
}
TIER = {  # display severity derived from classification
    "Critical": "#d64545", "High": "#6d5bd0", "Moderate": "#d99a2b", "Assured": "#0f9f8f",
}

FONT = "Inter, 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {{ font-family: {FONT}; }}
.block-container {{ padding-top: 1.3rem; padding-bottom: 3rem; max-width: 1480px; }}
[data-testid="stHeader"] {{ background: transparent; height: 2.4rem; }}
[data-testid="stAppDeployButton"], #MainMenu, [data-testid="stStatusWidget"] {{ visibility: hidden; }}
h1, h2, h3, h4 {{ color: {INK}; letter-spacing: -0.015em; font-weight: 700; }}
h3 {{ font-size: 1.05rem !important; }}
[data-testid="stMain"] p, [data-testid="stMain"] li {{ color: #1e293b; }}

/* ------------------------------------------------------------ sidebar */
[data-testid="stSidebar"] {{ background: radial-gradient(120% 60% at 0% 0%, #16294a 0%, {NAVY} 55%) !important;
  border-right: 1px solid #1b2a44; }}
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {{ padding-bottom: .2rem; }}
[data-testid="stSidebarNav"] {{ padding-top: .25rem; }}
[data-testid="stNavSectionHeader"] {{ color: #64748b !important; font-size: .66rem !important; font-weight: 700 !important;
  letter-spacing: .14em; text-transform: uppercase; margin-top: .9rem !important; }}
[data-testid="stSidebarNavLink"] {{ border-radius: 8px; margin: 1px 6px; padding: .32rem .6rem !important; transition: all .15s ease; }}
[data-testid="stSidebarNavLink"] p {{ color: #b8c4d6 !important; font-size: .86rem; font-weight: 500; }}
[data-testid="stSidebarNavLink"][aria-current="page"] p {{ color: #ffffff !important; font-weight: 650; }}
[data-testid="stNavSectionHeader"] p {{ color: #5b6b83 !important; font-size: .66rem !important; font-weight: 700 !important;
  letter-spacing: .14em; text-transform: uppercase; }}
[data-testid="stSidebarNavLink"]:hover {{ background: rgba(45,212,191,.08) !important; }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: linear-gradient(90deg, rgba(45,212,191,.18), rgba(45,212,191,.04)) !important;
  box-shadow: inset 3px 0 0 {TEAL_BRIGHT}; }}

[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"] {{ color: #7dd3c8 !important; }}
[data-testid="stSidebar"] label, [data-testid="stSidebar"] .stMarkdown p, [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p
  {{ color: #94a3b8 !important; }}
[data-testid="stSidebar"] .stButton button {{ background: linear-gradient(135deg, #14b8a6, #0d9488); color: #fff !important; border: 0;
  font-weight: 600; box-shadow: 0 6px 18px -8px rgba(20,184,166,.7); }}
[data-testid="stSidebar"] .stButton button:hover {{ filter: brightness(1.07); }}
[data-testid="stSidebar"] [data-baseweb="select"] > div {{ background: #13213a; border-color: #23395f; }}
[data-testid="stSidebar"] [data-baseweb="select"] * {{ color: #e2e8f0 !important; }}
.sb-env {{ border: 1px solid #22385c; background: rgba(19,33,58,.7); border-radius: 10px; padding: 10px 12px; margin: 4px 0 8px 0; }}
.sb-env .k {{ color: #64748b; font-size: .62rem; letter-spacing: .12em; text-transform: uppercase; font-weight: 700; }}
.sb-env .v {{ color: #e2e8f0; font-size: .8rem; font-weight: 600; margin-bottom: 4px; }}
.sb-foot {{ color: #64748b; font-size: .7rem; line-height: 1.45; border-top: 1px solid #1e2f4d; padding-top: 10px; margin-top: 8px; }}
.sb-foot b {{ color: #fbbf24; font-weight: 600; }}

/* ------------------------------------------------------------ page header */
.ph {{ display:flex; justify-content:space-between; align-items:flex-end; margin: .2rem 0 1.1rem 0; gap: 16px; }}
.ph .eyebrow {{ color: {TEAL}; font-size: .7rem; font-weight: 700; letter-spacing: .16em; text-transform: uppercase; }}
.ph h1 {{ font-size: 1.65rem; margin: .1rem 0 .15rem 0; padding: 0; }}
.ph .sub {{ color: {MUTED}; font-size: .92rem; max-width: 860px; }}
.chips {{ display:flex; gap:6px; flex-wrap: wrap; justify-content: flex-end; }}
.chip {{ display:inline-flex; align-items:center; gap:6px; border:1px solid {LINE}; background:#fff; color:{SLATE};
  border-radius:999px; padding:3px 10px; font-size:.72rem; font-weight:600; white-space: nowrap; }}
.chip .dot {{ width:7px; height:7px; border-radius:50%; display:inline-block; }}

/* ------------------------------------------------------------ hero */
.hero {{ position:relative; overflow:hidden; border-radius:18px; padding:26px 30px; color:#fff;
  background: radial-gradient(90% 140% at 100% 0%, rgba(45,212,191,.28) 0%, rgba(45,212,191,0) 55%),
              linear-gradient(125deg, #0b1424 0%, #12284a 55%, #173a63 100%);
  box-shadow: 0 20px 40px -24px rgba(11,20,36,.65); margin-bottom: 18px; }}
.hero:after {{ content:""; position:absolute; inset:0; background-image: linear-gradient(rgba(255,255,255,.035) 1px, transparent 1px),
  linear-gradient(90deg, rgba(255,255,255,.035) 1px, transparent 1px); background-size: 28px 28px; pointer-events:none; }}
.hero .eyebrow {{ color:#5eead4; font-size:.7rem; letter-spacing:.18em; font-weight:700; text-transform:uppercase; }}
.hero h1 {{ color:#fff; font-size:1.9rem; margin:.25rem 0 .2rem 0; padding:0; }}
.hero .sub {{ color:#b6c4d8; font-size:.95rem; }}
.hero .meta {{ display:flex; gap:22px; margin-top:16px; flex-wrap:wrap; position:relative; z-index:2; }}
.hero .meta div {{ font-size:.72rem; color:#8fa3bf; text-transform:uppercase; letter-spacing:.1em; }}
.hero .meta b {{ display:block; color:#e2e8f0; font-size:.92rem; letter-spacing:0; text-transform:none; margin-top:2px; }}
.hero-badges {{ position:absolute; top:22px; right:26px; display:flex; gap:6px; z-index:2; flex-wrap: wrap; justify-content:flex-end; max-width: 50%; }}
.hb {{ border:1px solid rgba(148,163,184,.35); background:rgba(15,23,42,.35); color:#cbd5e1; border-radius:999px; padding:3px 10px; font-size:.7rem; font-weight:600; }}
.hb.teal {{ border-color: rgba(45,212,191,.55); color:#99f6e4; }}
.hb.amber {{ border-color: rgba(251,191,36,.5); color:#fde68a; }}

/* ------------------------------------------------------------ cards & KPIs */
.card {{ background:#fff; border:1px solid #e6ebf2; border-radius:14px; padding:16px 18px; box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 8px 24px -18px rgba(15,23,42,.25); }}
.card h4 {{ margin:0 0 2px 0; font-size:.95rem; }}
.card .cap {{ color:{MUTED}; font-size:.78rem; margin-bottom:8px; }}
.kpis {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(108px, 1fr)); gap:12px; margin-bottom: 16px; }}
.kpi {{ background:#fff; border:1px solid #e6ebf2; border-radius:14px; padding:13px 13px 11px 15px; position:relative; overflow:hidden;
  box-shadow: 0 1px 2px rgba(15,23,42,.04); transition: transform .15s ease, box-shadow .15s ease; }}
.kpi:hover {{ transform: translateY(-2px); box-shadow: 0 12px 24px -16px rgba(15,23,42,.35); }}
.kpi:before {{ content:""; position:absolute; left:0; top:0; bottom:0; width:3px; background: var(--accent, {TEAL}); }}
.kpi .l {{ color:{MUTED}; font-size:.68rem; font-weight:700; text-transform:uppercase; letter-spacing:.09em; }}
.kpi .v {{ color:{INK}; font-size:1.65rem; font-weight:800; letter-spacing:-.02em; line-height:1.15; margin-top:4px; }}
.kpi .s {{ color:{MUTED}; font-size:.74rem; margin-top:2px; }}

/* ------------------------------------------------------------ badges */
.badge {{ display:inline-flex; align-items:center; gap:5px; border-radius:6px; padding:2px 8px; font-size:.72rem; font-weight:700;
  border:1px solid transparent; white-space:nowrap; letter-spacing:.01em; }}
.cls {{ color:#fff; }}
.mono {{ font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace; }}

/* ------------------------------------------------------------ evidence panel */
.ev {{ background:#fff; border:1px solid #e3e9f1; border-radius:16px; overflow:hidden; box-shadow: 0 16px 36px -28px rgba(15,23,42,.45); }}
.ev-head {{ padding:16px 20px; border-bottom:1px solid #edf1f6; background: linear-gradient(180deg,#fbfcfe,#fff); }}
.ev-head .t {{ font-size:1.08rem; font-weight:700; color:{INK}; margin: 4px 0 6px 0; }}
.ev-head .ids {{ color:{MUTED}; font-size:.75rem; }}
.ev-grid {{ display:grid; grid-template-columns: 1fr 1fr; gap:0; border-bottom:1px solid #edf1f6; }}
.ev-cell {{ padding:12px 20px; border-right:1px solid #edf1f6; }}
.ev-cell:last-child {{ border-right:0; }}
.ev-cell .k {{ color:{MUTED}; font-size:.66rem; font-weight:700; text-transform:uppercase; letter-spacing:.1em; }}
.ev-cell .v {{ color:{INK}; font-size:.98rem; font-weight:600; margin-top:3px; }}
.ev-body {{ padding: 14px 20px; }}
.ev-body .k {{ color:{MUTED}; font-size:.66rem; font-weight:700; text-transform:uppercase; letter-spacing:.1em; margin: 6px 0 4px 0; }}
.ev-reason {{ color:#1e293b; font-size:.88rem; line-height:1.5; }}
.src {{ border:1px solid #dbe4ee; border-radius:12px; margin:10px 0; overflow:hidden; }}
.src-h {{ display:flex; justify-content:space-between; align-items:center; gap:8px; background:#f6f8fb; padding:7px 12px; font-size:.76rem; color:{SLATE}; }}
.src-h b {{ color:{INK}; }}
.src-x {{ padding:10px 14px; font-family:'JetBrains Mono', ui-monospace, Menlo, monospace; font-size:.8rem; color:#0f172a;
  background: linear-gradient(90deg, rgba(45,212,191,.09), rgba(45,212,191,0) 60%); border-left:3px solid {TEAL_BRIGHT}; white-space:pre-wrap; }}
.src.req .src-x {{ border-left-color:#94a3b8; background: #fafbfc; }}
.conf {{ height:6px; background:#edf1f6; border-radius:999px; overflow:hidden; margin-top:6px; }}
.conf > div {{ height:100%; border-radius:999px; background: linear-gradient(90deg,#14b8a6,#0d9488); }}

/* ------------------------------------------------------------ misc */
.insight {{ display:flex; gap:12px; padding:12px 14px; border-radius:12px; background:#fff; border:1px solid #e6ebf2; margin-bottom:9px; }}
.insight .bar {{ width:4px; border-radius:4px; flex: 0 0 4px; }}
.insight .tt {{ font-weight:700; color:{INK}; font-size:.9rem; }}
.insight .tx {{ color:#334155; font-size:.84rem; line-height:1.45; margin-top:2px; }}
.tl {{ position:relative; padding-left:18px; }}
.tl:before {{ content:""; position:absolute; left:5px; top:4px; bottom:4px; width:2px; background:#e2e8f0; }}
.tl-i {{ position:relative; padding: 0 0 12px 8px; }}
.tl-i:before {{ content:""; position:absolute; left:-17px; top:4px; width:10px; height:10px; border-radius:50%; background:#fff; border:2px solid {TEAL}; }}
.tl-i .a {{ font-size:.82rem; font-weight:600; color:{INK}; }}
.tl-i .m {{ font-size:.72rem; color:{MUTED}; }}
.empty {{ text-align:center; padding:46px 20px; border:1.5px dashed #cfd9e5; border-radius:16px; background:#fbfcfe; }}
.empty .i {{ font-size:2rem; color:#94a3b8; }}
.empty .t {{ font-weight:700; color:{INK}; margin-top:6px; }}
.empty .s {{ color:{MUTED}; font-size:.88rem; margin-top:4px; }}
.notice {{ border:1px solid #f3d9a4; background:#fffaf0; color:#7a5200; border-radius:12px; padding:10px 14px; font-size:.82rem; }}
.notice.info {{ border-color:#cfe3f7; background:#f5f9fe; color:#1e3a5f; }}
.rq {{ background:#fff; border:1px solid #e6ebf2; border-radius:12px; padding:12px 14px; margin-bottom:10px; }}
.rq .top {{ display:flex; justify-content:space-between; align-items:center; gap:8px; }}
.rq .id {{ font-family:'JetBrains Mono',monospace; font-weight:600; font-size:.8rem; color:{TEAL}; }}
.rq .tx {{ color:#1e293b; font-size:.88rem; margin:6px 0 8px 0; line-height:1.45; }}
.rq .ft {{ display:flex; gap:6px; flex-wrap:wrap; align-items:center; color:{MUTED}; font-size:.72rem; }}
.tag {{ display:inline-block; border-radius:6px; background:#f1f5f9; color:#334155; padding:2px 7px; font-size:.7rem; font-weight:600; }}
.tag.teal {{ background:#e6f7f5; color:#0f766e; }} .tag.amber {{ background:#fff4e0; color:#8a5a00; }}
.tag.navy {{ background:#e8eef8; color:#1e3a8a; }} .tag.red {{ background:#fdeceb; color:#a32727; }}
.mx {{ width:100%; border-collapse:separate; border-spacing:0; font-size:.82rem; background:#fff; border:1px solid #e6ebf2; border-radius:12px; overflow:hidden; }}
.mx th {{ text-align:left; background:#f6f8fb; color:{SLATE}; font-size:.7rem; text-transform:uppercase; letter-spacing:.08em; padding:9px 12px; border-bottom:1px solid #e6ebf2; }}
.mx td {{ padding:8px 12px; border-bottom:1px solid #f0f3f7; color:#1e293b; }}
.mx tr:last-child td {{ border-bottom:0; }}
.mx td.lbl {{ font-weight:600; color:{INK}; }}
.st {{ display:inline-flex; align-items:center; gap:6px; font-weight:600; font-size:.78rem; }}
.st i {{ width:8px; height:8px; border-radius:50%; display:inline-block; }}
.vc {{ background:#fff; border:1px solid #e6ebf2; border-radius:16px; padding:16px 18px; height:100%; }}
.vc .nm {{ font-weight:800; color:{INK}; font-size:1rem; letter-spacing:-.01em; }}
.vc .pr {{ font-size:1.5rem; font-weight:800; color:{INK}; margin-top:6px; }}
.vc .pl {{ color:{MUTED}; font-size:.72rem; text-transform:uppercase; letter-spacing:.08em; }}
.ring-wrap {{ display:flex; align-items:center; gap:18px; }}
.step {{ display:flex; align-items:center; gap:0; margin: 8px 0 4px 0; flex-wrap: wrap; }}
.step .s {{ display:flex; flex-direction:column; align-items:center; min-width:104px; }}
.step .c {{ width:30px; height:30px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-weight:700; font-size:.8rem; color:#fff; }}
.step .n {{ font-size:.72rem; color:{SLATE}; margin-top:5px; font-weight:600; text-align:center; }}
.step .ln {{ flex:1; height:2px; background:#cbd5e1; min-width:20px; margin-bottom:18px; }}
.rp {{ background:#fff; border:1px solid #e3e9f1; border-radius:6px; padding:46px 56px; box-shadow: 0 30px 60px -40px rgba(15,23,42,.5); max-width: 1000px; margin: 0 auto; }}
.rp .cover {{ border-bottom: 3px solid {NAVY}; padding-bottom: 18px; margin-bottom: 22px; }}
.rp .cover .k {{ color:{TEAL}; font-size:.72rem; font-weight:700; letter-spacing:.18em; text-transform:uppercase; }}
.rp .cover h1 {{ font-size:1.9rem; margin:.3rem 0; }}
.rp h2 {{ font-size:1.15rem; border-bottom:1px solid #e2e8f0; padding-bottom:6px; margin-top:26px; }}
.rp p, .rp li {{ font-size:.9rem; line-height:1.6; }}
.rp .disc {{ font-size:.78rem; color:{MUTED}; border-left:3px solid #cbd5e1; padding-left:10px; }}
[class*="st-key-card"] {{ background:#fff; border:1px solid #e6ebf2 !important; border-radius:16px !important; padding: 16px 18px 10px 18px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 10px 28px -22px rgba(15,23,42,.35); }}
.ct {{ font-weight:700; color:{INK}; font-size:.98rem; letter-spacing:-.01em; }}
.cc {{ color:{MUTED}; font-size:.78rem; margin: 1px 0 8px 0; }}
[data-testid="stDataFrame"] {{ border-radius: 12px; overflow: hidden; border: 1px solid #e6ebf2; }}
[data-testid="stExpander"] {{ border-radius: 12px; background: #fff; }}
[data-testid="stFileUploaderDropzone"] {{ border: 1.5px dashed #9fb3c8; background: linear-gradient(180deg,#fbfdff,#f3f7fb); border-radius:14px; padding: 28px; }}
div[data-testid="stTabs"] button[role="tab"] {{ font-weight:600; }}
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def _altair_theme():
    return {"config": {
        "font": FONT, "background": "transparent",
        "view": {"stroke": "transparent"},
        "axis": {"labelColor": SLATE, "titleColor": MUTED, "labelFontSize": 11, "titleFontSize": 11,
                 "titleFontWeight": 600, "gridColor": "#eef2f7", "domainColor": "#dbe3ed", "tickColor": "#dbe3ed"},
        "legend": {"labelColor": SLATE, "titleColor": MUTED, "labelFontSize": 11, "titleFontSize": 11,
                   "symbolType": "circle", "orient": "bottom", "columns": 4, "labelLimit": 0},
        "title": {"color": INK, "fontSize": 13, "fontWeight": 700, "anchor": "start"},
        "range": {"category": [TEAL, BLUE, "#6d5bd0", "#d99a2b", "#d64545", "#64748b"]},
    }}


try:
    alt.theme.register("otready", enable=True)(_altair_theme)
except Exception:  # older Altair
    alt.themes.register("otready", _altair_theme)
    alt.themes.enable("otready")
