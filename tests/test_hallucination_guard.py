"""Hallucination resistance: LLM output must be verifiable verbatim, and fabricated evidence is rejected."""
from otready.agents.orchestrator import Orchestrator
from otready.domain.lexicon import load_pack
from otready.ingestion.extract import extract_requirements
from otready.ingestion.parsers import parse_document
from otready.llm.gemini import llm_extract_requirements, llm_map_labels
from otready.ingestion.extract import UnmatchedLine
from otready.models import Classification as C, DocRole, DocumentInput, Evidence, Finding, FindingType
from otready.validation.guard import verify_evidence, verify_llm_requirement


class FakeLLM:
    """Deterministic stand-in for Gemini returning a mix of valid and fabricated answers."""

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def generate_json(self, prompt):
        self.calls += 1
        return self.payload


def _spec(dev_folder):
    return parse_document(DocumentInput(doc_id="SPEC", role=DocRole.SPECIFICATION,
                                        path=str(dev_folder / "orion_technical_specification.pdf")))


def test_guard_rejects_fabricated_excerpt_value_and_page(dev_folder):
    d = _spec(dev_folder)
    good = {"requirement_id": "AW-001", "excerpt": "maximum fresh gas flow of not less than 15 L/min", "value": 15,
            "page": 1}
    assert verify_llm_requirement(good, d)[0]
    assert not verify_llm_requirement({**good, "excerpt": "fresh gas flow of not less than 25 L/min"}, d)[0]
    assert not verify_llm_requirement({**good, "value": 25}, d)[0]
    assert not verify_llm_requirement({**good, "page": 3}, d)[0]
    assert not verify_llm_requirement({**good, "requirement_id": "AW-999"}, d)[0]


def test_llm_requirement_extraction_keeps_only_verified_items(dev_folder):
    d = _spec(dev_folder)
    pack = load_pack("ot_healthcare")
    unparsed = [r for r in extract_requirements(d, pack) if r.parse_status == "unparsed"]
    fake = FakeLLM([
        # fabricated: the spec says nothing about a 3000 mL tidal volume
        {"requirement_id": "AW-008", "parameter_key": "AW.tidal_volume", "operator": "covers", "value": 20,
         "value_max": 3000, "unit": "ml", "excerpt": "tidal volume shall cover 20 mL to 3000 mL", "page": 1},
        # invented parameter key
        {"requirement_id": "AW-008", "parameter_key": "AW.ais_compatibility", "operator": "present",
         "excerpt": "compatible with the hospital's existing anaesthesia information system", "page": 1},
        # invalid operator
        {"requirement_id": "AW-008", "parameter_key": "AW.pcv_mode", "operator": "maybe",
         "excerpt": "compatible with the hospital's existing anaesthesia information system", "page": 1},
    ])
    accepted, rejected = llm_extract_requirements(unparsed, d, pack, fake)
    assert accepted == [] and len(rejected) == 3 and fake.calls == 1


def test_llm_label_mapping_rejects_unknown_and_cross_category_keys():
    ev = Evidence(doc_id="V", filename="v.pdf", page=1, excerpt="Fresh gas flow, max: 20 l/min", verified=True)
    lines = [UnmatchedLine("AW", "Fresh gas flow, max", "20 l/min", ev),
             UnmatchedLine("AW", "Magic feature", "Yes", ev),
             UnmatchedLine("AW", "Weight", "40 kg", ev)]
    fake = FakeLLM({"mappings": [{"index": 0, "parameter_key": "AW.fresh_gas_flow_max"},
                                 {"index": 1, "parameter_key": "AW.magic"},
                                 {"index": 2, "parameter_key": "VT.weight"}]})
    claims, warnings = llm_map_labels(lines, load_pack("ot_healthcare"), fake, vendor_id="V1")
    assert [c.key for c in claims] == ["AW.fresh_gas_flow_max"]
    assert claims[0].method == "llm" and claims[0].vendor_id == "V1"
    assert len(warnings) == 2


def test_llm_derived_compliance_confidence_is_capped(dev_folder):
    from otready.validation.rules import evaluate
    from otready.ingestion.extract import Claim, parse_requirement_text
    from otready.validation.units import parse_value

    pack = load_pack("ot_healthcare")
    ev = Evidence(doc_id="D", filename="d", excerpt="x", verified=True)
    r = parse_requirement_text("AW-001", "maximum fresh gas flow of not less than 15 L/min", pack, ev)
    c = Claim("AW.fresh_gas_flow_max", "AW", "x", parse_value("20 l/min"), ev, method="llm")
    res = evaluate(r, [c])
    assert res.classification == C.VERIFIED_COMPLIANT and res.confidence <= 0.70


def test_verify_evidence_detects_tampering(dev_folder):
    d = _spec(dev_folder)
    docs = {"SPEC": d}
    seg = next(s for s in d.segments if s.text.startswith("AW-001"))
    ok = Evidence(doc_id="SPEC", filename=d.filename, page=seg.page, segment_index=seg.index, excerpt=seg.text)
    assert verify_evidence(ok, docs)[0]
    assert not verify_evidence(ok.model_copy(update={"excerpt": seg.text.replace("15", "10")}), docs)[0]
    assert not verify_evidence(ok.model_copy(update={"doc_id": "OTHER"}), docs)[0]


def test_orchestrator_downgrades_unverifiable_compliance(dev_folder):
    d = _spec(dev_folder)
    f = Finding(agent="TEST", finding_type=FindingType.REQUIREMENT_COMPLIANCE, requirement_id="AW-001",
                vendor_id="V", title="t", classification=C.VERIFIED_COMPLIANT, reasoning="r", confidence=0.97,
                evidence=[Evidence(doc_id="SPEC", filename=d.filename, page=1,
                                   excerpt="Maximum fresh gas flow: 99 L/min (invented)")])
    issues = Orchestrator._validate_finding(f, {"SPEC": d})
    assert issues and f.classification == C.EVIDENCE_INSUFFICIENT and f.confidence <= 0.5


def test_no_llm_call_without_key(dev_request, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from otready.agents.spec import SpecAgent

    req = dev_request.model_copy(update={"options": dev_request.options.model_copy(update={"use_llm": True})})
    resp = SpecAgent().run(req)
    assert resp.llm_used is False
    assert any("GEMINI_API_KEY" in w for w in resp.warnings)
