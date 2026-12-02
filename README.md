# OT-READY AI

**Operating Theatre Intelligence & Procurement Assurance Platform**
*From procurement specifications to evidence-backed operating theatre readiness.*

OT-READY AI reads tender specifications, vendor technical submissions, quotations and infrastructure packages
(medical gas, electrical/UPS). It finds technical deviations, missing documents, hidden bid exclusions and
equipment–infrastructure interface risks **before** operating theatre equipment is bought or installed.

> **Scope.** This is a procurement and engineering decision-support tool. It does not make clinical decisions and does
> not certify equipment safety. "Verified" means *verified against the documents submitted*. Every finding needs
> confirmation by qualified procurement, biomedical and engineering staff.

> **Not deployment-ready.** Authentication, role-based access, independent validation on real tenders and the other
> open items in `docs/AUDIT_REPORT.md` must be resolved before institutional use.

> **Illustrative data.** PROJECT ORION and every vendor, model, price and requirement value in it are **synthetic**. No real
> regulatory requirements, clinical standards or equipment specifications are encoded anywhere in this code.

---

## 1. Quick start (about 5 minutes)

You need **Python 3.10 or newer**. Open a terminal in this folder and run:

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
streamlit run app/streamlit_app.py
```

Your browser opens the dashboard. Then:

1. Click **Open PROJECT ORION evaluation workspace** in the left sidebar.
2. Click **Run assessment**.
3. Explore the 13 modules in the sidebar (see "The interface" below).

Gemini is **optional**. Without a key the platform runs fully in deterministic mode, which is how every number in
`reports/` was produced. To enable it, put `GEMINI_API_KEY=...` and `OTREADY_USE_LLM=1` in `.env`.

## 2. Other ways to run it

| What | Command |
|---|---|
| REST API (interactive docs at http://127.0.0.1:8000/docs) | `uvicorn otready.api.main:app --reload` |
| MCP server (stdio) for Claude Desktop or any MCP client | `python -m otready.mcp_server` |
| All automated tests | `pytest` |
| Measured evaluation (dev + blind sets) | `python scripts/run_evaluation.py` |
| Regenerate API contract files | `python scripts/export_contracts.py` |
| Docker (dashboard on port 8501) | `docker build -t ot-ready-ai . && docker run -p 8501:8501 ot-ready-ai` |

**MCP client configuration** (e.g. Claude Desktop `claude_desktop_config.json`):

```json
{ "mcpServers": { "ot-ready-ai": {
    "command": "/full/path/to/ot-ready-ai/.venv/bin/python",
    "args": ["-m", "otready.mcp_server"],
    "cwd": "/full/path/to/ot-ready-ai" } } }
```

## 3. The interface (2.0)

| Group | Modules |
|---|---|
| Overview | Executive Intelligence · Project Workspace (workspaces, theatre configuration, search) |
| Document Intelligence | Document Repository (drag-and-drop, page previews) · Requirement Extraction · Vendor Comparison |
| Technical Assurance | Technical Compliance (clickable heatmap) · Medical Gas Interface · Electrical & UPS Interface |
| Risk & Governance | Risk Register · Agent Activity & Audit Trail · Human Review Centre · Validation & Limitations |
| Reporting | Procurement Intelligence Report (DOCX, print-ready HTML, Markdown, JSON) |

**Evidence trail.** Clicking any finding opens its full trail: requirement, vendor response, expected and observed
values, classification, assurance level, source document, page and section, the exact excerpt, confidence and
review status.

**Assurance levels.** Every finding is visibly one of: Machine-assessed · Evidence-verified · Human-approved ·
Human-overridden · Human-rejected.

**Labelling.** The PROJECT ORION data is labelled **Illustrative Dataset** in an **Evaluation Workspace**. The
documents themselves keep their in-text notice that they are constructed for evaluation.

The interface is presentation only. Every rule, classification and audit record comes from the audited `otready`
package. Interface code lives in `app/ui/` (design system, components, read-side helpers) and `app/views/` (pages).

## 4. The four agents

| Agent | Does | Reads |
|---|---|---|
| **OT-SPEC** | Extracts requirements (ID, parameter, rule, value, unit, page) and checks vendor technical submissions | specification, vendor_technical |
| **OT-BID** | Normalises commercial scope, finds hidden exclusions and missing accessories, and shows quoted totals. It never estimates a cost | specification, vendor_quotation |
| **OT-INTERFACE** | Checks equipment gas inlets, inlet pressure, voltage, power/UPS load, UPS outlets, scavenging and network needs against infrastructure submissions | vendor_technical, infra_gas, infra_electrical |
| **OT-ORCHESTRATOR** | Runs the three, re-verifies every citation, detects cross-agent conflicts, keeps job state and a hash-chained audit log, and builds the report | all |

Every agent works on its own, accepts the same structured `AgentRequest` and returns JSON validated by Pydantic. It
can be called directly from Python, over REST (`POST /agents/{id}/run`) or as an MCP tool. Contracts are in
`docs/contracts/`.

## 5. How a decision is made (and why you can trust it)

1. **Extraction is deterministic.** Requirements and vendor statements are read with explicit patterns and a
   domain vocabulary (`otready/domain/packs/ot_healthcare.json`). Anything that cannot be read becomes an
   *"unparsed requirement"* finding for a human. Nothing is silently dropped.
2. **Gemini only reads; it never decides.** When enabled, Gemini helps with text the parser cannot read. Its output
   is accepted only if the quoted excerpt exists **verbatim** at the cited page and the value appears in that
   excerpt. Confidence for anything Gemini touched is capped at 0.70, which sends it to human review.
3. **Compliance is computed by rules.** Numeric limits, ranges and unit conversions are done in Python
   (`otready/validation/rules.py`).
4. **Four outcomes only:** Verified compliant · Verified non-compliant · Evidence insufficient · Conflicting evidence.
   A missing statement is always *Evidence insufficient*, never compliant.
5. **Every finding carries** requirement ID, vendor ID, classification, expected and observed value, source document,
   page/section, verbatim excerpt, reasoning, confidence and human review status.
6. **Escalation.** Anything that is not a confident, evidenced "compliant" goes to the Human review queue. Reviewer
   decisions (approve / reject / override with rationale) are written to the tamper-evident audit log.

## 6. Measured results

See `reports/evaluation_report.md`. Every figure there was produced by an actual run. The datasets are small and
synthetic, and the same team wrote the system and the data. Treat the results as evidence that the pipeline works
as designed, **not** as accuracy on real tenders. Known failures are listed there and in `tests/` (xfail).

## 7. Adapting beyond healthcare

All domain knowledge lives in one JSON vocabulary file. `general_construction.json` (chillers, generators) shows the
same engine working on general construction procurement, in case Kaya eligibility requires a broader framing.
Select the pack per project in **Project management**.

## 8. Project layout

```
otready/                core package
  models.py             data contracts (Finding, Evidence, AgentRequest/Response …)
  ingestion/            PDF (PyMuPDF), DOCX (python-docx), TXT parsing; requirement & claim extraction
  validation/           units, deterministic rules, citation/hallucination guard
  llm/gemini.py         optional Gemini adapter (extraction only, verified)
  agents/               OT-SPEC, OT-BID, OT-INTERFACE, OT-ORCHESTRATOR
  domain/packs/         domain vocabularies (swap to change industry)
  synthetic/            PROJECT ORION generator + hand-annotated ground truth (dev & blind)
  api/main.py           FastAPI
  mcp_server.py         MCP server
  db.py                 SQLite: projects, documents, jobs, findings, reviews, audit chain
  reporting/            Markdown / DOCX / JSON report
  evaluation.py         metrics harness
app/streamlit_app.py    interface entry point (navigation, workspace, environment)
app/ui/, app/views/     design system, components and the 13 modules
tests/                  pytest suite
scripts/                evaluation and contract export
reports/                measured evaluation output
```
