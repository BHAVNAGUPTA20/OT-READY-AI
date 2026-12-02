import json
import os
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def dev_folder(tmp_path_factory) -> Path:
    from otready.synthetic.orion import generate

    folder = tmp_path_factory.mktemp("orion_dev")
    generate(folder, "dev")
    return folder


@pytest.fixture(scope="session")
def dev_manifest(dev_folder) -> dict:
    return json.loads((dev_folder / "manifest.json").read_text())


@pytest.fixture(scope="session")
def dev_request(dev_folder):
    from otready.evaluation import request_from_manifest

    return request_from_manifest(dev_folder)


@pytest.fixture(scope="session")
def dev_result(dev_request):
    from otready.agents.orchestrator import Orchestrator

    return Orchestrator(None).run(dev_request)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("OTREADY_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("OTREADY_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from otready.db import Database

    return Database(tmp_path / "test.db")


def findings_by(result, agent):
    return {(f.vendor_id, f.requirement_id): f for f in result.findings if f.agent == agent}
