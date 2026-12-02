"""Each agent independently, plus orchestrator coordination, on the annotated development set."""
from otready.agents.bid import BidAgent
from otready.agents.interface import InterfaceAgent
from otready.agents.spec import SpecAgent
from otready.models import AgentRequest, Classification as C, DocumentInput, FindingType, ReviewStatus

from .conftest import findings_by


def _subset(req, *roles):
    return req.model_copy(update={"documents": [d for d in req.documents if d.role.value in roles]})


def _check(resp_findings, expected: dict):
    wrong = []
    for vendor, labels in expected.items():
        for rid, label in labels.items():
            f = resp_findings.get((vendor, rid))
            if f is None or f.classification.value != label:
                wrong.append((vendor, rid, label, f.classification.value if f else None))
    return wrong


def test_ot_spec_independent(dev_request, dev_manifest):
    resp = SpecAgent().run(_subset(dev_request, "specification", "vendor_technical"))
    assert resp.status == "completed"
    assert _check(findings_by(resp, "OT-SPEC"), dev_manifest["ground_truth"]["expected"]["OT-SPEC"]) == []
    # every finding carries the evidence system fields
    for f in resp.findings:
        assert f.requirement_id and f.evidence and f.reasoning and 0 <= f.confidence <= 1


def test_ot_bid_independent(dev_request, dev_manifest):
    resp = BidAgent().run(_subset(dev_request, "specification", "vendor_quotation"))
    assert resp.status == "completed"
    assert _check(findings_by(resp, "OT-BID"), dev_manifest["ground_truth"]["expected"]["OT-BID"]) == []
    totals = {b.vendor_id: b.total_price for b in resp.bid_summaries}
    assert totals == dev_manifest["ground_truth"]["quoted_totals"]
    alpha = next(b for b in resp.bid_summaries if b.vendor_id == "VENDOR-ALPHA")
    assert alpha.price_comparable is False  # hidden hose exclusion makes the price not like-for-like


def test_ot_bid_flags_unmapped_exclusions(dev_request):
    resp = BidAgent().run(_subset(dev_request, "specification", "vendor_quotation"))
    unmapped = [f for f in resp.findings if f.requirement_id.startswith("EXCL-")]
    assert {f.vendor_id for f in unmapped} == {"VENDOR-BRAVO", "VENDOR-CHARLIE"}
    assert all(f.human_review_status == ReviewStatus.PENDING for f in unmapped)


def test_ot_interface_independent(dev_request, dev_manifest):
    resp = InterfaceAgent().run(_subset(dev_request, "vendor_technical", "infra_gas", "infra_electrical"))
    assert resp.status == "completed"
    exp = dev_manifest["ground_truth"]["expected"]["OT-INTERFACE"]
    got = findings_by(resp, "OT-INTERFACE")
    assert _check(got, exp) == []
    # no unexpected interface checks
    assert {(v, r) for v, r in got} == {(v, r) for v, labels in exp.items() for r in labels}
    issues = [f for f in resp.findings if f.classification != C.VERIFIED_COMPLIANT]
    assert all(f.requires_engineering_review for f in issues)


def test_orchestrator_cross_agent_conflicts(dev_result, dev_manifest):
    cc = {(f.vendor_id, f.subject_key) for f in dev_result.findings
          if f.finding_type == FindingType.CROSS_AGENT_CONFLICT}
    assert cc == {tuple(x) for x in dev_manifest["ground_truth"]["expected"]["cross_conflicts"]}


def test_orchestrator_validates_every_citation(dev_result):
    assert dev_result.validation_issues == []
    assert all(e.verified for f in dev_result.findings for e in f.evidence)
    assert [s["step"] for s in dev_result.steps] == ["ingest", "OT-SPEC", "OT-BID", "OT-INTERFACE", "validate",
                                                     "cross_check", "deduplicate"]


def test_escalation_policy(dev_result):
    for f in dev_result.findings:
        if f.classification != C.VERIFIED_COMPLIANT:
            assert f.human_review_status == ReviewStatus.PENDING, f
        elif f.confidence >= 0.8:
            assert f.human_review_status == ReviewStatus.NOT_REQUIRED


def test_agent_reports_failure_honestly(tmp_path):
    req = AgentRequest(documents=[DocumentInput(doc_id="x", role="specification", path=str(tmp_path / "nope.pdf"))])
    resp = SpecAgent().run(req)
    assert resp.status == "partial" and any("File not found" in e for e in resp.errors)
    assert resp.findings == []


def test_no_documents_does_not_invent_anything():
    resp = SpecAgent().run(AgentRequest(documents=[]))
    assert resp.findings == [] and resp.requirements == []
    assert resp.warnings



def test_regression_pm105_partial_accessory_scope_not_compliant(tmp_path):
    """Audit issue A-01 (blind set): 'NIBP cuff set, adult' offered against a requirement for adult AND
    paediatric cuffs was classified VERIFIED_COMPLIANT (0.97, no human review). Must now be escalated."""
    from otready.evaluation import request_from_manifest
    from otready.models import ReviewStatus
    from otready.synthetic.orion import generate

    generate(tmp_path, "blind")
    resp = SpecAgent().run(request_from_manifest(tmp_path))
    f = next(x for x in resp.findings if x.vendor_id == "VENDOR-DELTA" and x.requirement_id == "PM-105")
    assert f.classification == C.EVIDENCE_INSUFFICIENT
    assert "paediatric" in f.reasoning and f.human_review_status == ReviewStatus.PENDING
    req = next(r for r in resp.requirements if r.requirement_id == "PM-105")
    assert req.qualifiers == ["adult", "paediatric"]



def test_escalation_reason_has_no_repeated_parts(dev_result):
    for f in dev_result.findings:
        parts = [x.strip() for x in (f.escalation_reason or "").split(";") if x.strip()]
        assert len(parts) == len(set(parts)), f.escalation_reason
