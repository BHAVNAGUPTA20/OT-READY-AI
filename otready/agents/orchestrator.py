"""Agent 4 — OT-ORCHESTRATOR: coordinates specialists, validates outputs, detects cross-agent
conflicts, keeps job state and the audit trail, and assembles the consolidated result."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional

from ..db import Database
from ..domain.lexicon import load_pack
from ..ingestion.parsers import parse_many
from ..models import (AgentRequest, AgentResponse, Classification, Evidence, Finding, FindingType,
                      OrchestratorResult, ReviewStatus, new_id, utcnow)
from ..validation.guard import verify_evidence
from .base import escalate
from .bid import BidAgent
from .interface import InterfaceAgent
from .spec import SpecAgent

C = Classification


class Orchestrator:
    name = "OT-ORCHESTRATOR"
    version = "0.1.0"
    description = ("Coordinates OT-SPEC, OT-BID and OT-INTERFACE; validates every output against its schema and "
                   "its cited sources; detects conflicting findings between agents; maintains job state and a "
                   "tamper-evident audit log; produces the consolidated procurement intelligence result.")

    def __init__(self, db: Optional[Database] = None):
        self.db = db
        self.spec, self.bid, self.interface = SpecAgent(), BidAgent(), InterfaceAgent()

    def contract(self) -> dict:
        return {"agent": self.name, "version": self.version, "description": self.description,
                "input_schema": AgentRequest.model_json_schema(),
                "output_schema": OrchestratorResult.model_json_schema(),
                "coordinates": [a.name for a in (self.spec, self.bid, self.interface)]}

    # ------------------------------------------------------------------ helpers
    def _audit(self, job_id, actor, action, details=None):
        if self.db:
            self.db.audit(job_id, actor, action, details)

    def _step(self, steps, job_id, name, status, **extra):
        rec = next((s for s in steps if s["step"] == name), None)
        if rec is None:
            rec = {"step": name}
            steps.append(rec)
        rec.update(status=status, at=utcnow(), **extra)
        if self.db:
            self.db.update_job(job_id, status="running", steps=steps)

    # ------------------------------------------------------------------ main
    def run(self, request: AgentRequest, job_id: Optional[str] = None) -> OrchestratorResult:
        started = utcnow()
        job_id = job_id or (self.db.create_job(request.project_id) if self.db else new_id("JOB"))
        steps: list[dict] = []
        issues: list[str] = []
        self._audit(job_id, self.name, "job.started", {"project_id": request.project_id,
                                                       "documents": [d.doc_id for d in request.documents],
                                                       "options": request.options.model_dump()})
        try:
            # 1. ingestion (once, to validate citations later)
            self._step(steps, job_id, "ingest", "running")
            parsed, errs = parse_many(request.documents)
            docs = {p.doc_id: p for p in parsed}
            issues += [f"Ingestion: {e}" for e in errs]
            self._step(steps, job_id, "ingest", "completed", documents=len(parsed), errors=len(errs))
            self._audit(job_id, self.name, "documents.ingested",
                        {"documents": {p.doc_id: {"file": p.filename, "sha256": p.sha256} for p in parsed},
                         "errors": errs})

            # 2. specialists
            responses: list[AgentResponse] = []
            spec_resp = self._call(self.spec, request, steps, job_id)
            responses.append(spec_resp)
            reqs = spec_resp.requirements
            downstream = request.model_copy(update={"requirements": reqs or None})
            responses.append(self._call(self.bid, downstream, steps, job_id))
            responses.append(self._call(self.interface, downstream, steps, job_id))

            # 3. validation of every output
            self._step(steps, job_id, "validate", "running")
            findings: list[Finding] = []
            for resp in responses:
                try:
                    AgentResponse.model_validate(resp.model_dump())
                except Exception as exc:  # pragma: no cover - defensive
                    issues.append(f"{resp.agent}: schema validation failed: {exc}")
                    continue
                for f in resp.findings:
                    issues += self._validate_finding(f, docs)
                    findings.append(f)
            self._step(steps, job_id, "validate", "completed", findings=len(findings), issues=len(issues))

            # 4. cross-agent conflicts
            self._step(steps, job_id, "cross_check", "running")
            conflicts = detect_conflicts(findings)
            findings += conflicts
            self._step(steps, job_id, "cross_check", "completed", conflicts=len(conflicts))
            findings, merged = consolidate(findings)
            self._step(steps, job_id, "deduplicate", "completed", merged_exact_duplicates=merged,
                       issue_groups=len({f.issue_key for f in findings}))
            escalate(findings, request.options.review_threshold)
            carried = self._carry_forward_reviews(request.project_id, findings) if self.db else 0
            if carried:
                self._audit(job_id, self.name, "reviews.carried_forward", {"count": carried})

            bid_summaries = [b for r in responses for b in r.bid_summaries]
            summary = summarise(findings, reqs, bid_summaries, load_pack(request.options.domain_pack))
            summary["llm_used"] = any(r.llm_used for r in responses)
            summary["warnings"] = [w for r in responses for w in r.warnings]
            status = "completed" if all(r.status == "completed" for r in responses) and not errs else "partial"
            if any(r.status == "failed" for r in responses):
                status = "partial"
            if not reqs:  # audit fix: no specification => nothing was assessed; never report "completed"
                status = "partial"
                issues.append("No requirements were extracted (no specification supplied or none readable); "
                              "no compliance assessment was possible.")
            result = OrchestratorResult(job_id=job_id, project_id=request.project_id, status=status,
                                        started_at=started, finished_at=utcnow(), steps=steps, findings=findings,
                                        requirements=reqs, bid_summaries=bid_summaries, validation_issues=issues,
                                        summary=summary)
            if self.db:
                self.db.save_findings(job_id, request.project_id, findings)
                self.db.save_artifact(job_id, "requirements", [r.model_dump() for r in reqs])
                self.db.save_artifact(job_id, "bid_summaries", [b.model_dump() for b in bid_summaries])
                self.db.save_artifact(job_id, "validation_issues", issues)
                self.db.update_job(job_id, status=status, steps=steps, summary=summary)
            self._audit(job_id, self.name, "job.completed", {"status": status, "findings": len(findings),
                                                             "pending_review": summary["pending_review"]})
            return result
        except Exception as exc:
            self._step(steps, job_id, "orchestrator", "failed", error=str(exc))
            if self.db:
                self.db.update_job(job_id, status="failed", steps=steps, error=str(exc))
            self._audit(job_id, self.name, "job.failed", {"error": str(exc)})
            raise

    def _carry_forward_reviews(self, project_id, findings: list[Finding]) -> int:
        """Audit fix H-02: re-running an analysis used to silently discard every human review decision.

        A decision is carried forward only if the new finding is the same item with the same machine
        classification AND byte-identical cited evidence; otherwise it is left PENDING for a fresh review."""
        prev = self.db.latest_job(project_id) if project_id else None
        if not prev:
            return 0
        reviewed = {}
        for f in self.db.get_findings(prev["id"]):
            if f.human_review_status in (ReviewStatus.APPROVED, ReviewStatus.REJECTED, ReviewStatus.OVERRIDDEN):
                reviewed[_review_key(f)] = f
        n = 0
        for f in findings:
            old = reviewed.get(_review_key(f))
            if old is None:
                continue
            f.human_review_status = old.human_review_status
            f.review_carried_from = old.finding_id
            if old.human_review_status == ReviewStatus.OVERRIDDEN:
                f.machine_classification = f.classification
                f.classification = old.classification
            f.reasoning += f" [Human review carried forward from {old.finding_id}; evidence unchanged.]"
            n += 1
        return n

    def _call(self, agent, request, steps, job_id) -> AgentResponse:
        self._step(steps, job_id, agent.name, "running")
        self._audit(job_id, agent.name, "agent.started", {"request_id": request.request_id})
        resp = agent.run(request)
        self._step(steps, job_id, agent.name, resp.status, findings=len(resp.findings),
                   warnings=len(resp.warnings), errors=resp.errors[:2], llm_used=resp.llm_used)
        self._audit(job_id, agent.name, "agent.finished",
                    {"status": resp.status, "findings": len(resp.findings),
                     "by_class": dict(Counter(f.classification.value for f in resp.findings)),
                     "warnings": resp.warnings[:20], "errors": resp.errors[:3]})
        return resp

    @staticmethod
    def _validate_finding(f: Finding, docs) -> list[str]:
        issues = []
        for ev in f.evidence:
            ok, why = verify_evidence(ev, docs)
            ev.verified = ok
            if not ok:
                issues.append(f"{f.finding_id} ({f.requirement_id}/{f.vendor_id}): {why}")
        unverifiable = not f.evidence or any(not e.verified for e in f.evidence)
        if f.classification in (C.VERIFIED_COMPLIANT, C.VERIFIED_NON_COMPLIANT) and unverifiable:
            issues.append(f"{f.finding_id}: verified classification without verifiable evidence — downgraded")
            f.reasoning += " [Orchestrator: downgraded because cited evidence could not be verified.]"
            f.classification = C.EVIDENCE_INSUFFICIENT
            f.confidence = min(f.confidence, 0.5)
            f.human_review_status = ReviewStatus.PENDING
        return issues


def detect_conflicts(findings: list[Finding]) -> list[Finding]:
    """Same vendor + same subject, assessed by different agents with incompatible outcomes."""
    groups: dict[tuple, list[Finding]] = defaultdict(list)
    for f in findings:
        if f.vendor_id and f.subject_key:
            groups[(f.vendor_id, f.subject_key)].append(f)
    out = []
    for (vendor, key), fs in sorted(groups.items()):
        agents = {f.agent for f in fs}
        if len(agents) < 2:
            continue
        classes = {f.classification for f in fs}
        positive = C.VERIFIED_COMPLIANT in classes
        negative = bool(classes & {C.VERIFIED_NON_COMPLIANT, C.CONFLICTING_EVIDENCE})
        if positive and negative:
            ev: list[Evidence] = []
            for f in fs:
                ev += [e for e in f.evidence if e not in ev]
            desc = "; ".join(f"{f.agent}: {f.classification.value} ({f.observed_value})" for f in fs)
            out.append(Finding(
                agent="OT-ORCHESTRATOR", finding_type=FindingType.CROSS_AGENT_CONFLICT,
                requirement_id=fs[0].requirement_id, vendor_id=vendor, subject_key=key,
                title=f"Cross-document conflict: {fs[0].title}", classification=C.CONFLICTING_EVIDENCE,
                expected_value=fs[0].expected_value, observed_value=desc, evidence=ev,
                reasoning="Different documents from this vendor lead to incompatible outcomes for the same item: "
                          + desc + ". Clarify with the vendor before award.",
                confidence=0.9, domain=fs[0].domain, escalation_reason="Agents disagree",
                issue_key=f"{vendor}|{key}"))
    return out


def _review_key(f: Finding) -> tuple:
    machine = (f.machine_classification or f.classification).value
    ev = tuple(sorted((e.filename, e.page or 0, e.excerpt) for e in f.evidence))
    return (f.agent, f.vendor_id, f.requirement_id, machine, ev)


SEVERITY = {C.VERIFIED_NON_COMPLIANT: 3, C.CONFLICTING_EVIDENCE: 2, C.EVIDENCE_INSUFFICIENT: 1, C.VERIFIED_COMPLIANT: 0}


def consolidate(findings: list[Finding]) -> tuple[list[Finding], int]:
    """Deduplicate without losing provenance.

    1. Exact duplicates (same agent, vendor, requirement, classification) are merged: evidence is unioned and
       the dropped finding IDs are kept in ``merged_from``.
    2. Every finding receives an ``issue_key``; findings describing one underlying issue (same item assessed
       by OT-SPEC and OT-BID, the cross-agent conflict about it, or one infrastructure defect repeated per
       vendor) share it. Nothing is deleted — reports count issues by key."""
    out: list[Finding] = []
    index: dict[tuple, Finding] = {}
    merged = 0
    for f in findings:
        k = (f.agent, f.vendor_id, f.requirement_id, f.classification)
        if k in index:
            keep = index[k]
            for e in f.evidence:
                if e not in keep.evidence:
                    keep.evidence.append(e)
            keep.merged_from.append(f.finding_id)
            keep.merged_from.extend(f.merged_from)
            merged += 1
            continue
        index[k] = f
        out.append(f)
    for f in out:
        if not f.issue_key:
            f.issue_key = f"{f.vendor_id or '-'}|{f.subject_key or f.requirement_id}"
    return out, merged


def consolidated_items(findings: list[Finding]) -> dict[tuple, Classification]:
    """Worst outcome per (vendor, item) across agents — the basis of readiness figures (dedup D1/D2)."""
    out: dict[tuple, Classification] = {}
    for f in findings:
        if not f.vendor_id:
            continue
        k = (f.vendor_id, f.subject_key or f.requirement_id)
        if k not in out or SEVERITY[f.classification] > SEVERITY[out[k]]:
            out[k] = f.classification
    return out


def summarise(findings: list[Finding], reqs, bids, pack) -> dict:
    by_class = Counter(f.classification.value for f in findings)
    vendors = sorted({f.vendor_id for f in findings if f.vendor_id})
    per_vendor = {}
    items = consolidated_items(findings)
    for v in vendors:
        vf = [f for f in findings if f.vendor_id == v]
        cnt = Counter(c.value for (vv, _), c in items.items() if vv == v)  # one count per item, worst outcome
        total = sum(cnt.values())
        per_vendor[v] = {
            "assessed": total, **{k: cnt.get(k, 0) for k in [c.value for c in C]},
            "readiness_pct": round(100 * cnt.get(C.VERIFIED_COMPLIANT.value, 0) / total, 1) if total else 0.0,
            "critical_issues": cnt.get(C.VERIFIED_NON_COMPLIANT.value, 0) + cnt.get(C.CONFLICTING_EVIDENCE.value, 0),
            "pending_review": sum(1 for f in vf if f.human_review_status == ReviewStatus.PENDING),
            "total_price": next((b.total_price for b in bids if b.vendor_id == v), None),
            "currency": next((b.currency for b in bids if b.vendor_id == v), None),
            "price_comparable": next((b.price_comparable for b in bids if b.vendor_id == v), None),
        }
    issue_keys = {f.issue_key for f in findings if f.classification != C.VERIFIED_COMPLIANT}
    return {
        "unique_open_issues": len(issue_keys),
        "assurance": dict(Counter(f.assurance_level.value for f in findings)),
        "counting_note": "Vendor counts are per item (worst outcome across agents); 'findings_total' counts every "
                         "agent finding; 'unique_open_issues' groups findings that describe one underlying issue.",
        "requirements_total": len(reqs),
        "requirements_parsed": sum(1 for r in reqs if r.parse_status == "parsed"),
        "requirements_unparsed": sum(1 for r in reqs if r.parse_status == "unparsed"),
        "findings_total": len(findings),
        "by_classification": {c.value: by_class.get(c.value, 0) for c in C},
        "by_agent": dict(Counter(f.agent for f in findings)),
        "pending_review": sum(1 for f in findings if f.human_review_status == ReviewStatus.PENDING),
        "engineering_review": sum(1 for f in findings if f.requires_engineering_review),
        "cross_agent_conflicts": sum(1 for f in findings if f.finding_type == FindingType.CROSS_AGENT_CONFLICT),
        "vendors": per_vendor,
        "domain_pack": pack.name,
    }
