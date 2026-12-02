"""Pydantic data contracts shared by every agent, the API and the MCP server."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


# --------------------------------------------------------------------------- enums
class Classification(str, Enum):
    VERIFIED_COMPLIANT = "VERIFIED_COMPLIANT"
    VERIFIED_NON_COMPLIANT = "VERIFIED_NON_COMPLIANT"
    EVIDENCE_INSUFFICIENT = "EVIDENCE_INSUFFICIENT"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"


CLASS_LABELS = {
    Classification.VERIFIED_COMPLIANT: "Verified compliant",
    Classification.VERIFIED_NON_COMPLIANT: "Verified non-compliant",
    Classification.EVIDENCE_INSUFFICIENT: "Evidence insufficient",
    Classification.CONFLICTING_EVIDENCE: "Conflicting evidence",
}


class ReviewStatus(str, Enum):
    PENDING = "PENDING"
    NOT_REQUIRED = "NOT_REQUIRED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    OVERRIDDEN = "OVERRIDDEN"


class DocRole(str, Enum):
    SPECIFICATION = "specification"
    VENDOR_TECHNICAL = "vendor_technical"
    VENDOR_QUOTATION = "vendor_quotation"
    INFRA_GAS = "infra_gas"
    INFRA_ELECTRICAL = "infra_electrical"
    OTHER = "other"


class AssuranceLevel(str, Enum):
    """How far a finding has been assured — shown everywhere a finding is shown."""
    MACHINE_ASSESSED = "MACHINE_ASSESSED"      # rule output; citations not (yet) independently re-verified
    EVIDENCE_VERIFIED = "EVIDENCE_VERIFIED"    # every cited excerpt re-located verbatim in the source document
    HUMAN_APPROVED = "HUMAN_APPROVED"          # a named reviewer agreed with the finding
    HUMAN_OVERRIDDEN = "HUMAN_OVERRIDDEN"      # a named reviewer replaced the machine classification
    HUMAN_REJECTED = "HUMAN_REJECTED"          # a named reviewer judged the finding wrong


class FindingType(str, Enum):
    REQUIREMENT_COMPLIANCE = "requirement_compliance"
    MISSING_ACCESSORY = "missing_accessory"
    SCOPE_GAP = "scope_gap"
    HIDDEN_EXCLUSION = "hidden_exclusion"
    INTERFACE_CHECK = "interface_check"
    UNDOCUMENTED_DEPENDENCY = "undocumented_dependency"
    CROSS_AGENT_CONFLICT = "cross_agent_conflict"
    UNPARSED_REQUIREMENT = "unparsed_requirement"


# --------------------------------------------------------------------------- documents
class Segment(BaseModel):
    """One addressable unit of text (a PDF text block, a DOCX paragraph or table row)."""

    index: int
    page: Optional[int] = None  # 1-based PDF page; None for DOCX
    section: Optional[str] = None  # nearest heading
    text: str

    @property
    def locator(self) -> str:
        parts = []
        if self.page is not None:
            parts.append(f"p.{self.page}")
        if self.section:
            parts.append(f"§ {self.section}")
        return ", ".join(parts) or f"segment {self.index}"


class ParsedDocument(BaseModel):
    doc_id: str
    filename: str
    role: DocRole
    vendor_id: Optional[str] = None
    sha256: str
    page_count: Optional[int] = None
    segments: list[Segment]


class DocumentInput(BaseModel):
    """How a caller hands a document to an agent: a server-side path or base64 content."""

    doc_id: str
    role: DocRole
    vendor_id: Optional[str] = Field(None, description="Vendor/contractor identifier for submissions")
    path: Optional[str] = None
    content_b64: Optional[str] = None
    filename: Optional[str] = None


# --------------------------------------------------------------------------- evidence
class Evidence(BaseModel):
    doc_id: str
    filename: str
    page: Optional[int] = None
    section: Optional[str] = None
    segment_index: Optional[int] = None
    excerpt: str
    verified: bool = Field(False, description="Excerpt confirmed to exist verbatim at the cited location")


class Requirement(BaseModel):
    requirement_id: str
    category: Optional[str] = None
    parameter_key: Optional[str] = None
    kind: Optional[str] = None  # numeric | range | feature | accessory | document | scope
    operator: Optional[str] = None  # min | max | covers | within | present | included | submitted | eq
    value: Optional[float] = None
    value_max: Optional[float] = None
    unit: Optional[str] = None
    text: str
    source: Evidence
    qualifiers: list[str] = Field(default_factory=list,
                                  description="Scope qualifiers that must ALL be evidenced, e.g. ['adult','paediatric']")
    quantity: Optional[float] = Field(None, description="Minimum quantity for accessory requirements")
    extraction_method: Literal["deterministic", "llm"] = "deterministic"
    parse_status: Literal["parsed", "unparsed"] = "parsed"
    parse_note: Optional[str] = None

    @property
    def expected_display(self) -> str:
        from .validation.units import pretty_unit

        u = f" {pretty_unit(self.unit)}" if pretty_unit(self.unit) else ""
        if self.operator == "min":
            return f"≥ {_fmt(self.value)}{u}"
        if self.operator == "max":
            return f"≤ {_fmt(self.value)}{u}"
        if self.operator == "covers":
            return f"range covering {_fmt(self.value)}–{_fmt(self.value_max)}{u}"
        if self.operator == "within":
            return f"within {_fmt(self.value)}–{_fmt(self.value_max)}{u}"
        if self.operator == "eq":
            return f"= {_fmt(self.value)}{u}"
        if self.operator in {"present", "included", "submitted"}:
            base = {"present": "Provided / included", "included": "Included in offered price",
                    "submitted": "Document submitted"}[self.operator]
            extra = []
            if self.quantity and self.quantity > 1:
                extra.append(f"qty ≥ {self.quantity:g}")
            if self.qualifiers:
                extra.append("covering " + " + ".join(self.qualifiers))
            return base + (f" ({'; '.join(extra)})" if extra else "")
        return "See requirement text"


def _fmt(v: Optional[float]) -> str:
    if v is None:
        return "?"
    return f"{v:g}"


class Finding(BaseModel):
    finding_id: str = Field(default_factory=lambda: new_id("F"))
    agent: str
    finding_type: FindingType
    requirement_id: str
    vendor_id: Optional[str] = None
    subject_key: Optional[str] = None
    title: str
    classification: Classification
    expected_value: Optional[str] = None
    observed_value: Optional[str] = None
    evidence: list[Evidence] = Field(default_factory=list)
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)
    requires_engineering_review: bool = False
    human_review_status: ReviewStatus = ReviewStatus.PENDING
    escalation_reason: Optional[str] = None
    domain: Optional[str] = None  # e.g. "medical_gas", "electrical", "anaesthesia_workstation"
    issue_key: Optional[str] = Field(None, description="Findings sharing a key describe one underlying issue")
    root_cause_party: Optional[str] = Field(None, description="vendor | infrastructure | compatibility")
    merged_from: list[str] = Field(default_factory=list, description="IDs of exact duplicates merged into this one")
    machine_classification: Optional[Classification] = Field(
        None, description="Original machine classification, preserved when a human overrides it")
    review_carried_from: Optional[str] = Field(None, description="Finding ID whose human review was carried forward")

    @property
    def assurance_level(self) -> AssuranceLevel:
        if self.human_review_status == ReviewStatus.APPROVED:
            return AssuranceLevel.HUMAN_APPROVED
        if self.human_review_status == ReviewStatus.OVERRIDDEN:
            return AssuranceLevel.HUMAN_OVERRIDDEN
        if self.human_review_status == ReviewStatus.REJECTED:
            return AssuranceLevel.HUMAN_REJECTED
        if self.evidence and all(e.verified for e in self.evidence):
            return AssuranceLevel.EVIDENCE_VERIFIED
        return AssuranceLevel.MACHINE_ASSESSED

    # convenience accessors required by the evidence system
    @property
    def source_document(self) -> Optional[str]:
        return self.evidence[0].filename if self.evidence else None

    @property
    def location(self) -> Optional[str]:
        if not self.evidence:
            return None
        e = self.evidence[0]
        return ", ".join(x for x in [f"p.{e.page}" if e.page else None, e.section] if x)


# --------------------------------------------------------------------------- agent IO
class AgentOptions(BaseModel):
    use_llm: bool = False
    domain_pack: str = "ot_healthcare"
    review_threshold: float = 0.80
    room_config: dict[str, int] = Field(
        default_factory=dict, description="Equipment category -> quantity per operating theatre"
    )


class AgentRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: new_id("REQ"))
    project_id: Optional[str] = None
    documents: list[DocumentInput]
    options: AgentOptions = Field(default_factory=AgentOptions)
    requirements: Optional[list[Requirement]] = Field(
        None, description="Optional pre-extracted requirements (skips extraction)"
    )


class VendorBidSummary(BaseModel):
    vendor_id: str
    quotation_doc: Optional[str] = None
    total_price: Optional[float] = None
    currency: Optional[str] = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    scope: dict[str, str] = Field(default_factory=dict)  # scope key -> status label
    accessories: dict[str, str] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list)
    price_comparable: bool = True
    comparability_note: Optional[str] = None


class AgentResponse(BaseModel):
    agent: str
    agent_version: str
    request_id: str
    status: Literal["completed", "partial", "failed"]
    started_at: str
    finished_at: str
    findings: list[Finding] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    bid_summaries: list[VendorBidSummary] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    llm_used: bool = False

    @property
    def escalations(self) -> int:
        return sum(1 for f in self.findings if f.human_review_status == ReviewStatus.PENDING)


class OrchestratorResult(BaseModel):
    job_id: str
    project_id: Optional[str]
    status: Literal["completed", "partial", "failed"]
    started_at: str
    finished_at: str
    steps: list[dict[str, Any]]
    findings: list[Finding]
    requirements: list[Requirement]
    bid_summaries: list[VendorBidSummary]
    validation_issues: list[str]
    summary: dict[str, Any]
