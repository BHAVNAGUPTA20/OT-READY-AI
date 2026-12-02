"""Shared view helpers."""
from __future__ import annotations

import streamlit as st

from ..ui import components as U
from ..ui import data as D


def need_project():
    p = D.project()
    if not p:
        U.empty_state("◈", "No workspace open", "Open the PROJECT ORION evaluation workspace from the sidebar.")
        st.stop()
    return p


def need_state():
    s = D.state()
    if not s:
        U.empty_state("▶", "No assessment yet", "Run an assessment from the sidebar to populate this module.")
        st.stop()
    return s


def show_evidence(finding_id, s, placeholder: str = "Select a row to open its evidence trail."):
    if not finding_id:
        U.empty_state("☰", "Evidence trail", placeholder)
        return
    f = next((x for x in s["findings"] if x.finding_id == finding_id), None)
    if f is None:
        return
    req = D.requirement_map(s).get(f.requirement_id)
    U.evidence_panel(f, req, D.doc_roles(D.project_id()), D.annotations(s["job"]["id"]).get(f.finding_id))
