# OT-READY AI — Architecture and engineering decisions

## Data flow

```
 PDF/DOCX/TXT ──► ingestion.parsers ──► Segments (page, section, text)
                                          │
              specification ──► extract_requirements ──► Requirement[] ──(unparsed)──► [Gemini, guarded] ─┐
              submissions   ──► extract_claims ─────────► Claim[] / Exclusion[] / Unmatched[] ─[Gemini]──┤
                                                                                                         ▼
          OT-SPEC (rules.evaluate) · OT-BID (scope, exclusions, accessories) · OT-INTERFACE (gas/electrical)
                                          │  Finding[] with Evidence[]
                                          ▼
          OT-ORCHESTRATOR: schema validation → verbatim citation check → downgrade unverifiable →
          cross-agent conflict detection → escalation → summary → SQLite (job state, findings, audit chain)
                                          ▼
                 Streamlit dashboard · FastAPI · MCP tools · Markdown/DOCX/JSON report
```

## Decisions (purely technical, made by engineering)

| Decision | Why |
|---|---|
| Deterministic extraction first, LLM as fallback | Reproducible, testable and auditable. The LLM cannot silently change a compliance outcome. |
| Hallucination guard on all LLM output | An excerpt must exist verbatim at the cited page, values must appear in the excerpt, and keys must exist in the vocabulary. |
| Orchestrator re-verifies *all* evidence | Defence in depth: even deterministic code is checked. Unverifiable "verified" findings are downgraded. |
| Rule-based confidence, measured calibration | Transparent priors; the eval reports ECE and Brier rather than claiming calibration. |
| W ≠ VA, no diversity factor | Converting needs a power factor or diversity assumption, which is an engineering judgement, so it is escalated instead. |
| Single SQLite file, hash-chained audit log | Zero-ops for the competition; tamper evidence without extra infrastructure. |
| Streamlit calls the service layer in-process | One deployable unit; the FastAPI app exposes the same services for integrations. |
| Domain vocabulary in JSON | The healthcare use case is not yet approved by Kaya, and the engine is industry-neutral. |
| PDF tables written as plain text in synthetic data | Mirrors many real PDFs. It exposes the limitation that PDF price tables are not parsed (reported, not hidden). |

## Known limitations (honest list)

- **Qualifiers inside requirements are not checked.** "NIBP cuff set (adult and paediatric)" is satisfied by an
  "adult" cuff set. This was found on the blind set and is tracked by an xfail test.
- **Vocabulary coverage.** Unseen labels ("Fresh gas flow, max") become *Evidence insufficient*. This is safe but
  creates manual work. Gemini label-mapping is designed for this, but it has **not** been tested against the live
  Gemini API in this build (no key was available). Only its guard has been tested, with a fake client.
- **PDF price tables** are not reconstructed, so totals in PDF quotations show as "not stated".
- **Scanned PDFs** need OCR, which is not implemented.
- **One requirement = one parameter.** Compound requirements are flagged for a human, not split.
- **Interface checks assume** a fixed room configuration per theatre and nameplate power without diversity.
