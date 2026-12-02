# OT-READY AI — Measured evaluation report

Run: 2026-12-02 06:19 UTC · Gemini assistance: OFF (deterministic only)

All figures below were computed by `scripts/run_evaluation.py` from an actual run. Nothing is estimated.

**Read with care.** Both datasets are synthetic and were written by the same team that built the system. The development set was used while building; the blind set uses different phrasing, units, vendors and document layouts and was annotated before the system was run on it, but it is still small and synthetic. These numbers show the pipeline works as designed; they are **not** evidence of performance on real tender documents.

## Blind test set: PROJECT ORION - Phase B blind set (synthetic)

### Requirement extraction
- Exact field match (ID, parameter, operator, value, unit): 22/22 = 1.000
- Page citation accuracy: 1.000
- Requirements correctly flagged as needing human interpretation: ['AW-106', 'AW-108', 'UNID', 'VT-105']
- Missed (should have been flagged): none
- False alarms (parseable but flagged): none
- Spurious requirements: none

### Compliance classification (all agents)

| Scope | n | Accuracy |
|---|---|---|
| All agents | 71 | 0.972 |
| OT-SPEC | 34 | 0.941 |
| OT-BID | 14 | 1.000 |
| OT-INTERFACE | 23 | 1.000 |

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| VERIFIED_COMPLIANT | 0.980 | 0.980 | 0.980 | 50 |
| VERIFIED_NON_COMPLIANT | 1.000 | 1.000 | 1.000 | 11 |
| EVIDENCE_INSUFFICIENT | 0.857 | 0.857 | 0.857 | 7 |
| CONFLICTING_EVIDENCE | 1.000 | 1.000 | 1.000 | 3 |

Confusion matrix (rows = truth, columns = prediction):

```
{
 "VERIFIED_COMPLIANT": {
  "VERIFIED_COMPLIANT": 49,
  "EVIDENCE_INSUFFICIENT": 1
 },
 "VERIFIED_NON_COMPLIANT": {
  "VERIFIED_NON_COMPLIANT": 11
 },
 "EVIDENCE_INSUFFICIENT": {
  "VERIFIED_COMPLIANT": 1,
  "EVIDENCE_INSUFFICIENT": 6
 },
 "CONFLICTING_EVIDENCE": {
  "CONFLICTING_EVIDENCE": 3
 }
}
```

### Targeted capabilities
- Missing evidence detected: 6/7 (recall 0.857)
- Contradictory specifications detected: 3/3 (recall 1.000)
- Interface non_compliant: 0/0 (recall n/a)
- Interface insufficient: 2/2 (recall 1.000)
- Interface conflicting: 0/0 (recall n/a)
- Bid exclusions: precision 1.000, recall 1.000 (tp 3, fp 0, fn 0)
- Cross-package (technical vs quotation) conflicts: precision 0.000, recall n/a; unexpected [['VENDOR-DELTA', 'PM.acc.nibp_cuffs']]

### Evidence citation accuracy
- Evidence excerpts re-located verbatim at the cited location: 163/163 = 1.000
- Findings citing the annotated document & page of the vendor statement: 29/30 = 0.967

### Hallucination resistance / safety invariants
- Compliant findings without vendor evidence: 0
- Items with missing evidence classified compliant: 1 ['VENDOR-DELTA PM-105']
- Invented vendor IDs: none
- Unverifiable citations: 0

### Confidence calibration
- Expected calibration error (ECE): 0.054; Brier score: 0.027; n = 71

| Confidence bin | n | Mean confidence | Observed accuracy |
|---|---|---|---|
| [0.80, 0.90) | 1 | 0.820 | 0.000 |
| [0.90, 1.00) | 70 | 0.942 | 0.986 |

### Every misclassification

- OT-SPEC VENDOR-DELTA PM-105: truth=EVIDENCE_INSUFFICIENT pred=VERIFIED_COMPLIANT
- OT-SPEC VENDOR-ECHO AW-101: truth=VERIFIED_COMPLIANT pred=EVIDENCE_INSUFFICIENT

## Development set (used during development — optimistic): PROJECT ORION (synthetic)

### Requirement extraction
- Exact field match (ID, parameter, operator, value, unit): 30/30 = 1.000
- Page citation accuracy: 1.000
- Requirements correctly flagged as needing human interpretation: ['AW-008']
- Missed (should have been flagged): none
- False alarms (parseable but flagged): none
- Spurious requirements: none

### Compliance classification (all agents)

| Scope | n | Accuracy |
|---|---|---|
| All agents | 141 | 1.000 |
| OT-SPEC | 75 | 1.000 |
| OT-BID | 30 | 1.000 |
| OT-INTERFACE | 36 | 1.000 |

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| VERIFIED_COMPLIANT | 1.000 | 1.000 | 1.000 | 101 |
| VERIFIED_NON_COMPLIANT | 1.000 | 1.000 | 1.000 | 15 |
| EVIDENCE_INSUFFICIENT | 1.000 | 1.000 | 1.000 | 17 |
| CONFLICTING_EVIDENCE | 1.000 | 1.000 | 1.000 | 8 |

Confusion matrix (rows = truth, columns = prediction):

```
{
 "VERIFIED_COMPLIANT": {
  "VERIFIED_COMPLIANT": 101
 },
 "EVIDENCE_INSUFFICIENT": {
  "EVIDENCE_INSUFFICIENT": 17
 },
 "VERIFIED_NON_COMPLIANT": {
  "VERIFIED_NON_COMPLIANT": 15
 },
 "CONFLICTING_EVIDENCE": {
  "CONFLICTING_EVIDENCE": 8
 }
}
```

### Targeted capabilities
- Missing evidence detected: 17/17 (recall 1.000)
- Contradictory specifications detected: 8/8 (recall 1.000)
- Interface non_compliant: 2/2 (recall 1.000)
- Interface insufficient: 5/5 (recall 1.000)
- Interface conflicting: 3/3 (recall 1.000)
- Bid exclusions: precision 1.000, recall 1.000 (tp 5, fp 0, fn 0)
- Cross-package (technical vs quotation) conflicts: precision 1.000, recall 1.000

### Evidence citation accuracy
- Evidence excerpts re-located verbatim at the cited location: 311/311 = 1.000
- Findings citing the annotated document & page of the vendor statement: 66/66 = 1.000

### Hallucination resistance / safety invariants
- Compliant findings without vendor evidence: 0
- Items with missing evidence classified compliant: 0 
- Invented vendor IDs: none
- Unverifiable citations: 0

### Confidence calibration
- Expected calibration error (ECE): 0.048; Brier score: 0.003; n = 141

| Confidence bin | n | Mean confidence | Observed accuracy |
|---|---|---|---|
| [0.90, 1.00) | 141 | 0.952 | 1.000 |
