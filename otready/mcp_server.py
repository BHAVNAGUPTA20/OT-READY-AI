"""MCP server exposing every OT-READY agent as a tool (stdio transport by default).

Run:   python -m otready.mcp_server
Claude Desktop / other MCP clients: command "python", args ["-m", "otready.mcp_server"], cwd = project root.
"""
from __future__ import annotations

from typing import Any, Optional

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server  # type: ignore

from . import DISCLAIMER, services
from .agents.bid import BidAgent
from .agents.interface import InterfaceAgent
from .agents.orchestrator import Orchestrator
from .agents.spec import SpecAgent
from .models import AgentOptions, AgentRequest, DocumentInput, ReviewStatus

mcp = _Server(name="ot-ready-ai", instructions=(
    "OT-READY AI specialist agents for operating theatre procurement assurance. Each tool takes a list of "
    "documents {doc_id, role, vendor_id, path | content_b64, filename} where role is one of specification, "
    "vendor_technical, vendor_quotation, infra_gas, infra_electrical. " + DISCLAIMER))


def _request(documents: list[dict[str, Any]], options: Optional[dict[str, Any]]) -> AgentRequest:
    req = AgentRequest(documents=[DocumentInput.model_validate(d) for d in documents],
                       options=AgentOptions.model_validate(options or {}))
    services.enforce_path_policy(req.documents)  # audit fix S-03: no arbitrary file reads via MCP
    return req


@mcp.tool()
def list_agents() -> dict:
    """List the OT-READY agents and what each one does."""
    agents = [SpecAgent(), BidAgent(), InterfaceAgent(), Orchestrator()]
    return {"agents": [{"name": a.name, "version": a.version, "description": a.description} for a in agents]}


@mcp.tool()
def ot_spec(documents: list[dict[str, Any]], options: Optional[dict[str, Any]] = None) -> dict:
    """OT-SPEC: extract requirements from specifications and check vendor technical submissions."""
    return SpecAgent().run(_request(documents, options)).model_dump(mode="json")


@mcp.tool()
def ot_bid(documents: list[dict[str, Any]], options: Optional[dict[str, Any]] = None) -> dict:
    """OT-BID: compare vendor quotations — scope, hidden exclusions, missing accessories, prices as stated."""
    return BidAgent().run(_request(documents, options)).model_dump(mode="json")


@mcp.tool()
def ot_interface(documents: list[dict[str, Any]], options: Optional[dict[str, Any]] = None) -> dict:
    """OT-INTERFACE: check equipment gas/electrical interface needs against infrastructure submissions."""
    return InterfaceAgent().run(_request(documents, options)).model_dump(mode="json")


@mcp.tool()
def ot_orchestrate(documents: list[dict[str, Any]], options: Optional[dict[str, Any]] = None) -> dict:
    """OT-ORCHESTRATOR: run all specialists, validate citations, detect cross-agent conflicts, summarise."""
    return Orchestrator(None).run(_request(documents, options)).model_dump(mode="json")


@mcp.tool()
def analyse_project(project_id: str) -> dict:
    """Run the full analysis on a stored project (see list_projects) and persist results and audit trail."""
    r = services.run_project(services.get_db(), project_id)
    return {"job_id": r.job_id, "status": r.status, "summary": r.summary}


@mcp.tool()
def list_projects() -> dict:
    """List stored projects."""
    return {"projects": [{"id": p["id"], "name": p["name"], "synthetic": bool(p["is_synthetic"])}
                         for p in services.get_db().list_projects()]}


@mcp.tool()
def get_findings(project_id: str, classification: Optional[str] = None, pending_only: bool = False) -> dict:
    """Findings from a project's latest analysis, optionally filtered by classification or pending review."""
    st = services.latest_state(services.get_db(), project_id)
    if not st:
        return {"error": "No completed analysis for this project"}
    fs = st["findings"]
    if classification:
        fs = [f for f in fs if f.classification.value == classification]
    if pending_only:
        fs = [f for f in fs if f.human_review_status == ReviewStatus.PENDING]
    return {"count": len(fs), "findings": [f.model_dump(mode="json") for f in fs]}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
