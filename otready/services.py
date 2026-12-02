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
    db.create_project(m["project"]["name"], m["project"]["description"], is_synthetic=True,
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
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)
    if Path(safe).suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}:
        raise ValueError("Only PDF, DOCX, TXT and MD files are supported")
    folder = get_settings().upload_dir / project_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / safe
    path.write_bytes(data)
    return db.add_document(project_id, safe, role, str(path), vendor_id or None, hashlib.sha256(data).hexdigest())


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
            "Human review": f.human_review_status.value, "Engineering review": f.requires_engineering_review,
            "Domain": f.domain or "—"})
    return rows
