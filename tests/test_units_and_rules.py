"""Deterministic value parsing, unit conversion and compliance rules."""
import pytest

from otready.domain.lexicon import load_pack
from otready.ingestion.extract import Claim, parse_requirement_text
from otready.models import Classification as C, Evidence
from otready.validation.rules import evaluate
from otready.validation.units import parse_value

EV = Evidence(doc_id="D", filename="d.pdf", page=1, excerpt="x", verified=True)
PACK = load_pack("ot_healthcare")


@pytest.mark.parametrize("raw,kind,lo,hi,canon", [
    ("18 L/min", "number", 18, None, "L/min"),
    ("2.8 – 6.0 bar", "range", 280, 600, "kPa"),
    ("20 mL to 1500 mL", "range", 20, 1500, "mL"),
    ("1,500 mL", "number", 1500, None, "mL"),
    ("4,5 bar", "number", 450, None, "kPa"),
    ("2 years", "number", 24, None, "months"),
    ("1.5 kVA", "number", 1500, None, "VA"),
    ("25 hPa", "number", 2.5, None, "kPa"),
    ("2 h", "number", 120, None, "min"),
])
def test_numeric_parsing_and_conversion(raw, kind, lo, hi, canon):
    v = parse_value(raw)
    assert v.kind == kind
    clo, chi, cu, _ = v.canonical()
    assert clo == pytest.approx(lo) and cu == canon
    if hi is not None:
        assert chi == pytest.approx(hi)


@pytest.mark.parametrize("raw,flag", [("Yes", "yes"), ("Included (2 sessions)", "yes"), ("Not included", "no"),
                                      ("Optional", "optional"), ("Optional extra", "optional"),
                                      ("To be provided after award", "pending"), ("On request", "pending"),
                                      ("By others", "no"), ("Enclosed", "yes")])
def test_boolean_tokens(raw, flag):
    assert parse_value(raw).flag == flag


def test_gas_list_parsing():
    assert parse_value("O2 x2, AIR x2, N2O x1, VAC x2").items == {"O2": 2, "AIR": 2, "N2O": 1, "VAC": 2}
    assert parse_value("Oxygen, Medical air, Nitrous oxide").items == {"O2": 1, "AIR": 1, "N2O": 1}


def req(text, rid="AW-001"):
    return parse_requirement_text(rid, text, PACK, EV)


def claim(key, raw, page=1):
    return Claim(key=key, category=key.split(".")[0], label=key, value=parse_value(raw),
                 evidence=Evidence(doc_id="V", filename="v.pdf", page=page, excerpt=raw, verified=True))


@pytest.mark.parametrize("text,key,op,val,vmax", [
    ("The anaesthesia workstation shall deliver a maximum fresh gas flow of not less than 15 L/min.",
     "AW.fresh_gas_flow_max", "min", 15, None),
    ("The tidal volume setting range shall cover 20 mL to 1500 mL.", "AW.tidal_volume", "covers", 20, 1500),
    ("PEEP upper limit shall be ≥ 25 hPa.", "AW.peep_max", "min", 25, None),
    ("The anaesthesia workstation shall provide not less than 2 vaporiser positions.", "AW.vaporiser_positions",
     "min", 2, None),
    ("The anaesthesia workstation shall include integrated anaesthetic agent monitoring.", "AW.agent_monitoring",
     "present", None, None),
])
def test_requirement_patterns(text, key, op, val, vmax):
    r = req(text)
    assert r.parse_status == "parsed" and r.parameter_key == key and r.operator == op
    assert r.value == val and r.value_max == vmax


def test_max_requirement_and_category_from_id():
    r = req("The device weight of the ventilator shall not exceed 50 kg.", "VT-005")
    assert (r.category, r.parameter_key, r.operator, r.value) == ("VT", "VT.weight", "max", 50)


def test_ambiguous_and_unknown_requirements_are_flagged_not_guessed():
    r = req("The tidal volume range shall cover 20 mL to 2000 mL and battery time shall be at least 60 minutes.")
    assert r.parse_status == "unparsed"
    r = req("The workstation shall offer volume guarantee in pressure modes.")
    assert r.parse_status == "unparsed" and r.parameter_key is None


def test_rule_outcomes():
    r = req("The anaesthesia workstation shall deliver a maximum fresh gas flow of not less than 15 L/min.")
    k = "AW.fresh_gas_flow_max"
    assert evaluate(r, [claim(k, "18 L/min")]).classification == C.VERIFIED_COMPLIANT
    assert evaluate(r, [claim(k, "15 L/min")]).classification == C.VERIFIED_COMPLIANT  # boundary
    assert evaluate(r, [claim(k, "12 L/min")]).classification == C.VERIFIED_NON_COMPLIANT
    assert evaluate(r, [claim(k, "15000 mL/min")]).classification == C.VERIFIED_COMPLIANT  # unit conversion


def test_missing_evidence_is_never_compliant():
    r = req("The anaesthesia workstation shall deliver a maximum fresh gas flow of not less than 15 L/min.")
    res = evaluate(r, [])
    assert res.classification == C.EVIDENCE_INSUFFICIENT
    assert "not treated as compliance" in res.reasoning


def test_conflicting_statements_detected_even_if_both_pass():
    r = req("The anaesthesia workstation shall deliver a maximum fresh gas flow of not less than 15 L/min.")
    k = "AW.fresh_gas_flow_max"
    res = evaluate(r, [claim(k, "18 L/min", 1), claim(k, "16 L/min", 4)])
    assert res.classification == C.CONFLICTING_EVIDENCE and len(res.evidence) == 2


def test_duplicate_identical_statements_are_not_a_conflict():
    r = req("The anaesthesia workstation shall deliver a maximum fresh gas flow of not less than 15 L/min.")
    k = "AW.fresh_gas_flow_max"
    assert evaluate(r, [claim(k, "18 L/min"), claim(k, "18 l/min")]).classification == C.VERIFIED_COMPLIANT


def test_incomparable_units_are_not_converted():
    r = req("The internal battery operating time shall be at least 60 minutes.")
    res = evaluate(r, [claim("AW.battery", "60 kg")])
    assert res.classification == C.EVIDENCE_INSUFFICIENT and "not comparable" in res.reasoning


def test_range_requirement_coverage():
    r = req("The tidal volume setting range shall cover 20 mL to 1500 mL.")
    assert evaluate(r, [claim("AW.tidal_volume", "20 - 1500 mL")]).classification == C.VERIFIED_COMPLIANT
    assert evaluate(r, [claim("AW.tidal_volume", "50 - 1500 mL")]).classification == C.VERIFIED_NON_COMPLIANT
    assert evaluate(r, [claim("AW.tidal_volume", "1500 mL")]).classification == C.EVIDENCE_INSUFFICIENT


def test_optional_and_deferred_items():
    r = req("The anaesthesia workstation shall include integrated anaesthetic agent monitoring.")
    assert evaluate(r, [claim("AW.agent_monitoring", "Optional")]).classification == C.VERIFIED_NON_COMPLIANT
    r = req("The vendor shall submit a user training plan.", "DOC-003")
    assert evaluate(r, [claim("DOC.training_plan", "To be provided after award")]).classification == \
        C.EVIDENCE_INSUFFICIENT
