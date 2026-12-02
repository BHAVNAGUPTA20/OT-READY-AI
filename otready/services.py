"""Application services shared by the Streamlit dashboard, the REST API and the MCP server."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

from .agents.orchestrator import Orchestrator
from .config import ROOT, get_settings
from .db import Database
from .models import (AgentOptions, AgentRequest, DocumentInput, Finding, OrchestratorResult, Requirement,
                     VendorBidSummary)

DEMO_PROJECT_ID = "PRJ-ORION"
DEMO_DIR = ROOT / "data" / "projects" / "orion"


def get_db() -> Database:
    return Database()


def ensure_demo_documents(folder: Path = DEMO_DIR, variant: str = "dev") -> dict:
    from .synthetic.orion import generate

    manifest = Path(folder) / "manifest.json"
    if manifest.exists():
        return json.loads(manifest.read_text())
    return generate(folder, variant)


def load_demo_project(db: Database, folder: Path = DEMO_DIR, project_id: str = DEMO_PROJECT_ID,
                      variant: str = "dev") -> str:
    m = ensure_demo_documents(folder, variant)
    # Shown as an Evaluation Workspace with an "Illustrative Dataset" classification (is_synthetic=True keeps the
    # flag explicit in data and exports).
    db.create_project("PROJECT ORION", "Operating theatre equipment and infrastructure assessment (6 theatres). "
                      "Illustrative dataset for evaluation — not real vendor submissions.", is_synthetic=True,
                      config={"room_config": m["project"]["room_config"], "domain_pack": "ot_healthcare",
                              "theatres": 6}, project_id=project_id)
    existing = {d["filename"] for d in db.list_documents(project_id)}
    for d in m["documents"]:
        if d["filename"] in existing:
            continue
        path = Path(folder) / d["filename"]
        db.add_document(project_id, d["filename"], d["role"], str(path), d["vendor_id"],
                        hashlib.sha256(path.read_bytes()).hexdigest(), doc_id=f"{project_id}-{d['doc_id']}")
    return project_id


def save_upload(db: Database, project_id: str, filename: str, data: bytes, role: str,
                vendor_id: Optional[str]) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)[:120]
    validate_upload(safe, data)
    sha = hashlib.sha256(data).hexdigest()
    folder = get_settings().upload_dir / re.sub(r"[^A-Za-z0-9_-]+", "_", project_id)
    folder.mkdir(parents=True, exist_ok=True)
    # audit fix S-05: content-addressed storage — re-uploading a file with the same name no longer
    # overwrites the bytes that earlier findings cite
    path = folder / f"{sha[:16]}_{safe}"
    if not path.exists():
        path.write_bytes(data)
    return db.add_document(project_id, safe, role, str(path), vendor_id or None, sha)


MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_MAGIC = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}


def validate_upload(filename: str, data: bytes) -> None:
    """Extension allow-list, size limit and magic-byte check (audit fix S-04)."""
    ext = Path(filename).suffix.lower()
    if ext not in {".pdf", ".docx", ".txt", ".md"}:
        raise ValueError("Only PDF, DOCX, TXT and MD files are supported")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit")
    if not data:
        raise ValueError("Empty file")
    magic = _MAGIC.get(ext)
    if magic and not data.startswith(magic):
        raise ValueError(f"File content does not match its {ext} extension")
    if ext in {".txt", ".md"}:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("Text files must be UTF-8")


def allowed_roots() -> list[Path]:
    import os

    extra = [Path(p).resolve() for p in os.getenv("OTREADY_ALLOWED_DOC_ROOTS", "").split(os.pathsep) if p]
    return [(ROOT / "data").resolve(), get_settings().upload_dir.resolve(), *extra]


def enforce_path_policy(documents) -> None:
    """Audit fix S-03: API/MCP callers may only reference server files inside the allowed roots.
    Previously any readable .pdf/.docx/.txt/.md on the server could be parsed and echoed back."""
    roots = allowed_roots()
    for d in documents:
        if d.path:
            p = Path(d.path).resolve()
            if not any(p == r or r in p.parents for r in roots):
                raise PermissionError(f"Path not permitted: {d.path}")
        if d.content_b64 and len(d.content_b64) > MAX_UPLOAD_BYTES * 4 // 3 + 4:
            raise ValueError("Inline document exceeds size limit")


def build_request(db: Database, project_id: str, use_llm: Optional[bool] = None) -> AgentRequest:
    project = db.get_project(project_id)
    if project is None:
        raise KeyError(f"Unknown project {project_id}")
    s = get_settings()
    cfg = project["config"]
    docs = [DocumentInput(doc_id=d["id"], role=d["role"], vendor_id=d["vendor_id"], path=d["path"],
                          filename=d["filename"]) for d in db.list_documents(project_id)]
    return AgentRequest(project_id=project_id, documents=docs, options=AgentOptions(
        use_llm=s.use_llm if use_llm is None else use_llm, domain_pack=cfg.get("domain_pack", s.domain_pack),
        review_threshold=s.review_threshold, room_config=cfg.get("room_config", {})))


def run_project(db: Database, project_id: str, use_llm: Optional[bool] = None) -> OrchestratorResult:
    return Orchestrator(db).run(build_request(db, project_id, use_llm))


def latest_state(db: Database, project_id: str) -> Optional[dict]:
    """Latest analysis for a project, with human review decisions applied."""
    job = db.latest_job(project_id)
    if not job:
        return None
    findings = db.get_findings(job["id"])
    reqs = [Requirement.model_validate(r) for r in (db.get_artifact(job["id"], "requirements") or [])]
    bids = [VendorBidSummary.model_validate(b) for b in (db.get_artifact(job["id"], "bid_summaries") or [])]
    # audit fix H-03: the stored summary is a snapshot taken before any human review; recompute it so
    # dashboards and reports reflect approvals/overrides
    from .agents.orchestrator import summarise
    from .domain.lexicon import load_pack

    project = db.get_project(project_id) or {"config": {}}
    summary = summarise(findings, reqs, bids, load_pack(project["config"].get("domain_pack", "ot_healthcare")))
    summary["warnings"] = job["summary"].get("warnings", [])
    summary["llm_used"] = job["summary"].get("llm_used", False)
    job = {**job, "summary": summary, "summary_at_run": job["summary"]}
    return {"job": job, "findings": findings, "requirements": reqs, "bid_summaries": bids,
            "validation_issues": db.get_artifact(job["id"], "validation_issues") or []}


def findings_table(findings: list[Finding]) -> list[dict]:
    rows = []
    for f in findings:
        e = f.evidence[0] if f.evidence else None
        rows.append({
            "Finding ID": f.finding_id, "Agent": f.agent, "Type": f.finding_type.value,
            "Requirement ID": f.requirement_id, "Vendor ID": f.vendor_id or "—", "Item": f.title,
            "Classification": f.classification.value, "Expected": f.expected_value, "Observed": f.observed_value,
            "Source document": e.filename if e else "—",
            "Page/Section": ", ".join(x for x in [f"p.{e.page}" if e and e.page else None,
                                                  e.section if e else None] if x) or "—",
            "Evidence excerpt": e.excerpt if e else "—", "Reasoning": f.reasoning, "Confidence": f.confidence,
            "Human review": f.human_review_status.value, "Assurance": f.assurance_level.value,
            "Engineering review": f.requires_engineering_review,
            "Issue group": f.issue_key or "—", "Domain": f.domain or "—"})
    return rows
