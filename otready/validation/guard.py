"""Citation verification and hallucination guard.

Any evidence (from deterministic code or from Gemini) must be traceable to verbatim text at the
cited location of a document that was actually supplied. Anything that is not is rejected.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from ..models import Evidence, ParsedDocument
from .units import NUM, clean_text


def _n(s: str) -> str:
    return re.sub(r"\s+", " ", clean_text(s).lower()).strip()


def verify_evidence(ev: Evidence, docs: dict[str, ParsedDocument]) -> tuple[bool, str]:
    doc = docs.get(ev.doc_id)
    if doc is None:
        return False, f"Cited document '{ev.doc_id}' was not supplied"
    if not ev.excerpt or len(ev.excerpt.strip()) < 3:
        return False, "Empty evidence excerpt"
    target = _n(ev.excerpt)
    candidates = doc.segments
    if ev.segment_index is not None:
        candidates = [s for s in doc.segments if s.index == ev.segment_index]
    elif ev.page is not None:
        candidates = [s for s in doc.segments if s.page == ev.page]
    for seg in candidates:
        if target in _n(seg.text):
            if ev.page is not None and seg.page != ev.page:
                return False, f"Excerpt found but on page {seg.page}, not cited page {ev.page}"
            return True, "ok"
    return False, f"Excerpt not found verbatim at cited location in {doc.filename}"


def numbers_in(text: str) -> set[str]:
    return {m.replace(",", ".") for m in re.findall(NUM, clean_text(text))}


def verify_llm_requirement(candidate: dict, doc: ParsedDocument) -> tuple[bool, str, Optional[int]]:
    """Validate a Gemini-proposed requirement against the source document.

    Returns (accepted, reason, segment_index).
    """
    excerpt = (candidate.get("excerpt") or "").strip()
    if len(excerpt) < 10:
        return False, "No supporting excerpt", None
    target = _n(excerpt)
    seg = next((s for s in doc.segments if target in _n(s.text)), None)
    if seg is None:
        return False, "Excerpt does not exist in the document (possible hallucination)", None
    page = candidate.get("page")
    if page is not None and seg.page is not None and int(page) != seg.page:
        return False, f"Excerpt is on page {seg.page}, model cited page {page}", seg.index
    for key in ("value", "value_max"):
        val = candidate.get(key)
        if val is not None:
            nums = numbers_in(excerpt)
            if not any(abs(float(n) - float(val)) < 1e-9 for n in nums):
                return False, f"Value {val} does not appear in the excerpt (possible hallucination)", seg.index
    rid = candidate.get("requirement_id")
    if rid and not rid.startswith("LLM-") and rid.lower() not in seg.text.lower():
        return False, f"Requirement ID {rid} does not appear in the cited text", seg.index
    return True, "ok", seg.index


def verify_all(evidence: Iterable[Evidence], docs: dict[str, ParsedDocument]) -> list[str]:
    problems = []
    for ev in evidence:
        ok, why = verify_evidence(ev, docs)
        if not ok:
            problems.append(why)
    return problems
