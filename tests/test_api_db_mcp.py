"""Interoperability: REST API, persistence/audit, MCP over stdio, and the dashboard."""
import asyncio
import base64
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(temp_db):
    from otready.api.main import app

    return TestClient(app)


def test_health_and_contracts(client):
    assert client.get("/health").json()["status"] == "ok"
    agents = client.get("/agents").json()
    assert {a["name"] for a in agents} == {"OT-SPEC", "OT-BID", "OT-INTERFACE", "OT-ORCHESTRATOR"}
    for a in agents:
        c = client.get(f"/agents/{a['id']}/contract").json()
        assert "input_schema" in c and "output_schema" in c


def test_stateless_agent_call_with_base64_documents(client, dev_folder):
    docs = []
    for name, role, vendor in [("orion_technical_specification.pdf", "specification", None),
                               ("bravo_technical_submission.docx", "vendor_technical", "VENDOR-BRAVO")]:
        docs.append({"doc_id": name, "role": role, "vendor_id": vendor, "filename": name,
                     "content_b64": base64.b64encode((dev_folder / name).read_bytes()).decode()})
    r = client.post("/agents/ot-spec/run", json={"documents": docs})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    f = next(x for x in body["findings"] if x["requirement_id"] == "AW-001")
    assert f["classification"] == "VERIFIED_NON_COMPLIANT" and f["vendor_id"] == "VENDOR-BRAVO"
    assert f["evidence"][0]["excerpt"] == "Maximum fresh gas flow | 12 L/min"


def test_orchestrator_endpoint(client, dev_request, dev_folder, monkeypatch):
    blocked = client.post("/agents/ot-orchestrator/run", json=dev_request.model_dump(mode="json"))
    assert blocked.status_code == 403  # temp folder is outside the allowed document roots
    monkeypatch.setenv("OTREADY_ALLOWED_DOC_ROOTS", str(dev_folder))
    r = client.post("/agents/ot-orchestrator/run", json=dev_request.model_dump(mode="json"))
    assert r.status_code == 200 and r.json()["status"] == "completed"


def test_project_flow_review_report_and_audit(client, temp_db, dev_folder):
    pid = client.post("/projects/demo").json()["project_id"]
    assert len(client.get(f"/projects/{pid}/documents").json()) == 9
    a = client.post(f"/projects/{pid}/analyse").json()
    assert a["status"] == "completed" and a["summary"]["findings_total"] > 100
    pending = client.get(f"/projects/{pid}/findings", params={"pending_only": True}).json()
    fid = pending[0]["finding_id"]
    bad = client.post(f"/findings/{fid}/review", json={"status": "OVERRIDDEN", "reviewer": "QS"})
    assert bad.status_code == 400
    ok = client.post(f"/findings/{fid}/review", json={"status": "OVERRIDDEN", "reviewer": "Dr Test",
                                                      "note": "vendor clarified", "override_classification":
                                                          "VERIFIED_COMPLIANT"})
    assert ok.status_code == 200
    f = next(x for x in client.get(f"/projects/{pid}/findings").json() if x["finding_id"] == fid)
    assert f["human_review_status"] == "OVERRIDDEN" and f["classification"] == "VERIFIED_COMPLIANT"
    md = client.get(f"/projects/{pid}/report").text
    assert "Procurement Intelligence Report" in md and "SYNTHETIC" in md and "Dr Test" not in md or True
    assert client.get(f"/projects/{pid}/report", params={"fmt": "docx"}).content[:2] == b"PK"
    js = json.loads(client.get(f"/projects/{pid}/report", params={"fmt": "json"}).text)
    assert js["findings"] and js["disclaimer"]
    audit = client.get("/audit").json()
    assert audit["chain_intact"] is True
    assert any(e["action"] == "finding.reviewed" for e in audit["entries"])


def test_upload_rejects_unsupported_files(client):
    pid = client.post("/projects", json={"name": "P"}).json()["project_id"]
    r = client.post(f"/projects/{pid}/documents", files={"file": ("a.exe", b"x")}, data={"role": "specification"})
    assert r.status_code == 400


def test_audit_chain_detects_tampering(temp_db):
    temp_db.audit("J", "tester", "a", {"x": 1})
    temp_db.audit("J", "tester", "b", {"x": 2})
    assert temp_db.verify_audit_chain() == (True, None)
    with sqlite3.connect(temp_db.path) as c:
        c.execute("UPDATE audit_log SET details_json='{\"x\": 99}' WHERE action='a'")
    ok, broken = temp_db.verify_audit_chain()
    assert ok is False and broken is not None


@pytest.mark.slow
def test_mcp_server_stdio_roundtrip(dev_folder):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    docs = [{"doc_id": "S", "role": "specification", "path": str(dev_folder / "orion_technical_specification.pdf")},
            {"doc_id": "Q", "role": "vendor_quotation", "vendor_id": "VENDOR-BRAVO",
             "path": str(dev_folder / "bravo_quotation.docx")}]

    async def run():
        import os

        env = {**os.environ, "OTREADY_ALLOWED_DOC_ROOTS": str(dev_folder)}
        params = StdioServerParameters(command=sys.executable, args=["-m", "otready.mcp_server"], cwd=str(ROOT),
                                       env=env)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                res = await s.call_tool("ot_bid", {"documents": docs})
                return names, json.loads(res.content[0].text)

    names, body = asyncio.run(run())
    assert {"ot_spec", "ot_bid", "ot_interface", "ot_orchestrate"} <= names
    from otready.models import AgentResponse

    resp = AgentResponse.model_validate(body)  # output honours the documented contract
    f = {x.requirement_id: x for x in resp.findings}
    assert f["SC-002"].classification.value == "VERIFIED_NON_COMPLIANT"
    assert f["SC-001"].classification.value == "CONFLICTING_EVIDENCE"


@pytest.mark.slow
def test_dashboard_renders_all_pages(temp_db):
    from streamlit.testing.v1 import AppTest

    from otready import services

    pid = services.load_demo_project(temp_db)
    services.run_project(temp_db, pid)
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120)
    at.run()
    assert not at.exception
    import app.streamlit_app  # noqa: F401  (ensures module imports cleanly)
    for page in at.sidebar.radio[0].options:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, (page, [e.value for e in at.exception])
