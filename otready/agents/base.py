"""Common agent behaviour: contract metadata, timing, error capture and review escalation."""
from __future__ import annotations

import traceback
from abc import ABC, abstractmethod
from typing import Any

from ..domain.lexicon import load_pack
from ..ingestion.parsers import parse_many
from ..validation.guard import verify_evidence
from ..models import (AgentRequest, AgentResponse, Classification, Finding, ParsedDocument,
                      ReviewStatus, utcnow)


class BaseAgent(ABC):
    name: str = "BASE"
    version: str = "0.1.0"
    description: str = ""
    accepts_roles: list[str] = []

    def contract(self) -> dict[str, Any]:
        return {
            "agent": self.name,
            "version": self.version,
            "description": self.description,
            "accepts_document_roles": self.accepts_roles,
            "input_schema": AgentRequest.model_json_schema(),
            "output_schema": AgentResponse.model_json_schema(),
            "guarantees": [
                "Structured JSON output validated by Pydantic",
                "Every finding cites document, page/section and verbatim excerpt",
                "Missing evidence is classified EVIDENCE_INSUFFICIENT, never compliant",
                "Compliance decided by deterministic rules; LLM used only for extraction",
                "Uncertain findings are escalated to the human review queue",
            ],
        }

    def run(self, request: AgentRequest) -> AgentResponse:
        started = utcnow()
        resp = AgentResponse(agent=self.name, agent_version=self.version, request_id=request.request_id,
                             status="completed", started_at=started, finished_at=started)
        try:
            pack = load_pack(request.options.domain_pack)
            parsed, errors = parse_many(request.documents)
            resp.errors.extend(errors)
            self._run(request, parsed, pack, resp)
            # audit fix: evidence is verified independently of the code that produced it, so even a
            # standalone agent call (API/MCP) never returns self-certified "verified" evidence
            docs = {p.doc_id: p for p in parsed}
            for f in resp.findings:
                for ev in f.evidence:
                    ev.verified = verify_evidence(ev, docs)[0]
            escalate(resp.findings, request.options.review_threshold)
            if errors:
                resp.status = "partial"
        except Exception as exc:  # never crash the caller; report honestly
            resp.status = "failed"
            resp.errors.append(f"{type(exc).__name__}: {exc}")
            resp.errors.append(traceback.format_exc(limit=3))
        resp.finished_at = utcnow()
        return resp

    @abstractmethod
    def _run(self, request: AgentRequest, parsed: list[ParsedDocument], pack, resp: AgentResponse) -> None: ...


def escalate(findings: list[Finding], threshold: float) -> None:
    """Route anything that is not a confident, evidenced compliance result to human review."""
    for f in findings:
        if f.human_review_status not in (ReviewStatus.PENDING, ReviewStatus.NOT_REQUIRED):
            continue  # already reviewed
        reasons = []
        if f.classification != Classification.VERIFIED_COMPLIANT:
            reasons.append(f.classification.value.replace("_", " ").lower())
        if f.confidence < threshold:
            reasons.append(f"confidence {f.confidence:.2f} below threshold {threshold:.2f}")
        if f.requires_engineering_review:
            reasons.append("qualified engineering review required")
        if not f.evidence and f.classification != Classification.EVIDENCE_INSUFFICIENT:
            reasons.append("no evidence attached")
        if reasons:
            f.human_review_status = ReviewStatus.PENDING
            prior = [x.strip() for x in (f.escalation_reason or "").split(";") if x.strip()]
            f.escalation_reason = "; ".join(dict.fromkeys(prior + reasons))  # idempotent across layers
        else:
            f.human_review_status = ReviewStatus.NOT_REQUIRED
