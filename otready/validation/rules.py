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


def evaluate(req: Requirement, claims: list, nearby_unmatched: int = 0,
             partial_policy: str = "insufficient") -> RuleResult:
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
        if flag == "partial":
            return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw,
                              f"The statement '{v.raw}' is affirmative but qualified/limited; the extent of what is "
                              "included cannot be confirmed from the document.", confidence_for(C.EVIDENCE_INSUFFICIENT),
                              evidence, escalation="Qualified or partial statement")
        if flag == "yes":
            scope = _scope_check(req, claims, partial_policy)
            if scope is not None:
                cls, obs, why, esc = scope
                return RuleResult(cls, obs, why, confidence_for(cls), evidence, escalation=esc)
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


def _scope_check(req: Requirement, claims: list, partial_policy: str):
    """Audit fix F1: every qualifier and minimum quantity in the requirement must be evidenced.

    Returns None when the scope is fully evidenced, else (classification, observed, reasoning, escalation).
    """
    have_q = set()
    qty = None
    for c in claims:
        have_q |= set(getattr(c, "qualifiers", []) or [])
        cq = getattr(c, "quantity", None)
        if cq is not None:
            qty = cq if qty is None else min(qty, cq)
    missing = [q for q in req.qualifiers if q not in have_q]
    if missing:
        stated = [q for q in req.qualifiers if q in have_q]
        if stated:
            cls = C.VERIFIED_NON_COMPLIANT if partial_policy == "non_compliant" else C.EVIDENCE_INSUFFICIENT
            why = (f"The requirement covers {' + '.join(req.qualifiers)}; the submission evidences only "
                   f"{' + '.join(stated)}. Not evidenced: {', '.join(missing)}.")
            return cls, f"{claims[0].value.raw} (covers {', '.join(stated)} only)", why, "Partial scope offered"
        why = (f"The requirement is limited to/requires {' + '.join(req.qualifiers)}, but the submission does not state "
               f"which applies ('{claims[0].value.raw}'). Scope cannot be verified.")
        return C.EVIDENCE_INSUFFICIENT, claims[0].value.raw, why, "Scope qualifier not evidenced"
    if req.quantity and req.quantity > 1:
        if qty is None:
            return (C.EVIDENCE_INSUFFICIENT, claims[0].value.raw,
                    f"Quantity ≥ {req.quantity:g} is required but no quantity is stated.", "Quantity not stated")
        if qty < req.quantity:
            return (C.VERIFIED_NON_COMPLIANT, f"{claims[0].value.raw} (qty {qty:g})",
                    f"Quantity offered ({qty:g}) is below the required {req.quantity:g}.", None)
    return None


def apply_exclusions(res: RuleResult, exclusions: list) -> tuple[RuleResult, bool]:
    """Combine a rule result with exclusion statements that name the same item (shared by OT-SPEC/OT-BID).

    Returns (result, hidden_exclusion_found)."""
    if not exclusions:
        return res, False
    ex_txt = " | ".join(e.sentence for e in exclusions)
    ev = list(res.evidence) + [e.evidence for e in exclusions]
    if res.classification == C.VERIFIED_COMPLIANT:
        cls, why = C.CONFLICTING_EVIDENCE, (f"Listed as '{res.observed}', but the document's terms/notes contain an "
                                            f"exclusion: \"{ex_txt}\". Hidden or partial exclusion — clarify with vendor.")
    elif res.classification == C.EVIDENCE_INSUFFICIENT and res.observed in ("Not stated", "—"):
        cls, why = C.VERIFIED_NON_COMPLIANT, f"Not listed in the schedule and explicitly excluded: \"{ex_txt}\"."
    else:
        cls, why = res.classification, res.reasoning + f" Also excluded in notes: \"{ex_txt}\"."
    observed = f"{res.observed} / excluded in notes" if res.observed not in ("Not stated", "—") else "Excluded in notes"
    return RuleResult(cls, observed, why, confidence_for(cls), ev, escalation=res.escalation or "Exclusion found"), True


def _mismatch(expected: str, v: ParsedValue, evidence: list[Evidence], wanted: str) -> RuleResult:
    return RuleResult(C.EVIDENCE_INSUFFICIENT, v.raw,
                      f"The submission's statement '{v.raw}' is not {wanted}; it cannot be compared with "
                      f"'{expected}' automatically.", confidence_for(C.EVIDENCE_INSUFFICIENT, type_mismatch=True),
                      evidence, escalation="Statement not machine-comparable")


def _loc(e: Evidence) -> str:
    return ", ".join(x for x in [f"p.{e.page}" if e.page else None, e.section] if x) or "n/a"


# ------------------------------------------------------------------ specification versions (audit A-14)
def rule_signature(r: Requirement) -> tuple:
    def canon(v):
        return None if v is None else round(to_canonical(v, r.unit)[0], 9)
    return (r.parameter_key, r.operator, canon(r.value), canon(r.value_max),
            to_canonical(1, r.unit)[1] if r.unit else None, tuple(r.qualifiers), r.quantity)


def group_requirement_versions(reqs: list[Requirement]) -> list[tuple[str, list[Requirement]]]:
    """Group requirements that share an ID (across documents, or '#dup' within one) and keep one
    representative per distinct rule. Several distinct rules = contradictory specification versions."""
    groups: dict[str, list[Requirement]] = {}
    for r in reqs:
        groups.setdefault(r.requirement_id.split("#")[0], []).append(r)
    out = []
    for rid, rs in groups.items():
        distinct, seen = [], set()
        for r in rs:
            sig = rule_signature(r)
            if sig not in seen:
                seen.add(sig)
                distinct.append(r)
        out.append((rid, distinct if len(distinct) > 1 else [rs[0]], rs))
    return out


def combine_versions(versions: list[Requirement], results: list[RuleResult]) -> RuleResult:
    """Never pick a specification version silently: a vendor is only classified one way if it gets the
    same outcome under every version; otherwise the outcome depends on which version governs."""
    if len(results) == 1:
        return results[0]
    ev: list[Evidence] = []
    for res in results:
        ev += [e for e in res.evidence if e not in ev]
    per = "; ".join(f"{v.source.filename} ({v.expected_display}) -> {res.classification.value}"
                    for v, res in zip(versions, results))
    classes = {res.classification for res in results}
    if len(classes) == 1:
        res = results[0]
        return RuleResult(res.classification, res.observed, res.reasoning + f" Same outcome under all "
                          f"{len(versions)} conflicting specification versions: {per}.", min(x.confidence for x in results),
                          ev, escalation="Specification versions conflict")
    return RuleResult(C.CONFLICTING_EVIDENCE, results[0].observed,
                      "The specification documents state different requirements for this ID and the outcome depends "
                      f"on which governs: {per}. Procurement must confirm the applicable version.",
                      confidence_for(C.CONFLICTING_EVIDENCE), ev, escalation="Specification versions conflict")
