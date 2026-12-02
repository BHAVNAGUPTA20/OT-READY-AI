"""FastAPI backend: every agent is independently callable with a documented contract.

Run:  uvicorn otready.api.main:app --reload      Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel

from .. import DISCLAIMER, __version__
from ..agents.bid import BidAgent
from ..agents.interface import InterfaceAgent
from ..agents.orchestrator import Orchestrator
from ..agents.spec import SpecAgent
from ..db import Database
from ..models import AgentRequest, AgentResponse, Classification, OrchestratorResult, ReviewStatus
from ..reporting import report
from .. import services

app = FastAPI(title="OT-READY AI API", version=__version__,
              description="Operating Theatre Intelligence & Procurement Assurance Platform. " + DISCLAIMER)

AGENTS = {"ot-spec": SpecAgent(), "ot-bid": BidAgent(), "ot-interface": InterfaceAgent()}


def db() -> Database:
    return services.get_db()


@app.get("/health")
def health():
    from ..config import get_settings

    s = get_settings()
    return {"status": "ok", "version": __version__, "llm_configured": s.llm_available, "llm_enabled": s.use_llm}


# ------------------------------------------------------------------ agent contracts & stateless calls
@app.get("/agents")
def list_agents():
    out = [{"id": k, "name": a.name, "version": a.version, "description": a.description,
            "endpoint": f"/agents/{k}/run"} for k, a in AGENTS.items()]
    o = Orchestrator()
    out.append({"id": "ot-orchestrator", "name": o.name, "version": o.version, "description": o.description,
                "endpoint": "/agents/ot-orchestrator/run"})
    return out


@app.get("/agents/{agent_id}/contract")
def agent_contract(agent_id: str):
    if agent_id == "ot-orchestrator":
        return Orchestrator().contract()
    if agent_id not in AGENTS:
        raise HTTPException(404, "Unknown agent")
    return AGENTS[agent_id].contract()


def _guard(request: AgentRequest) -> None:
    try:
        services.enforce_path_policy(request.documents)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    except ValueError as exc:
        raise HTTPException(413, str(exc))


@app.post("/agents/ot-orchestrator/run", response_model=OrchestratorResult)
def run_orchestrator(request: AgentRequest, persist: bool = False):
    _guard(request)
    return Orchestrator(db() if persist else None).run(request)


@app.post("/agents/{agent_id}/run", response_model=AgentResponse)
def run_agent(agent_id: str, request: AgentRequest):
    if agent_id not in AGENTS:
        raise HTTPException(404, "Unknown agent (use /agents/ot-orchestrator/run for the orchestrator)")
    _guard(request)
    return AGENTS[agent_id].run(request)


# ------------------------------------------------------------------ projects
class ProjectIn(BaseModel):
    name: str
    description: str = ""
    room_config: dict[str, int] = {"AW": 1, "VT": 1, "PM": 1}
    domain_pack: str = "ot_healthcare"


@app.get("/projects")
def list_projects():
    return db().list_projects()


@app.post("/projects")
def create_project(p: ProjectIn):
    pid = db().create_project(p.name, p.description, config={"room_config": p.room_config,
                                                              "domain_pack": p.domain_pack})
    return {"project_id": pid}


@app.post("/projects/demo")
def create_demo():
    return {"project_id": services.load_demo_project(db())}


@app.get("/projects/{project_id}/documents")
def list_documents(project_id: str):
    return db().list_documents(project_id)


@app.post("/projects/{project_id}/documents")
async def upload_document(project_id: str, file: UploadFile = File(...), role: str = Form(...),
                          vendor_id: Optional[str] = Form(None)):
    d = db()
    if d.get_project(project_id) is None:
        raise HTTPException(404, "Unknown project")
    data = await file.read(services.MAX_UPLOAD_BYTES + 1)
    try:
        did = services.save_upload(d, project_id, file.filename, data, role, vendor_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"doc_id": did}


@app.post("/projects/{project_id}/analyse")
def analyse(project_id: str, use_llm: Optional[bool] = None):
    try:
        r = services.run_project(db(), project_id, use_llm)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    return {"job_id": r.job_id, "status": r.status, "summary": r.summary}


@app.get("/projects/{project_id}/findings")
def project_findings(project_id: str, classification: Optional[Classification] = None,
                     vendor_id: Optional[str] = None, pending_only: bool = False):
    st = services.latest_state(db(), project_id)
    if not st:
        raise HTTPException(404, "No completed analysis for this project")
    fs = st["findings"]
    if classification:
        fs = [f for f in fs if f.classification == classification]
    if vendor_id:
        fs = [f for f in fs if f.vendor_id == vendor_id]
    if pending_only:
        fs = [f for f in fs if f.human_review_status == ReviewStatus.PENDING]
    return [f.model_dump(mode="json") for f in fs]


@app.get("/projects/{project_id}/report")
def project_report(project_id: str, fmt: str = "md"):
    d = db()
    st, proj = services.latest_state(d, project_id), d.get_project(project_id)
    if not st or not proj:
        raise HTTPException(404, "No completed analysis for this project")
    if fmt == "json":
        return Response(report.to_json(proj, st), media_type="application/json")
    if fmt == "docx":
        return Response(report.to_docx(proj, st), media_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            headers={"Content-Disposition": f'attachment; filename="{project_id}_report.docx"'})
    return PlainTextResponse(report.to_markdown(proj, st))


# ------------------------------------------------------------------ jobs, review, audit
@app.get("/jobs")
def jobs(project_id: Optional[str] = None):
    return db().list_jobs(project_id)


class ReviewIn(BaseModel):
    status: ReviewStatus
    reviewer: str
    note: str = ""
    override_classification: Optional[Classification] = None


@app.post("/findings/{finding_id}/review")
def review(finding_id: str, body: ReviewIn):
    if body.status == ReviewStatus.OVERRIDDEN and not body.override_classification:
        raise HTTPException(400, "override_classification is required for OVERRIDDEN")
    if not body.reviewer.strip():
        raise HTTPException(400, "reviewer is required")
    try:
        db().set_review(finding_id, body.status, body.reviewer, body.note,
                        body.override_classification.value if body.override_classification else None)
    except KeyError:
        raise HTTPException(404, "Unknown finding")
    return {"ok": True}


@app.get("/audit")
def audit(job_id: Optional[str] = None, limit: int = 200):
    d = db()
    ok, broken = d.verify_audit_chain()
    return {"chain_intact": ok, "first_broken_entry": broken, "entries": d.audit_entries(job_id, limit)}
