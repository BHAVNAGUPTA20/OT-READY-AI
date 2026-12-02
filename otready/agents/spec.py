"""Agent 1 — OT-SPEC: requirement extraction and technical compliance against vendor submissions."""
from __future__ import annotations

from ..ingestion.extract import ClaimSet, extract_claims, extract_requirements
from ..ingestion.parsers import role_docs
from ..llm.gemini import get_client, llm_extract_requirements, llm_map_labels
from ..models import (AgentRequest, AgentResponse, Classification, DocRole, Finding, FindingType,
                      ParsedDocument, Requirement)
from ..validation.rules import apply_exclusions, combine_versions, evaluate, group_requirement_versions
from .base import BaseAgent

TECHNICAL_KINDS = {"numeric", "range", "feature", "accessory", "document"}


def requirements_from_specs(parsed: list[ParsedDocument], pack, use_llm: bool, resp: AgentResponse) -> list[Requirement]:
    reqs: list[Requirement] = []
    client = get_client() if use_llm else None
    for doc in role_docs(parsed, DocRole.SPECIFICATION):
        extracted = extract_requirements(doc, pack)
        if client:
            unparsed = [r for r in extracted if r.parse_status == "unparsed"]
            recovered, rejected = llm_extract_requirements(unparsed, doc, pack, client)
            resp.llm_used = True
            resp.warnings.extend(f"LLM output rejected by guard: {r}" for r in rejected)
            rec_ids = {r.source.segment_index for r in recovered}
            extracted = [r for r in extracted if not (r.parse_status == "unparsed" and r.source.segment_index in rec_ids)]
            extracted += recovered
        elif use_llm:
            resp.warnings.append("LLM assistance requested but GEMINI_API_KEY is not configured; deterministic only.")
        reqs.extend(extracted)
    return reqs


def vendor_claims(parsed: list[ParsedDocument], role: DocRole, pack, use_llm: bool,
                  resp: AgentResponse) -> dict[str, ClaimSet]:
    by_vendor: dict[str, ClaimSet] = {}
    client = get_client() if use_llm else None
    for doc in role_docs(parsed, role):
        if not doc.vendor_id:
            resp.warnings.append(f"{doc.filename}: no vendor_id supplied; document skipped")
            continue
        cs = extract_claims(doc, pack)
        if client and cs.unmatched:
            extra, warns = llm_map_labels(cs.unmatched, pack, client, vendor_id=doc.vendor_id)
            cs.claims.extend(extra)
            resp.warnings.extend(warns)
            resp.llm_used = True
        agg = by_vendor.setdefault(doc.vendor_id, ClaimSet())
        agg.claims += cs.claims
        agg.exclusions += cs.exclusions
        agg.unmatched += cs.unmatched
    return by_vendor


class SpecAgent(BaseAgent):
    name = "OT-SPEC"
    version = "0.1.0"
    description = ("Extracts requirements from specification documents (PDF/DOCX) and compares them with vendor "
                   "technical submissions, detecting deviations and missing information with cited evidence.")
    accepts_roles = [DocRole.SPECIFICATION.value, DocRole.VENDOR_TECHNICAL.value]

    def _run(self, request: AgentRequest, parsed, pack, resp: AgentResponse) -> None:
        reqs = request.requirements or requirements_from_specs(parsed, pack, request.options.use_llm, resp)
        resp.requirements = reqs
        if not reqs:
            resp.warnings.append("No requirements found (was a specification document supplied?)")
        claims = vendor_claims(parsed, DocRole.VENDOR_TECHNICAL, pack, request.options.use_llm, resp)
        if not claims:
            resp.warnings.append("No vendor technical submissions supplied; only extraction performed.")

        for r in reqs:
            if r.parse_status == "unparsed":
                resp.findings.append(Finding(
                    agent=self.name, finding_type=FindingType.UNPARSED_REQUIREMENT, requirement_id=r.requirement_id,
                    title=f"Requirement not machine-readable: {r.requirement_id}",
                    classification=Classification.EVIDENCE_INSUFFICIENT, expected_value=r.text[:160],
                    observed_value="—", evidence=[r.source],
                    reasoning=f"{r.parse_note}. A human must interpret this requirement and check vendors manually.",
                    confidence=0.5, domain=pack.domain_of(r.category)))

        parsed_reqs = [r for r in reqs if r.parse_status == "parsed"]
        groups = group_requirement_versions(parsed_reqs)
        for rid, versions, all_rs in groups:
            if len(versions) > 1:  # audit fix A-14: contradictory specification versions are surfaced
                resp.findings.append(Finding(
                    agent=self.name, finding_type=FindingType.UNPARSED_REQUIREMENT, requirement_id=rid,
                    title=f"Contradictory specification versions for {rid}",
                    classification=Classification.CONFLICTING_EVIDENCE,
                    expected_value=" vs ".join(v.expected_display for v in versions), observed_value="—",
                    evidence=[r.source for r in all_rs],
                    reasoning="The same requirement ID is specified differently in the specification documents. "
                              "Vendors are assessed against every version; procurement must confirm which governs.",
                    confidence=0.9, domain=pack.domain_of(versions[0].category),
                    escalation_reason="Specification versions conflict"))
        for vendor_id, cs in sorted(claims.items()):
            for rid, versions, all_rs in groups:
                r = versions[0]
                if r.kind not in TECHNICAL_KINDS or pack.domain_of(r.category) == "commercial":
                    continue  # commercial scope is OT-BID's responsibility
                matching = cs.for_key(r.parameter_key)
                nearby = sum(1 for u in cs.unmatched if u.category == r.category)
                res = combine_versions(versions, [evaluate(v, cs.for_key(v.parameter_key), nearby_unmatched=nearby,
                                                           partial_policy=pack.partial_qualifier_policy)
                                                  for v in versions])
                # audit fix F3: exclusions written in the technical submission were previously ignored
                res, hidden = apply_exclusions(res, [e for e in cs.exclusions if r.parameter_key in e.keys])
                param = pack.parameters.get(r.parameter_key)
                is_acc = r.kind == "accessory"
                ftype = FindingType.REQUIREMENT_COMPLIANCE
                if hidden:
                    ftype = FindingType.HIDDEN_EXCLUSION
                elif is_acc and res.classification != Classification.VERIFIED_COMPLIANT:
                    ftype = FindingType.MISSING_ACCESSORY
                resp.findings.append(Finding(
                    agent=self.name, finding_type=ftype, requirement_id=rid, vendor_id=vendor_id,
                    subject_key=r.parameter_key, title=f"{param.label if param else r.parameter_key}",
                    classification=res.classification, expected_value=r.expected_display,
                    observed_value=res.observed, evidence=res.evidence + [r.source],
                    reasoning=res.reasoning, confidence=res.confidence, escalation_reason=res.escalation,
                    domain=pack.domain_of(r.category)))
            # exclusions in technical documents that match no technical requirement still need a human
            tech_keys = {r.parameter_key for r in reqs if r.parse_status == "parsed" and r.kind in TECHNICAL_KINDS}
            n = 0
            for e in cs.exclusions:
                if e.keys and set(e.keys) & tech_keys:
                    continue
                n += 1
                resp.findings.append(Finding(
                    agent=self.name, finding_type=FindingType.HIDDEN_EXCLUSION,
                    requirement_id=f"EXCL-TECH-{vendor_id}-{n:02d}", vendor_id=vendor_id,
                    title="Exclusion in technical submission not mapped to a requirement",
                    classification=Classification.EVIDENCE_INSUFFICIENT, expected_value="—",
                    observed_value=e.sentence, evidence=[e.evidence],
                    reasoning="The technical submission contains an exclusion whose effect on the specification "
                              "could not be determined automatically.", confidence=0.6,
                    escalation_reason="Unmapped exclusion", domain="documentation"))
