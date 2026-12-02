# OT-READY AI — Independent Engineering & Safety Audit

**Version audited:** v0.1.0 (git commit `47eade8`, "Baseline v0.1.0 (pre-audit)")
**Remediated version:** git commit following it ("Audit remediation …"). Every change is reviewable with `git diff HEAD~1`.
**Date:** 2 December 2026
**Scope:** deterministic rules, extraction, evidence verification, agents, orchestration, human review, API, MCP,
dashboard, persistence, security. **Not in scope:** the UI/UX redesign, deliberately deferred until this audit is accepted.

> **This audit does not show the system is safe or production-ready.** Passing tests only show that the scenarios
> we thought of behave as intended. The evaluation data is small and synthetic, and the same team wrote both the
> system and the data. The blind set **is no longer blind**: its failure was examined to diagnose this audit. A new
> held-out set written by someone other than the developer is required before any accuracy claim (plan item P1-1).

---

## 1. Executive summary

| | Before audit | After remediation |
|---|---|---|
| Automated tests | 64 passed, 1 xfail | **110 passed, 1 xfail** (46 new adversarial tests), in a clean virtualenv |
| False "Verified compliant" on blind set | **1** (PM-105, confidence 0.97, no human review) | **0** |
| Blind set accuracy (71 labelled items) | 69/71 (97.2%) | 68/71 (95.8%) — see §4 for why this is the honest outcome |
| "Verified compliant" precision, blind | 0.98 | **1.00** |
| False cross-package conflicts, blind | 1 | 0 |
| Dev set accuracy (used during development) | 141/141 | 141/141 |
| Duplicate-driven inflation (dev) | 146 findings shown as 146 items | 146 findings → **36 unique open issues** (provenance kept) |
| Audit chain under concurrent writers | **forked in 5/5 trials** | intact in 5/5 trials |

**Issues found: 44.** 25 were fixed and tested in this audit; 19 remain open with a proposed correction.

| Severity | Found | Fixed | Open |
|---|---|---|---|
| Critical | 3 | 2 | 1 |
| High | 15 | 11 | 4 |
| Medium | 19 | 11 | 8 |
| Low | 7 | 1 | 6 |

The open Critical issue is **S-01: no authentication**. It blocks any deployment beyond a single trusted laptop.

**Clinical decision still needed (open since the build).** Should an offer that covers only part of a requirement's
scope be *non-compliant* or *evidence insufficient*? Example: adult cuffs offered where adult and paediatric are
required. The engine now supports both through `partial_qualifier_policy` in the domain pack. The default is
`insufficient` until you decide.

---

## 2. Method

1. Froze the original results in `reports/baseline_v0.1.0/` (SHA-256 recorded below) and committed the baseline to git.
2. Traced the blind-set failure by running each pipeline stage in isolation: requirement → claims → rule.
3. Measured duplicates empirically on both datasets before designing deduplication.
4. Read every rule, conversion, parser branch, agent and endpoint. Wrote failing tests first where possible.
5. Wrote 46 adversarial tests modelled on real procurement traps.
6. Re-ran both evaluations into `reports/after_audit/`. The baseline was never overwritten.
7. Proved two defects against the *original* code, not just the fixed code: the audit-chain race (5/5 forks) and
   the contradictory-specification bug (§3, A-14).

Baseline artefact hashes:
`evaluation_report.md 271bfbc8…a074` · `evaluation_results.json 48b1a8a7…a6b9`

---

## 3. Findings

Severity: **Critical** = can directly produce an unsafe procurement decision or expose the system;
**High** = wrong or misleading output likely in realistic use; **Medium** = wrong output in narrower cases, or a
safe failure with a large manual burden; **Low** = hardening.

### 3.1 Compliance logic and extraction

#### A-01 · CRITICAL · False compliance on partial accessory scope (blind PM-105) — FIXED
- **Where:** three cooperating omissions:
  - `otready/ingestion/extract.py :: parse_requirement_text` (accessory branch) matched "NIBP cuff set" and
    discarded "(adult and paediatric)". `Requirement` had no field to hold it.
  - `otready/ingestion/extract.py :: extract_claims` (accessory-listing branch) turned any synonym hit into flag
    `yes` and discarded "adult".
  - `otready/validation/rules.py :: evaluate` (`present` operator) mapped `yes` to `VERIFIED_COMPLIANT` with base
    confidence 0.97. `agents/base.py :: escalate` then set review to `NOT_REQUIRED`.
- **Root cause:** the data model represented accessories and features as a single boolean, so scope words had
  nowhere to live. Confidence reflected parser certainty, not semantic completeness.
- **Correction:**
  - `Requirement.qualifiers` and `Claim.qualifiers` are populated from a qualifier vocabulary in the domain pack
    (populations; gases).
  - `rules._scope_check` requires **every** requirement qualifier to be evidenced.
  - Partial scope is classified by the configurable `partial_qualifier_policy`. Unstated scope is classified
    `EVIDENCE_INSUFFICIENT`.
- **Regression tests:** `test_agents.py::test_regression_pm105_partial_accessory_scope_not_compliant`,
  `test_adversarial.py::TestQualifiersAndQuantities` (7 cases).
- **Validation:** blind PM-105 is now `EVIDENCE_INSUFFICIENT`, PENDING review, with reasoning naming "paediatric".
  The blind set now has 0 false compliance. Side effect: see §4 (ECHO AW-107).

#### A-02 · HIGH · Affirmative first word hides later qualifiers — FIXED
- **Where:** `otready/validation/units.py :: parse_value`. Only the *leading* token was examined.
- **Effect:**
  - "Available on request" → compliant.
  - "Yes, at additional cost" → compliant.
  - "Available at extra cost" → compliant.
  - "Included, excluding ceiling pendant works" → compliant.
- **Correction:** the whole statement is scanned. *Pending* phrases anywhere → pending. *Optional/extra-cost*
  phrases → optional. Limiting phrases after an affirmative ("excluding", "except", "without", "limited to", …) →
  new flag `partial`, classified insufficient and escalated.
- **Tests:** `TestOptionalVersusIncluded` (6 cases).
- **Validation:** all pass. "Yes (no additional cost)" correctly stays compliant.
- **Residual:** "Yes (option to upgrade)" is now read as optional → non-compliant, a conservative false negative
  that goes to review.

#### A-03 · HIGH · Exclusions inside technical submissions were ignored — FIXED
- **Where:**
  - `otready/agents/spec.py :: SpecAgent._run` never read `ClaimSet.exclusions`.
  - `extract.py :: extract_claims` mapped exclusions only to accessory/scope items.
- **Effect:** a datasheet that lists hoses as standard but says "hoses are excluded" in its notes was classified compliant.
- **Correction:**
  - Shared helper `rules.apply_exclusions`, used by OT-SPEC and OT-BID.
  - Exclusions now also map to features and documents.
  - Unmapped technical exclusions become `EXCL-TECH-*` review findings.
  - A quotation exclusion that names a required *technical* item becomes a non-compliant OT-BID finding against
    that requirement, which then feeds cross-agent conflict detection.
- **Tests:** `TestMisleadingExclusions` (3).
- **Validation:** pass.

#### A-04 · HIGH · Accessory quantity ignored — FIXED
- **Where:** `extract.py :: parse_requirement_text`. "supplied with **two** SpO2 sensors" was reduced to "present".
- **Correction:**
  - `Requirement.quantity` is parsed from digits or number words.
  - `Claim.quantity` is parsed from "2 x", "(2 pcs)", "qty 2", "x2".
  - A shortfall → non-compliant. A missing quantity → insufficient.
- **Tests:** `test_minimum_accessory_quantity` (3).
- **Validation:** pass.

#### A-05 · MEDIUM · Plural forms not matched by the vocabulary — FIXED (found by the adversarial suite)
- **Where:** `otready/domain/lexicon.py :: DomainPack.match / find_all`. The word-boundary regex rejected
  "sensor**s**", so the requirement became "unparsed". This was a safe failure, but a common one.
- **Correction:** optional `s|es` suffix.
- **Test:** the quantity tests (they failed before this fix).
- **Validation:** pass. No change on dev or blind.

#### A-06 · HIGH · Supply tolerance silently dropped — FIXED
- **Where:** `units.py :: parse_value`. "230 V ± 10%" was read as exactly 230 V, so a 220–240 V device passed.
  The real band is 207–253 V.
- **Correction:** "±"/"+/-" tolerances (absolute or %) become explicit ranges.
- **Test:** `test_supply_tolerance_band_exceeds_equipment_range`.
- **Validation:** pass.

#### A-07 · MEDIUM · Gas-consuming device with no stated inlets produced no gas finding — FIXED
- **Where:** `otready/agents/interface.py :: _vendor_checks` (`if inl.missing: continue`).
- **Correction:** the domain pack declares which categories must state gas inlets (`interface_statement_required`:
  AW, VT). Silence now produces `IF-GAS-INLETS-<cat>` = insufficient.
- **Test:** `test_gas_consumer_without_stated_inlets_is_flagged`.
- **Validation:** pass.
- **Note:** listing AW/VT as gas consumers is an engineering default. Please confirm.

#### A-08 · MEDIUM · AGSS check duplicated per category and under-counted demand — FIXED
- **Where:** `interface.py :: _vendor_checks` (AGSS loop). One finding per requiring category, all with the same ID,
  each comparing only its own quantity.
- **Correction:** demand is aggregated, giving one finding.
- **Test:** `test_agss_demand_aggregated_into_one_finding` (1 terminal for 2 devices → non-compliant).
- **Validation:** pass.

#### A-09 · MEDIUM · Duplicate findings inflated counts and readiness — FIXED (non-destructive)
Measured before the fix (dev):
- 13 accessory items were assessed by both OT-SPEC and OT-BID.
- 2 cross-agent conflicts repeated those same items.
- 2 infrastructure defects were repeated once per vendor (6 findings).

All of them were counted separately in vendor totals and the readiness %.

- **Where:** `agents/orchestrator.py :: summarise`; `interface.py :: _add`.
- **Correction:** nothing is deleted.
  - `consolidate()` merges exact duplicates (same agent, vendor, requirement and class). It unions the evidence and
    records the dropped IDs in `merged_from`.
  - Every finding gets an `issue_key`. Infrastructure-rooted findings share `INFRA|…` across vendors and carry
    `root_cause_party`.
  - Vendor counts and readiness now use one item per (vendor, subject), taking the worst outcome across agents.
  - `unique_open_issues` is added to the summary.
- **Tests:** `test_infrastructure_issue_grouped_across_vendors`, `test_same_item_assessed_by_two_agents_counts_once`,
  `test_exact_duplicates_merged_with_provenance`.
- **Validation:** dev 146 findings → 36 unique open issues. Blind 76 → 25.
- **Visible change:** vendor readiness percentages change and are now lower. Item-level outcomes do not change.

#### A-10 · HIGH · Cross-package conflict (blind DELTA NIBP) was a false positive with misleading wording — FIXED at root cause
- **Investigation:**
  - The technical datasheet lists "NIBP cuff set, adult".
  - The quotation lists "NIBP cuff set (adult and paediatric)", then notes "Paediatric NIBP cuffs are not included".
  - Net, **both documents offer adult cuffs only. They agree.**
  - `orchestrator.py :: detect_conflicts` fired because OT-SPEC wrongly said *compliant* (A-01) and OT-BID said
    *conflicting*. The latter is an internal contradiction within the quotation.
  - The finding's text claimed "technical submission and commercial quotation disagree", which was untrue.
- **Correction:**
  - The A-01 fix removes the false positive.
  - The wording now says "different documents … lead to incompatible outcomes" and lists each agent's outcome.
- **Open (A-10b, Medium):** exclusions are not qualifier-aware. The quotation is labelled "conflicting" rather than
  resolved to "adult only". This is conservative and goes to review; proposed in P2-3.
- **Validation:** blind cross-package false positives 1 → 0. Dev true conflicts remain 2/2.

#### A-11 · HIGH · Revised quotations were summed — FIXED
- **Where:** `otready/agents/bid.py :: BidAgent._run`. With an original and a revised quotation, the totals were
  added together (10,000 + 9,000 shown as 19,000).
- **Correction:** distinct totals produce `total_price = None`, "not like-for-like", and a `PRICE-TOTAL` conflicting
  finding. Prices are never added together.
- **Test:** `test_revised_quotation_totals_are_not_summed`.
- **Validation:** pass.
- **Open:** which quotation supersedes which is not determined (needs document dates and versions; P2-4).

#### A-12 · MEDIUM · European thousands separator — OPEN
- **Where:** `units.py :: parse_number`. "1.500 mL" is read as 1.5 mL.
- **Proposed correction:** a per-document number-locale setting, and flagging ambiguous `\d\.\d{3}` patterns for
  review.
- **Test:** `test_european_thousands_separator` (strict xfail; it will alert when fixed).

#### A-13 · MEDIUM · No specification → job reported "completed" — FIXED
- **Where:** `orchestrator.py :: Orchestrator.run`.
- **Correction:** status `partial` plus a validation issue stating that no assessment was possible.
- **Tests:** `test_missing_specification_is_not_reported_as_completed`, `test_silent_vendor_gets_no_compliance`.
- **Validation:** pass.

#### A-14 · HIGH · Contradictory specification versions produced contradictory findings — FIXED
- **Proven on original code:** a specification and an addendum stating AW-001 as ≥ 15 and ≥ 18 L/min. Against a
  16 L/min offer, the same vendor received **both** `VERIFIED_COMPLIANT` and `VERIFIED_NON_COMPLIANT` for AW-001,
  with no conflict flag. (Duplicate IDs inside one document were also silently renamed `#dup` and evaluated
  independently.)
- **Where:** `extract.py :: extract_requirements` (per-document de-duplication only); `spec.py`, `bid.py`
  (requirements evaluated independently).
- **Correction:** `rules.group_requirement_versions` and `combine_versions`. The system **does not choose a version.**
  - A vendor is classified one way only if it gets the same outcome under every version. Otherwise the finding is
    `CONFLICTING_EVIDENCE`, listing the outcome under each version.
  - A vendor-independent "contradictory specification versions" finding is raised for procurement.
- **Tests:** `test_contradictory_specification_versions_are_flagged`, `test_outcome_independent_of_version_is_kept`.
- **Validation:** pass.
- **Open:** addendum precedence rules (a procurement decision; P2-4).

#### R-series · Rule and unit review — no defect, or open with a proposal
| ID | Sev | Observation | Status |
|---|---|---|---|
| R-01 | Low | "approx. 18 L/min" is treated as exact 18 | Open — flag approximations for review |
| R-02 | Low | Vendor "≥ 18 L/min" becomes text, so insufficient | Safe; open (parse comparators in vendor values) |
| R-03 | Medium | One pipeline pressure is assumed for all gases; per-gas pressures are not modelled | Open |
| R-04 | Medium | Supply frequency (50/60 Hz), inrush and diversity are not checked | Open — engineering review flags this |
| R-05 | Medium | A heading naming two devices assigns all following lines to the first device mentioned. This could misattribute values | Open — require unambiguous category, else unmatched |
| R-06 | — | Unit conversions checked: cmH2O, hPa, mbar, kPa, bar, psi; min/h; months/years; V; VA/kVA; W/kW (never converted to VA); inch/cm/mm; kg/g/lb. Boundary behaviour tested (38 cm = 14.96 in < 15 in → non-compliant; 20 mbar ≥ 20 cmH2O → compliant) | Verified correct |
| R-07 | Medium | Requirement phrasings "shall not be less than" / "not be more than" were not recognised (safe: unparsed) | FIXED (`_MIN`/`_MAX`) |
| R-08 | — | Missing evidence is never compliant; incomparable units are never converted; ranges supplied for single-value limits are escalated | Verified by tests |

### 3.2 Evidence verification

#### E-01 · HIGH · Evidence was self-certified as "verified" — FIXED
- **Where:** `extract.py :: evidence_from` set `verified=True` at creation. Standalone agent calls (REST/MCP)
  therefore returned evidence marked verified that nothing had checked. Only the orchestrator re-checked.
- **Correction:**
  - Extraction now sets `verified=False`.
  - `agents/base.py :: BaseAgent.run` verifies every excerpt independently after the agent runs.
  - The orchestrator re-verifies, and downgrades any "verified" classification with unverifiable evidence.
- **Test:** `test_standalone_agent_evidence_is_independently_verified`.
- **Validation:** pass.

#### E-02 · MEDIUM · What "verified" proves is narrow — OPEN (documented)
- Verification proves the excerpt exists verbatim at the cited location. It does **not** prove the excerpt supports
  the conclusion: the A-01 excerpt was verified and still misread.
- It also checks against the same parser output the agents used, so a parser defect would be mirrored rather than
  caught.
- **Proposal:** independently re-extract cited pages from the raw file (a second extractor), and add a semantic
  check for qualifiers and negation (P2-2).

#### E-03 · LOW · Time-of-check/time-of-use — OPEN
Each agent re-reads files from their path, and the SHA-256 is recorded only at ingestion.

**Proposal:** parse once, pass immutable parsed documents to all agents, and re-hash at report time.

### 3.3 Human review workflow

| ID | Sev | Issue | Where | Status |
|---|---|---|---|---|
| H-01 | High | No visible difference between machine output, evidence-checked output and human-approved output | `models.py` | **FIXED** — `Finding.assurance_level`: MACHINE_ASSESSED / EVIDENCE_VERIFIED / HUMAN_APPROVED / HUMAN_OVERRIDDEN / HUMAN_REJECTED; shown in the dashboard evidence panel, tables, API and report data |
| H-02 | High | Re-running an analysis **silently discarded every human decision** (the new job had all findings PENDING) | `services.latest_state`, `orchestrator` | **FIXED** — `Orchestrator._carry_forward_reviews` carries a decision forward **only** if agent, vendor, requirement, machine classification and the exact cited evidence are unchanged; otherwise it returns to the queue. Recorded in `review_carried_from` and the audit log. Test: `test_review_states_are_distinguished_and_carried_forward_only_if_evidence_unchanged` |
| H-03 | Medium | Dashboard and report counts were a snapshot taken before review; overrides did not change them | `services.latest_state` | **FIXED** — recomputed on read; the original is kept as `summary_at_run` |
| H-04 | Medium | An override overwrote the machine classification, keeping it only in free text | `db.py :: set_review` | **FIXED** — `machine_classification` is preserved |
| H-05 | High | Reviewer identity is a free-text name; anyone can approve anything; no four-eyes rule; a reviewer can approve findings on superseded jobs | `api/main.py :: review`, dashboard | **OPEN** — needs authentication (S-01) and roles (S-02) |
| H-06 | High | Confident "compliant" findings are never seen by a human (`NOT_REQUIRED`). The only false compliance had confidence 0.97, so **the confidence threshold is not a safety control** | `agents/base.py :: escalate` | **OPEN** — proposal: random sampling review of compliant findings, plus mandatory sign-off for award-critical items (P1-3) |
| H-07 | Low | No "request clarification" or "escalate" states (also requested in the UI brief) | `models.ReviewStatus` | OPEN — deferred with the UI work, as instructed |

### 3.4 Security

| ID | Sev | Issue | Where | Status |
|---|---|---|---|---|
| S-01 | **Critical** | **No authentication** on the API or dashboard. The Dockerfile binds 0.0.0.0, so anyone who can reach it can upload documents, override findings, and read prices and reports | `api/main.py`, `app/`, `Dockerfile` | **OPEN** — P0-1 |
| S-02 | High | No role-based access control or separation of duties (uploader / assessor / approver) | — | OPEN — P0-2 |
| S-03 | **Critical** | **Arbitrary server file read:** `path` in any agent request (REST or MCP) parsed any readable .pdf/.docx/.txt/.md on the server and echoed its text back as evidence | `api/main.py :: run_agent`, `mcp_server.py`, `ingestion/parsers.py :: load_bytes` | **FIXED** — `services.enforce_path_policy`: allow-listed roots only (`data/`, the upload directory, `OTREADY_ALLOWED_DOC_ROOTS`); traversal is resolved. Tests: `test_api_blocks_reading_arbitrary_server_files`, `test_orchestrator_endpoint` (expects 403) |
| S-04 | Medium | Upload validation was by extension only; the API had no size limit | `services.save_upload`, API | **FIXED** — 50 MB limit (API reads at most limit+1 bytes), magic-byte check, UTF-8 check, inline base64 size cap. Test: `test_upload_validation`. **Open:** PDF/DOCX parsing of hostile files is not sandboxed (zip bombs, parser CVEs) |
| S-05 | Medium | Re-uploading a file with the same name overwrote the bytes that earlier findings cite, breaking provenance | `services.save_upload` | **FIXED** — content-addressed storage. Test: `test_reupload_does_not_overwrite_cited_bytes` |
| S-06 | High | **Stored XSS:** document excerpts, vendor IDs and project names were interpolated into `unsafe_allow_html` | `app/streamlit_app.py` (evidence panel, KPIs, exclusions) | **FIXED** — `esc()` everywhere user or document text meets HTML; reasoning rendered as plain text. Test: `test_dashboard_escapes_document_text` (static); dashboard render test passes |
| S-07 | Medium | Audit hash chain **forks under concurrent writers** (read head, then insert, with no lock) — **5/5 trials broken on original code** | `db.py :: audit` | **FIXED** — `BEGIN IMMEDIATE`. 0/5 broken. Test: `test_concurrent_audit_writers_keep_chain_intact` |
| S-08 | Low | CSV formula injection in the risk-register export | `app/streamlit_app.py` | **FIXED** — `csv_safe()` |
| S-09 | High | The audit chain is self-contained: anyone with write access to the database can rewrite the whole chain undetectably. Findings and reviews themselves are not chained, and tail truncation is not detectable | `db.py` | OPEN — P1-4 |
| S-10 | Medium | No data protection: SQLite and uploads are unencrypted at rest; `delete_project` leaves files, jobs and artefacts behind; no retention policy. Vendor prices are commercially confidential | `db.py`, `services.py` | OPEN — P1-5 |
| S-11 | Low | Dependencies are unpinned (`>=`); no vulnerability scan | `requirements.txt` | OPEN — P1-6 |
| S-12 | Medium | Prompt injection via document text into Gemini. The guard limits impact (verbatim excerpts, known keys, confidence ≤ 0.70, so always reviewed). **Gemini has never been tested live** (no key was available) | `llm/gemini.py` | OPEN — test with a real key before enabling (P1-7). Deterministic path tested: `test_prompt_injection_text_has_no_effect` |
| S-13 | Low | Health endpoint reveals LLM configuration | `api/main.py` | Accepted |

---

## 4. Re-run of the evaluation (original results preserved)

- Original: `reports/baseline_v0.1.0/` (unchanged).
- New: `reports/after_audit/`.

| Measure | Blind: before | Blind: after | Dev: before | Dev: after |
|---|---|---|---|---|
| Classification accuracy | 69/71 | 68/71 | 141/141 | 141/141 |
| OT-SPEC / OT-BID / OT-INTERFACE | 32/34 · 14/14 · 23/23 | 32/34 · 13/14 · 23/23 | all correct | all correct |
| "Verified compliant" precision | 0.98 | **1.00** | 1.00 | 1.00 |
| Missing evidence classified compliant | 1 | **0** | 0 | 0 |
| Cross-package conflicts (tp/fp/fn) | 0/1/0 | **0/0/0** | 2/0/0 | 2/0/0 |
| Requirement extraction exact match | 22/22 | 22/22 | 30/30 | 30/30 |
| Evidence excerpts verified verbatim | 163/163 | 159/159 | 311/311 | 311/311 |
| Calibration ECE / Brier | 0.054 / 0.027 | 0.042 / 0.036 | 0.048 / 0.003 | 0.048 / 0.003 |

**Remaining blind-set disagreements:**
1. **ECHO AW-101:** "Fresh gas flow, max" is not in the vocabulary, so the result is *insufficient* (truth:
   compliant). This is a safe failure and is escalated. Unchanged since baseline.
2. **ECHO AW-107, in both OT-SPEC and OT-BID (new):** the requirement is "hose set for O2, AIR and N2O"; the vendor
   wrote only "Medical gas hoses". The new rule requires the gases to be evidenced, so the result is *insufficient*.
   My original annotation said *compliant*.
   - **I have not changed the annotation**, because relabelling my own ground truth to raise the score would be
     self-serving.
   - Which is right is a domain judgement. Please adjudicate; it is the same policy question as in §1.

**The trade-off is deliberate.** One unsafe error (false compliance, unreviewed) was replaced by two conservative
errors (insufficient, sent to review).

**Caveats:**
- The single confidence bin below 0.9 contains one item, so ECE is not meaningful at this sample size.
- The blind set is no longer blind.

---

## 5. Test-suite run (requirement 8)

- **Environment:** clean virtualenv, `pip install -r requirements.txt` (Python 3.13, FastAPI 0.165, Streamlit 1.68,
  PyMuPDF 2.2, python-docx 1.2, MCP 2.3, Pydantic 2.13).
- **Result:** **110 passed, 1 xfailed, 0 failed**. The xfail is the documented open limitation A-12.

**Failures encountered during the audit, and their root causes:**

| When | Failure | Root cause | Resolution |
|---|---|---|---|
| After the A-01 fix | `test_known_failure_partial_accessory_qualifier` XPASS (strict) | The known failure was fixed | Converted into regression test A-01 |
| After hardening | `test_orchestrator_validates_every_citation` | New `deduplicate` pipeline step (intended) | Test updated |
| After hardening | `test_orchestrator_endpoint`, `test_mcp_server_stdio_roundtrip` | New path allow-list correctly blocked temp-folder documents | Tests now assert the 403, then allow-list the folder |
| New adversarial suite | 3 × `test_minimum_accessory_quantity` | **Real defect A-05** (plurals not matched) | Fixed in `lexicon.py` |
| New adversarial suite | `test_european_thousands_separator` | **Real defect A-12** | Left open as strict xfail |

New tests: `tests/test_adversarial.py` (46), covering contradictory quotations, missing specifications, misleading
exclusions, ambiguous units, incompatible gas/electrical interfaces, qualifiers and quantities, contradictory
specification versions, deduplication, review provenance and security.

---

## 6. Prioritised remediation plan (before the UI redesign)

**P0 — before anyone other than the developer uses it on a network**
1. **Authentication** (S-01): put the app behind an OIDC/SSO reverse proxy; API keys for REST/MCP; bind to
   localhost by default; remove the 0.0.0.0 default from the Dockerfile. *Architectural.*
2. **Roles and separation of duties** (S-02, H-05): Viewer, Assessor, Clinical/Engineering Reviewer, Approver.
   Reviewer identity comes from authentication, not a text box. Award-critical overrides need two people.
3. **Clinical sign-off** on `partial_qualifier_policy` and on the ECHO AW-107 adjudication.

**P1 — before any real tender data**
1. **A genuinely held-out evaluation set** written by someone other than the developer, ideally from redacted real
   tenders. Report results once and freeze them.
2. **Real documents:** OCR for scanned PDFs; PDF table reconstruction for price schedules; number locale (A-12).
3. **Compliant-finding sampling review** (H-06): for example, 10% random plus 100% of award-critical items,
   because confidence did not predict the one unsafe error.
4. **Audit integrity** (S-09): chain the finding and review records, anchor the chain head externally (WORM storage
   or a signed timestamp), and detect truncation.
5. **Data protection** (S-10): encryption at rest, retention and deletion that actually removes files, and a
   backup policy.
6. **Supply chain** (S-11): pinned lockfile, `pip-audit` in CI, sandboxed document parsing (S-04 residual).
7. **Live Gemini evaluation** (S-12) with a real key, including prompt-injection documents, before enabling it.

**P2 — accuracy and coverage**
1. Vocabulary growth from real documents, with each addition reviewed (A-05 and ECHO AW-101 show the cost of gaps).
2. Semantic evidence check (E-02): an independent second extractor for cited pages; negation and qualifier
   detection on the excerpt itself.
3. Qualifier-aware exclusions (A-10b), so "adult + paediatric listed, paediatric excluded" resolves to "adult only".
4. Document versioning: quotation and addendum dates and supersession rules (A-11, A-14). The policy is a
   procurement decision.
5. Compound-requirement decomposition, which today is safely flagged as unparsed.
6. Interface engineering depth: per-gas pressures, frequency, inrush/diversity (R-03, R-04); unambiguous device
   attribution (R-05).

**P3 — then the UI/UX redesign** (brief received and deferred as instructed). It should present `assurance_level`,
issue groups and review states as first-class design elements rather than adding them afterwards.

---

## 7. Files changed

See `git diff HEAD~1 --stat`.

- **Core logic:** `ingestion/extract.py`, `validation/units.py`, `validation/rules.py`, `domain/lexicon.py`,
  `domain/packs/ot_healthcare.json`, `agents/{base,spec,bid,interface,orchestrator}.py`, `models.py`, `db.py`,
  `services.py`.
- **Boundaries:** `api/main.py`, `mcp_server.py`, `app/streamlit_app.py` (escaping only, no redesign).
- **Tests:** `tests/test_adversarial.py` (new), `tests/test_agents.py`, `tests/test_api_db_mcp.py`.
- **Evaluation:** `scripts/run_evaluation.py` (`--out`); `reports/after_audit/` (new); `reports/baseline_v0.1.0/`
  (frozen copy of the original results).
