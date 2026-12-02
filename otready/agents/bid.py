"""Agent 2 — OT-BID: commercial scope normalisation, hidden exclusions and missing accessories."""
from __future__ import annotations

from ..ingestion.extract import extract_claims, extract_line_items
from ..ingestion.parsers import role_docs
from ..models import (AgentRequest, AgentResponse, Classification, DocRole, Evidence, Finding, FindingType,
                      VendorBidSummary)
from ..validation.rules import confidence_for, evaluate
from .base import BaseAgent
from .spec import requirements_from_specs

C = Classification
STATUS_LABEL = {C.VERIFIED_COMPLIANT: "Included", C.VERIFIED_NON_COMPLIANT: "Excluded / not offered",
                C.EVIDENCE_INSUFFICIENT: "Not stated", C.CONFLICTING_EVIDENCE: "Conflicting"}


class BidAgent(BaseAgent):
    name = "OT-BID"
    version = "0.1.0"
    description = ("Compares vendor quotations: normalises commercial scope (installation, commissioning, "
                   "training, warranty, maintenance), detects hidden exclusions and missing accessories, and "
                   "produces evidence-backed comparisons without estimating any prices.")
    accepts_roles = [DocRole.SPECIFICATION.value, DocRole.VENDOR_QUOTATION.value]

    def _run(self, request: AgentRequest, parsed, pack, resp: AgentResponse) -> None:
        reqs = request.requirements or requirements_from_specs(parsed, pack, request.options.use_llm, resp)
        bid_reqs = [r for r in reqs if r.parse_status == "parsed" and
                    (r.category == "SC" or r.kind == "accessory")]
        if not bid_reqs:
            resp.warnings.append("No commercial scope or accessory requirements available to compare against.")
        quotations = role_docs(parsed, DocRole.VENDOR_QUOTATION)
        if not quotations:
            resp.warnings.append("No vendor quotations supplied.")
        vendors: dict[str, list] = {}
        for q in quotations:
            if not q.vendor_id:
                resp.warnings.append(f"{q.filename}: no vendor_id; skipped")
                continue
            vendors.setdefault(q.vendor_id, []).append(q)

        for vendor_id, docs in sorted(vendors.items()):
            summary = VendorBidSummary(vendor_id=vendor_id, quotation_doc=", ".join(d.filename for d in docs))
            claims, exclusions = [], []
            for d in docs:
                cs = extract_claims(d, pack)
                claims += cs.claims
                exclusions += cs.exclusions
                items, total, currency, _ = extract_line_items(d)
                summary.line_items += items
                if total is not None:
                    summary.total_price = (summary.total_price or 0) + total
                summary.currency = summary.currency or currency
            summary.exclusions = [e.sentence for e in exclusions]

            for r in bid_reqs:
                matching = [c for c in claims if c.key == r.parameter_key]
                res = evaluate(r, matching)
                excl = [e for e in exclusions if r.parameter_key in e.keys]
                cls, reasoning, evidence = res.classification, res.reasoning, list(res.evidence)
                observed, conf = res.observed, res.confidence
                ftype = FindingType.SCOPE_GAP if r.category == "SC" else FindingType.MISSING_ACCESSORY
                if excl:
                    ex_ev = [e.evidence for e in excl]
                    ex_txt = " | ".join(e.sentence for e in excl)
                    ftype = FindingType.HIDDEN_EXCLUSION
                    if cls == C.VERIFIED_COMPLIANT:
                        cls = C.CONFLICTING_EVIDENCE
                        reasoning = (f"Listed as '{res.observed}', but the quotation's terms/notes contain an "
                                     f"exclusion: \"{ex_txt}\". Hidden or partial exclusion — clarify with vendor.")
                    elif cls == C.EVIDENCE_INSUFFICIENT:
                        cls = C.VERIFIED_NON_COMPLIANT
                        reasoning = f"Not listed in the scope/accessory schedule and explicitly excluded: \"{ex_txt}\"."
                    else:
                        reasoning += f" Also excluded in notes: \"{ex_txt}\"."
                    observed = f"{res.observed} / excluded in notes" if res.observed != "Not stated" else "Excluded in notes"
                    evidence = evidence + ex_ev
                    conf = confidence_for(cls)
                elif cls == C.VERIFIED_COMPLIANT:
                    ftype = FindingType.REQUIREMENT_COMPLIANCE
                param = pack.parameters.get(r.parameter_key)
                label = param.label if param else r.parameter_key
                resp.findings.append(Finding(
                    agent=self.name, finding_type=ftype, requirement_id=r.requirement_id, vendor_id=vendor_id,
                    subject_key=r.parameter_key, title=label, classification=cls,
                    expected_value=r.expected_display, observed_value=observed,
                    evidence=evidence + [r.source], reasoning=reasoning, confidence=conf,
                    escalation_reason=res.escalation, domain="commercial"))
                target = summary.scope if r.category == "SC" else summary.accessories
                target[label] = STATUS_LABEL[cls] if not (excl and cls != C.VERIFIED_COMPLIANT) else (
                    "Excluded (hidden)" if cls == C.VERIFIED_NON_COMPLIANT else "Conflicting (hidden exclusion)")

            # exclusions that do not map to any known requirement still need a human eye
            n = 0
            for e in exclusions:
                if e.keys and any(k in {r.parameter_key for r in bid_reqs} for k in e.keys):
                    continue
                n += 1
                resp.findings.append(Finding(
                    agent=self.name, finding_type=FindingType.HIDDEN_EXCLUSION,
                    requirement_id=f"EXCL-{vendor_id}-{n:02d}", vendor_id=vendor_id, subject_key=None,
                    title="Exclusion not mapped to a specification requirement",
                    classification=C.EVIDENCE_INSUFFICIENT, expected_value="—", observed_value=e.sentence,
                    evidence=[e.evidence],
                    reasoning="The quotation contains an exclusion whose impact on the specification could not be "
                              "determined automatically. Review its commercial and technical consequence.",
                    confidence=0.6, escalation_reason="Unmapped exclusion", domain="commercial"))

            problems = [k for k, v in {**summary.scope, **summary.accessories}.items() if v != "Included"]
            if summary.total_price is None:
                summary.price_comparable = False
                summary.comparability_note = "No stated total price found in the quotation."
            elif problems:
                summary.price_comparable = False
                summary.comparability_note = ("Price is not like-for-like: " + ", ".join(problems) +
                                              " not confirmed as included. No cost is estimated for these items.")
            resp.bid_summaries.append(summary)
