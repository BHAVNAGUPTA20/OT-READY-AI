"""SQLite persistence: projects, documents, jobs, findings, review decisions and a hash-chained audit log."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from .config import get_settings
from .models import Classification, Finding, ReviewStatus, new_id, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT, is_synthetic INTEGER DEFAULT 0,
  config_json TEXT DEFAULT '{}', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), filename TEXT NOT NULL,
  role TEXT NOT NULL, vendor_id TEXT, path TEXT NOT NULL, sha256 TEXT, uploaded_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, project_id TEXT, status TEXT NOT NULL, steps_json TEXT DEFAULT '[]',
  summary_json TEXT DEFAULT '{}', error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS findings (
  id TEXT PRIMARY KEY, job_id TEXT NOT NULL, project_id TEXT, agent TEXT, vendor_id TEXT, requirement_id TEXT,
  classification TEXT, review_status TEXT, reviewer TEXT, review_note TEXT, reviewed_at TEXT,
  json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS artifacts (
  job_id TEXT NOT NULL, kind TEXT NOT NULL, json TEXT NOT NULL, PRIMARY KEY (job_id, kind));
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, job_id TEXT, actor TEXT NOT NULL,
  action TEXT NOT NULL, details_json TEXT, prev_hash TEXT, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_findings_job ON findings(job_id);
CREATE INDEX IF NOT EXISTS ix_docs_project ON documents(project_id);
"""


class Database:
    def __init__(self, path: Optional[Path | str] = None):
        self.path = Path(path) if path else get_settings().db_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # ------------------------------------------------------------ projects
    def create_project(self, name: str, description: str = "", is_synthetic: bool = False,
                       config: Optional[dict] = None, project_id: Optional[str] = None) -> str:
        pid = project_id or new_id("PRJ")
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO projects VALUES (?,?,?,?,?,?)",
                      (pid, name, description, int(is_synthetic), json.dumps(config or {}), utcnow()))
        self.audit(None, "user", "project.created", {"project_id": pid, "name": name})
        return pid

    def list_projects(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
        return [{**dict(r), "config": json.loads(r["config_json"] or "{}")} for r in rows]

    def get_project(self, pid: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        return {**dict(r), "config": json.loads(r["config_json"] or "{}")} if r else None

    def update_project_config(self, pid: str, config: dict) -> None:
        with self.conn() as c:
            c.execute("UPDATE projects SET config_json=? WHERE id=?", (json.dumps(config), pid))
        self.audit(None, "user", "project.config_updated", {"project_id": pid, "config": config})

    def delete_project(self, pid: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM documents WHERE project_id=?", (pid,))
            c.execute("DELETE FROM findings WHERE project_id=?", (pid,))
            c.execute("DELETE FROM projects WHERE id=?", (pid,))
        self.audit(None, "user", "project.deleted", {"project_id": pid})

    # ------------------------------------------------------------ documents
    def add_document(self, project_id: str, filename: str, role: str, path: str, vendor_id: Optional[str] = None,
                     sha256: Optional[str] = None, doc_id: Optional[str] = None) -> str:
        did = doc_id or new_id("DOC")
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,?,?)",
                      (did, project_id, filename, role, vendor_id, path, sha256, utcnow()))
        self.audit(None, "user", "document.added", {"project_id": project_id, "doc_id": did, "filename": filename,
                                                     "role": role, "vendor_id": vendor_id, "sha256": sha256})
        return did

    def list_documents(self, project_id: str) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM documents WHERE project_id=? ORDER BY role, vendor_id, filename", (project_id,))]

    def remove_document(self, doc_id: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        self.audit(None, "user", "document.removed", {"doc_id": doc_id})

    # ------------------------------------------------------------ jobs
    def create_job(self, project_id: Optional[str]) -> str:
        jid = new_id("JOB")
        now = utcnow()
        with self.conn() as c:
            c.execute("INSERT INTO jobs (id, project_id, status, created_at, updated_at) VALUES (?,?,?,?,?)",
                      (jid, project_id, "queued", now, now))
        return jid

    def update_job(self, jid: str, status: Optional[str] = None, steps: Optional[list] = None,
                   summary: Optional[dict] = None, error: Optional[str] = None) -> None:
        sets, vals = ["updated_at=?"], [utcnow()]
        for col, val in (("status", status), ("steps_json", json.dumps(steps) if steps is not None else None),
                         ("summary_json", json.dumps(summary) if summary is not None else None), ("error", error)):
            if val is not None:
                sets.append(f"{col}=?")
                vals.append(val)
        with self.conn() as c:
            c.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", (*vals, jid))

    def list_jobs(self, project_id: Optional[str] = None) -> list[dict]:
        q, a = "SELECT * FROM jobs", ()
        if project_id:
            q, a = q + " WHERE project_id=?", (project_id,)
        with self.conn() as c:
            rows = c.execute(q + " ORDER BY created_at DESC, rowid DESC", a).fetchall()
        return [{**dict(r), "steps": json.loads(r["steps_json"] or "[]"),
                 "summary": json.loads(r["summary_json"] or "{}")} for r in rows]

    def latest_job(self, project_id: str, status: str = "completed") -> Optional[dict]:
        jobs = [j for j in self.list_jobs(project_id) if j["status"] in (status, "partial")]
        return jobs[0] if jobs else None

    # ------------------------------------------------------------ findings & artifacts
    def save_findings(self, job_id: str, project_id: Optional[str], findings: list[Finding]) -> None:
        with self.conn() as c:
            c.executemany("INSERT OR REPLACE INTO findings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
                (f.finding_id, job_id, project_id, f.agent, f.vendor_id, f.requirement_id, f.classification.value,
                 f.human_review_status.value, None, None, None, f.model_dump_json()) for f in findings])

    def get_findings(self, job_id: str) -> list[Finding]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM findings WHERE job_id=?", (job_id,)).fetchall()
        out = []
        for r in rows:
            f = Finding.model_validate_json(r["json"])
            f.human_review_status = ReviewStatus(r["review_status"])
            out.append(f)
        return out

    def review_record(self, finding_id: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT id, reviewer, review_note, reviewed_at, review_status FROM findings WHERE id=?",
                          (finding_id,)).fetchone()
        return dict(r) if r else None

    def set_review(self, finding_id: str, status: ReviewStatus, reviewer: str, note: str = "",
                   override_classification: Optional[str] = None) -> None:
        with self.conn() as c:
            row = c.execute("SELECT json, job_id, classification FROM findings WHERE id=?", (finding_id,)).fetchone()
            if row is None:
                raise KeyError(finding_id)
            f = Finding.model_validate_json(row["json"])
            f.human_review_status = status
            if override_classification:
                f.machine_classification = f.machine_classification or f.classification
                f.reasoning += f" [Human override by {reviewer}: {row['classification']} → {override_classification}. {note}]"
                f.classification = Classification(override_classification)
            c.execute("UPDATE findings SET review_status=?, reviewer=?, review_note=?, reviewed_at=?, json=?, "
                      "classification=? WHERE id=?", (status.value, reviewer, note, utcnow(), f.model_dump_json(),
                                                      f.classification.value, finding_id))
        self.audit(row["job_id"], f"human:{reviewer}", "finding.reviewed",
                   {"finding_id": finding_id, "status": status.value, "note": note,
                    "override_classification": override_classification})

    def save_artifact(self, job_id: str, kind: str, data: Any) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO artifacts VALUES (?,?,?)", (job_id, kind, json.dumps(data, default=str)))

    def get_artifact(self, job_id: str, kind: str) -> Any:
        with self.conn() as c:
            r = c.execute("SELECT json FROM artifacts WHERE job_id=? AND kind=?", (job_id, kind)).fetchone()
        return json.loads(r["json"]) if r else None

    # ------------------------------------------------------------ audit (hash chain)
    def audit(self, job_id: Optional[str], actor: str, action: str, details: Optional[dict] = None) -> None:
        with self.conn() as c:
            # audit fix S-07: take the write lock BEFORE reading the chain head, so two concurrent
            # writers cannot both append to the same predecessor and fork the chain
            c.execute("BEGIN IMMEDIATE")
            prev = c.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            prev_hash = prev["hash"] if prev else "GENESIS"
            ts = utcnow()
            payload = json.dumps({"ts": ts, "job_id": job_id, "actor": actor, "action": action,
                                  "details": details or {}, "prev": prev_hash}, sort_keys=True, default=str)
            h = hashlib.sha256(payload.encode()).hexdigest()
            c.execute("INSERT INTO audit_log (ts, job_id, actor, action, details_json, prev_hash, hash) "
                      "VALUES (?,?,?,?,?,?,?)", (ts, job_id, actor, action, json.dumps(details or {}, default=str),
                                                 prev_hash, h))

    def audit_entries(self, job_id: Optional[str] = None, limit: int = 500) -> list[dict]:
        q, a = "SELECT * FROM audit_log", ()
        if job_id:
            q, a = q + " WHERE job_id=?", (job_id,)
        with self.conn() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY id DESC LIMIT ?", (*a, limit))]

    def verify_audit_chain(self) -> tuple[bool, Optional[int]]:
        """Recompute every hash; returns (intact, first_broken_id)."""
        with self.conn() as c:
            rows = c.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
        prev = "GENESIS"
        for r in rows:
            payload = json.dumps({"ts": r["ts"], "job_id": r["job_id"], "actor": r["actor"], "action": r["action"],
                                  "details": json.loads(r["details_json"] or "{}"), "prev": prev},
                                 sort_keys=True, default=str)
            if r["prev_hash"] != prev or hashlib.sha256(payload.encode()).hexdigest() != r["hash"]:
                return False, r["id"]
            prev = r["hash"]
        return True, None
