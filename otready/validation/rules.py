"""Deterministic compliance rules. The LLM never decides compliance; these functions do.

Core safety rule: absence of evidence is NEVER treated as compliance.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..models import Classification, Evidence, Requirement
from .units import ParsedValue, pretty_unit, to_canonical

C = Classification
EPS = 1e-9


@dataclass
class RuleResult:
    classification: Classification
    observed: str
    reasoning: str
    confidence: float
    evidence: list[Evidence] = field(default_factory=list)
    escalation: Optional[str] = None


# ------------------------------------------------------------------ confidence model
def confidence_for(classification: Classification, *, unit_converted: bool = False, synonym_rank: int = 0,
                   llm: bool = False, n_claims: int = 1, nearby_unmatched: int = 0,
                   type_mismatch: bool = False) -> float:
    """Transparent, rule-based confidence that the *classification* is correct.

    The numbers are a starting prior; the evaluation harness measures how well they are calibrated
    (expected calibration error) on the annotated test set rather than assuming it.
    """
    if classification == C.EVIDENCE_INSUFFICIENT:
        c = 0.90 - 0.08 * min(nearby_unmatched, 3)  # unrecognised lines might hold the evidence
        if type_mismatch:
            c = 0.70
    elif classification == C.CONFLICTING_EVIDENCE:
        c = 0.90
    else:
        c = 0.97
        if unit_converted:
            c -= 0.04
        if synonym_rank > 0:
            c -= 0.03
        if n_claims > 1:
            c -= 0.03
    if llm:
        c = min(c, 0.70)
    return round(max(0.05, min(c, 0.99)), 2)


# ------------------------------------------------------------------ helpers
def _same_value(a: ParsedValue, b: ParsedValue) -> bool:
    if a.kind != b.kind:
        return False
    if a.kind in {"number", "range"}:
        la, ha, ua, _ = a.canonical()
        lb, hb, ub, _ = b.canonical()
        return ua == ub and abs((la or 0) - (lb or 0)) < 1e-6 and abs((ha or 0) - (hb or 0)) < 1e-6
    if a.kind == "bool":
        return a.flag == b.flag
    if a.kind == "list":
        return set(a.items) == set(b.items)
    return a.raw.strip().lower() == b.raw.strip().lower()


def distinct_values(values: list[ParsedValue]) -> list[ParsedValue]:
    out: list[ParsedValue] = []
    for v in values:
        if not any(_same_value(v, o) for o in out):
            out.append(v)
    return out


def evaluate(req: Requirement, claims: list, nearby_unmatched: int = 0) -> RuleResult:
    """Evaluate one requirement against all claims (``extract.Claim``) for one vendor."""
    expected = req.expected_display
    if req.parse_status != "parsed" or req.operator is None:
        return RuleResult(C.EVIDENCE_INSUFFICIENT, "—",
                          f"Requirement could not be parsed deterministically ({req.parse_note}); "
                          "automatic comparison is not possible.", 0.5, escalation="Unparsed requirement")
    if not claims:
        return RuleResult(C.EVIDENCE_INSUFFICIENT, "Not stated",
                          "No statement addressing this requirement was found in the vendor's submission. "
                          "Missing evidence is not treated as compliance.",
                          confidence_for(C.EVIDENCE_INSUFFICIENT, nearby_unmatched=nearby_unmatched),
                          escalation="Missing evidence")
    llm = any(getattr(c, "method", "deterministic") == "llm" for c in claims)
    evidence = [c.evidence for c in claims]
    uniq = distinct_values([c.value for c in claims])
    if len(uniq) > 1:
        shown = "; ".join(f"'{c.value.raw}' ({c.evidence.filename}, {_loc(c.evidence)})" for c in claims)
        return RuleResult(C.CONFLICTING_EVIDENCE, " vs ".join(v.raw for v in uniq),
                          f"The vendor states different values for the same parameter: {shown}.",
                          confidence_for(C.CONFLICTING_EVIDENCE, llm=llm), evidence,
                          escalation="Conflicting statements within submission")
    claim = claims[0]
    v: ParsedValue = claim.value
    rank = min(getattr(c, "synonym_rank", 0) for c in claims)
    op = req.operator

    if op in {"present", "included", "submitted"}:
        if v.kind != "bool":
            return _mismatch(expected, v, evidence, "a yes/no statement")
        flag = v.flag
        if flag == "yes":
            return RuleResult(C.VERIFIED_COMPLIANT, v.raw, f"Submission states '{v.raw}'.",
                              confidence_for(C.VERIFIED_COMPLIANT, synonym_rank=rank, llm=llm, n_claims=len(claims)),
                              evidence)
        if flag in {"no", "optional"}:
            why = "offered only as an option / at additional cost" if flag == "optional" else "stated as not provided"
            return RuleResult(C.VERIFIED_NON_COMPLIANT, v.raw, f"Item is {why} ('{v.raw}').",
                              confidence_for(C.VERIFIED_NON_COMPLIANT, synonym_rank=rank, llm=llm, n_claims=len(claims)),
                              evidence)
        if flag == "pending":
            return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw,
                              f"Vendor defers this ('{v.raw}'); it cannot be verified from the submission.",
                              confidence_for(C.EVIDENCE_INSUFFICIENT), evidence, escalation="Evidence deferred by vendor")
        return _mismatch(expected, v, evidence, "a yes/no statement")

    # numeric operators
    r_lo, r_canon, r_dim = to_canonical(req.value, req.unit) if req.value is not None else (None, None, None)
    r_hi = to_canonical(req.value_max, req.unit)[0] if req.value_max is not None else None
    if v.kind not in {"number", "range"}:
        return _mismatch(expected, v, evidence, "a numeric value")
    v_lo, v_hi, v_canon, v_dim = v.canonical()
    if v_canon != r_canon:
        return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw,
                          f"Units are not comparable (requirement in {pretty_unit(req.unit)}, submission in {pretty_unit(v.unit)}). "
                          "No conversion was assumed.", confidence_for(C.EVIDENCE_INSUFFICIENT, type_mismatch=True),
                          evidence, escalation="Unit mismatch")
    converted = (v.unit or "").lower() != (req.unit or "").lower()
    conf = lambda cl: confidence_for(cl, unit_converted=converted, synonym_rank=rank, llm=llm, n_claims=len(claims))

    if op in {"min", "max", "eq"}:
        if v.kind == "range":
            return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw,
                              "A range was stated where a single value was required; the applicable value is "
                              "ambiguous.", confidence_for(C.EVIDENCE_INSUFFICIENT, type_mismatch=True), evidence,
                              escalation="Ambiguous value")
        ok = (v_lo >= r_lo - EPS) if op == "min" else (v_lo <= r_lo + EPS) if op == "max" else abs(v_lo - r_lo) < 1e-6
        cl = C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT
        rel = {"min": "at least", "max": "at most", "eq": "equal to"}[op]
        return RuleResult(cl, v.raw, f"Stated value {v.raw} {'meets' if ok else 'does not meet'} the requirement "
                          f"of {rel} {req.value:g} {pretty_unit(req.unit)}".strip() + ".",
                          conf(cl), evidence)
    if op == "covers":
        if v.kind != "range":
            return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw, "A single value was stated where a range was required.",
                              confidence_for(C.EVIDENCE_INSUFFICIENT, type_mismatch=True), evidence,
                              escalation="Ambiguous value")
        ok = v_lo <= r_lo + EPS and v_hi >= r_hi - EPS
        cl = C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT
        return RuleResult(cl, v.raw, f"Offered range {v.raw} {'covers' if ok else 'does not cover'} the required "
                          f"{req.value:g}–{req.value_max:g} {pretty_unit(req.unit)}.", conf(cl), evidence)
    if op == "within":
        hi = v_hi if v_hi is not None else v_lo
        ok = v_lo >= r_lo - EPS and hi <= r_hi + EPS
        cl = C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT
        return RuleResult(cl, v.raw, f"Stated {v.raw} {'lies' if ok else 'does not lie'} within "
                          f"{req.value:g}–{req.value_max:g} {pretty_unit(req.unit)}.", conf(cl), evidence)
    return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw, f"Unsupported operator '{op}'.", 0.5, evidence,
                      escalation="Unsupported rule")


def _mismatch(expected: str, v: ParsedValue, evidence: list[Evidence], wanted: str) -> RuleResult:
    return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw,
                      f"The submission's statement '{v.raw}' is not {wanted}; it cannot be compared with "
                      f"'{expected}' automatically.", confidence_for(C.EVIDENCE_INSUFFICIENT, type_mismatch=True),
                      evidence, escalation="Statement not machine-comparable")


def _loc(e: Evidence) -> str:
    return ", ".join(x for x in [f"p.{e.page}" if e.page else None, e.section] if x) or "n/a"
