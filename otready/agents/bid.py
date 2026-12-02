"""Agent 2 — OT-BID: commercial scope normalisation, hidden exclusions and missing accessories."""
from __future__ import annotations

from ..ingestion.extract import extract_claims, extract_line_items
from ..ingestion.parsers import role_docs
from ..models import (AgentRequest, AgentResponse, Classification, DocRole, Evidence, Finding, FindingType,
                      VendorBidSummary)
from ..validation.rules import (apply_exclusions, combine_versions, confidence_for, evaluate,
                                group_requirement_versions)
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
            totals: list[tuple[float, str]] = []
            for d in docs:
                cs = extract_claims(d, pack)
                claims += cs.claims
                exclusions += cs.exclusions
                items, total, currency, _ = extract_line_items(d)
                summary.line_items += items
                if total is not None:
                    totals.append((total, d.filename))
                summary.currency = summary.currency or currency
            summary.exclusions = [e.sentence for e in exclusions]
            # audit fix: several quotation documents (e.g. a revised offer) used to be SUMMED into one price
            distinct_totals = sorted({t for t, _ in totals})
            if len(distinct_totals) == 1:
                summary.total_price = distinct_totals[0]
            elif len(distinct_totals) > 1:
                summary.total_price = None
                summary.comparability_note = ("Conflicting quoted totals: " +
                                              "; ".join(f"{t:,.0f} ({f})" for t, f in totals))
                resp.findings.append(Finding(
                    agent=self.name, finding_type=FindingType.HIDDEN_EXCLUSION, requirement_id="PRICE-TOTAL",
                    vendor_id=vendor_id, subject_key="PRICE-TOTAL", title="Quoted total price",
                    classification=C.CONFLICTING_EVIDENCE, expected_value="One stated total",
                    observed_value=summary.comparability_note, evidence=[],
                    reasoning="The vendor submitted more than one quotation with different totals. Establish which "
                              "offer is valid; prices are not added together.", confidence=0.9,
                    escalation_reason="Conflicting quotations", domain="commercial"))

            for rid, versions, _ in group_requirement_versions(bid_reqs):
                r = versions[0]
                res = combine_versions(versions, [
                    evaluate(v, [c for c in claims if c.key == v.parameter_key],
                             partial_policy=pack.partial_qualifier_policy) for v in versions])
                excl = [e for e in exclusions if r.parameter_key in e.keys]
                res, hidden = apply_exclusions(res, excl)
                cls, reasoning, evidence = res.classification, res.reasoning, list(res.evidence)
                observed, conf = res.observed, res.confidence
                ftype = FindingType.SCOPE_GAP if r.category == "SC" else FindingType.MISSING_ACCESSORY
                if hidden:
                    ftype = FindingType.HIDDEN_EXCLUSION
                elif cls == C.VERIFIED_COMPLIANT:
                    ftype = FindingType.REQUIREMENT_COMPLIANCE
                param = pack.parameters.get(r.parameter_key)
                label = param.label if param else r.parameter_key
                resp.findings.append(Finding(
                    agent=self.name, finding_type=ftype, requirement_id=rid, vendor_id=vendor_id,
                    subject_key=r.parameter_key, title=label, classification=cls,
                    expected_value=r.expected_display, observed_value=observed,
                    evidence=evidence + [r.source], reasoning=reasoning, confidence=conf,
                    escalation_reason=res.escalation, domain="commercial"))
                target = summary.scope if r.category == "SC" else summary.accessories
                target[label] = STATUS_LABEL[cls] if not (excl and cls != C.VERIFIED_COMPLIANT) else (
                    "Excluded (hidden)" if cls == C.VERIFIED_NON_COMPLIANT else "Conflicting (hidden exclusion)")

            # exclusions that do not map to any known requirement still need a human eye
            n = 0
            bid_keys = {r.parameter_key for r in bid_reqs}
            other = {r.parameter_key: r for r in reqs if r.parse_status == "parsed" and r.parameter_key not in bid_keys}
            for e in exclusions:
                if e.keys and any(k in bid_keys for k in e.keys):
                    continue
                named = [other[k] for k in e.keys if k in other]
                if named:  # e.g. "Capnography is not included in the offered price" -> required feature excluded
                    for r in named:
                        resp.findings.append(Finding(
                            agent=self.name, finding_type=FindingType.HIDDEN_EXCLUSION, requirement_id=r.requirement_id,
                            vendor_id=vendor_id, subject_key=r.parameter_key, title=pack.parameters[r.parameter_key].label,
                            classification=C.VERIFIED_NON_COMPLIANT, expected_value=r.expected_display,
                            observed_value="Excluded in quotation", evidence=[e.evidence, r.source],
                            reasoning=f"The quotation excludes a specified item: \"{e.sentence}\".",
                            confidence=confidence_for(C.VERIFIED_NON_COMPLIANT), escalation_reason="Exclusion found",
                            domain="commercial"))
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
                summary.comparability_note = summary.comparability_note or "No stated total price found in the quotation."
            elif problems:
                summary.price_comparable = False
                summary.comparability_note = ("Price is not like-for-like: " + ", ".join(problems) +
                                              " not confirmed as included. No cost is estimated for these items.")
            resp.bid_summaries.append(summary)
