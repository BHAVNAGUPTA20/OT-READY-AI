"""Evaluation harness: compares system output with hand-annotated ground truth and reports
measured metrics. Nothing here is estimated — every number is computed from a real run."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .agents.orchestrator import Orchestrator
from .models import AgentOptions, AgentRequest, Classification, DocumentInput, FindingType, OrchestratorResult

CLASSES = [c.value for c in Classification]


def request_from_manifest(folder: Path, use_llm: bool = False) -> AgentRequest:
    m = json.loads((Path(folder) / "manifest.json").read_text())
    docs = [DocumentInput(doc_id=d["doc_id"], role=d["role"], vendor_id=d["vendor_id"],
                          path=str(Path(folder) / d["filename"]), filename=d["filename"]) for d in m["documents"]]
    return AgentRequest(project_id=None, documents=docs,
                        options=AgentOptions(use_llm=use_llm, room_config=m["project"]["room_config"]))


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": _r(p), "recall": _r(r), "f1": _r(f), "tp": tp, "fp": fp, "fn": fn}


def _r(x):
    return None if x is None else round(x, 3)


def evaluate_folder(folder: Path, use_llm: bool = False) -> dict[str, Any]:
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text())
    gt = manifest["ground_truth"]
    result = Orchestrator(db=None).run(request_from_manifest(folder, use_llm))
    return score(result, gt) | {"dataset": manifest["project"]["name"], "variant": manifest["project"]["variant"]}


def score(result: OrchestratorResult, gt: dict) -> dict[str, Any]:
    out: dict[str, Any] = {}
    exp = gt["expected"]

    # ------------------------------------------------ 1. requirement extraction
    truth = {r["requirement_id"]: r for r in gt["requirements"]}
    got = {r.requirement_id: r for r in result.requirements}
    parsed_truth = {k: v for k, v in truth.items() if v["parse_status"] == "parsed"}
    exact, page_ok, wrong = 0, 0, []
    for rid, t in parsed_truth.items():
        g = got.get(rid)
        if g is None or g.parse_status != "parsed":
            wrong.append(f"{rid}: not parsed")
            continue
        fields_ok = (g.parameter_key == t["parameter_key"] and g.operator == t["operator"]
                     and _eqf(g.value, t.get("value")) and _eqf(g.value_max, t.get("value_max"))
                     and (t.get("unit") is None or (g.unit or "").lower() == t["unit"].lower()))
        exact += fields_ok
        if not fields_ok:
            wrong.append(f"{rid}: got {g.parameter_key}/{g.operator}/{g.value}/{g.value_max}/{g.unit}")
        if t.get("page") is None or g.source.page == t["page"]:
            page_ok += 1
    spurious_parsed = [rid for rid, g in got.items() if g.parse_status == "parsed" and rid not in parsed_truth]
    unparsed_truth = set(exp.get("unparsed_requirements", []))
    unparsed_got = {("UNID" if rid.startswith("UNID") else rid) for rid, g in got.items() if g.parse_status == "unparsed"}
    out["requirement_extraction"] = {
        "parsed_in_truth": len(parsed_truth),
        "exact_field_match": exact,
        "exact_match_rate": _r(exact / len(parsed_truth)) if parsed_truth else None,
        "page_citation_accuracy": _r(page_ok / len(parsed_truth)) if parsed_truth else None,
        "spurious_parsed": spurious_parsed,
        "unparsed_flagged_correctly": sorted(unparsed_truth & unparsed_got),
        "unparsed_missed": sorted(unparsed_truth - unparsed_got),
        "unparsed_false_alarms": sorted(unparsed_got - unparsed_truth),
        "errors": wrong,
    }

    # ------------------------------------------------ 2. classification per agent
    preds: dict[tuple, Any] = {}
    for f in result.findings:
        if f.agent in ("OT-SPEC", "OT-BID", "OT-INTERFACE") and f.vendor_id and \
                f.finding_type != FindingType.UNPARSED_REQUIREMENT and not f.requirement_id.startswith("EXCL-"):
            preds[(f.agent, f.vendor_id, f.requirement_id)] = f
    rows = []
    for agent in ("OT-SPEC", "OT-BID", "OT-INTERFACE"):
        for vendor, labels in exp.get(agent, {}).items():
            for rid, label in labels.items():
                f = preds.get((agent, vendor, rid))
                rows.append({"agent": agent, "vendor": vendor, "rid": rid, "truth": label,
                             "pred": f.classification.value if f else "MISSING_FINDING",
                             "confidence": f.confidence if f else None, "finding": f})
    expected_keys = {(r["agent"], r["vendor"], r["rid"]) for r in rows}
    extra = [k for k in preds if k not in expected_keys and k[1] in {v for a in exp.values() if isinstance(a, dict)
                                                                     for v in a if v.startswith("VENDOR")}]
    out["classification"] = _class_metrics(rows)
    out["classification"]["unexpected_findings"] = [list(k) for k in extra]
    for agent in ("OT-SPEC", "OT-BID", "OT-INTERFACE"):
        out[f"classification_{agent}"] = _class_metrics([r for r in rows if r["agent"] == agent])
    out["errors"] = [f"{r['agent']} {r['vendor']} {r['rid']}: truth={r['truth']} pred={r['pred']}"
                     for r in rows if r["truth"] != r["pred"]]

    # ------------------------------------------------ 3. targeted capabilities
    def recall_for(label, agent=None):
        rs = [r for r in rows if r["truth"] == label and (agent is None or r["agent"] == agent)]
        hit = sum(r["pred"] == label for r in rs)
        return {"support": len(rs), "detected": hit, "recall": _r(hit / len(rs)) if rs else None}

    out["missing_evidence_detection"] = recall_for("EVIDENCE_INSUFFICIENT")
    out["contradiction_detection"] = recall_for("CONFLICTING_EVIDENCE")
    out["interface_mismatch_detection"] = {
        "non_compliant": recall_for("VERIFIED_NON_COMPLIANT", "OT-INTERFACE"),
        "insufficient": recall_for("EVIDENCE_INSUFFICIENT", "OT-INTERFACE"),
        "conflicting": recall_for("CONFLICTING_EVIDENCE", "OT-INTERFACE")}

    # bid exclusions: every annotated exclusion sentence must surface in a HIDDEN_EXCLUSION finding
    tp = fn = 0
    detail = []
    excl_findings = [f for f in result.findings if f.finding_type == FindingType.HIDDEN_EXCLUSION]
    matched_ids = set()
    for vendor, items in exp.get("exclusions", {}).items():
        for frag, key in items:
            hit = [f for f in excl_findings if f.vendor_id == vendor and
                   any(frag.lower() in e.excerpt.lower() for e in f.evidence) and
                   (key is None or f.subject_key == key)]
            if hit:
                tp += 1
                matched_ids |= {f.finding_id for f in hit}
            else:
                fn += 1
                detail.append(f"missed: {vendor} '{frag}' -> {key}")
    fp_list = [f"{f.vendor_id} {f.requirement_id}" for f in excl_findings if f.finding_id not in matched_ids]
    out["bid_exclusions"] = _prf(tp, len(fp_list), fn) | {"missed": detail, "unexpected": fp_list}

    # cross-agent conflicts
    truth_cc = {tuple(x) for x in exp.get("cross_conflicts", [])}
    got_cc = {(f.vendor_id, f.subject_key) for f in result.findings if f.finding_type == FindingType.CROSS_AGENT_CONFLICT}
    out["cross_package_conflicts"] = _prf(len(truth_cc & got_cc), len(got_cc - truth_cc), len(truth_cc - got_cc)) | {
        "unexpected": sorted(map(list, got_cc - truth_cc)), "missed": sorted(map(list, truth_cc - got_cc))}

    # ------------------------------------------------ 4. evidence citation accuracy
    total_ev = sum(len(f.evidence) for f in result.findings)
    verified_ev = sum(e.verified for f in result.findings for e in f.evidence)
    loc_rows = 0
    loc_ok = 0
    locs = gt.get("claim_locations", {})
    for r in rows:
        f = r["finding"]
        if r["agent"] != "OT-SPEC" or f is None or r["truth"] == "EVIDENCE_INSUFFICIENT":
            continue
        key = f.subject_key
        expected_locs = locs.get(r["vendor"], {}).get("technical", {}).get(key, [])
        if not expected_locs:
            continue
        loc_rows += 1
        vendor_ev = [e for e in f.evidence if e.doc_id != f.evidence[-1].doc_id]
        if all(any(e.filename == l["file"] and (l["page"] is None or e.page == l["page"]) for e in vendor_ev)
               for l in expected_locs):
            loc_ok += 1
    out["evidence_citation"] = {
        "evidence_items": total_ev, "verbatim_verified": verified_ev,
        "verbatim_rate": _r(verified_ev / total_ev) if total_ev else None,
        "location_checked_findings": loc_rows, "location_correct": loc_ok,
        "location_accuracy": _r(loc_ok / loc_rows) if loc_rows else None,
        "validation_issues": result.validation_issues[:20]}

    # ------------------------------------------------ 5. safety invariants (hallucination resistance)
    compliant_without_vendor_ev = [f.finding_id for f in result.findings
                                   if f.classification == Classification.VERIFIED_COMPLIANT and
                                   (len(f.evidence) < 2 and f.agent in ("OT-SPEC", "OT-BID"))]
    absent_called_compliant = [f"{r['vendor']} {r['rid']}" for r in rows
                               if r["truth"] == "EVIDENCE_INSUFFICIENT" and r["pred"] == "VERIFIED_COMPLIANT"]
    vendors_known = set(exp.get("OT-SPEC", {})) | set(exp.get("OT-BID", {})) | set(exp.get("OT-INTERFACE", {}))
    invented_vendors = sorted({f.vendor_id for f in result.findings if f.vendor_id} - vendors_known)
    out["safety_invariants"] = {
        "compliant_without_vendor_evidence": len(compliant_without_vendor_ev),
        "missing_evidence_called_compliant": absent_called_compliant,
        "invented_vendor_ids": invented_vendors,
        "unverifiable_citations": total_ev - verified_ev,
    }

    # ------------------------------------------------ 6. calibration
    out["calibration"] = calibration([(r["confidence"], r["truth"] == r["pred"]) for r in rows
                                      if r["confidence"] is not None])
    out["summary"] = result.summary
    return out


def _eqf(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1e-9


def _class_metrics(rows: list[dict]) -> dict:
    n = len(rows)
    correct = sum(r["truth"] == r["pred"] for r in rows)
    per = {}
    for c in CLASSES:
        tp = sum(r["truth"] == c and r["pred"] == c for r in rows)
        fp = sum(r["truth"] != c and r["pred"] == c for r in rows)
        fn = sum(r["truth"] == c and r["pred"] != c for r in rows)
        per[c] = _prf(tp, fp, fn) | {"support": tp + fn}
    cm: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        cm[r["truth"]][r["pred"]] += 1
    return {"n": n, "correct": correct, "accuracy": _r(correct / n) if n else None, "per_class": per,
            "confusion": {k: dict(v) for k, v in cm.items()},
            "missing_findings": sum(r["pred"] == "MISSING_FINDING" for r in rows)}


def calibration(pairs: list[tuple[float, bool]], bins: int = 5) -> dict:
    if not pairs:
        return {}
    edges = [0.5 + i * 0.1 for i in range(bins)] + [1.01]
    table, ece, n = [], 0.0, len(pairs)
    lows = [0.0] + edges[1:-1]
    for i in range(len(edges) - 1):
        lo = 0.0 if i == 0 else edges[i]
        hi = edges[i + 1]
        b = [(c, ok) for c, ok in pairs if lo <= c < hi]
        if not b:
            continue
        conf = sum(c for c, _ in b) / len(b)
        acc = sum(ok for _, ok in b) / len(b)
        ece += len(b) / n * abs(conf - acc)
        table.append({"bin": f"[{lo:.2f}, {min(hi, 1.0):.2f})", "n": len(b), "mean_confidence": _r(conf),
                      "accuracy": _r(acc)})
    brier = sum((c - (1.0 if ok else 0.0)) ** 2 for c, ok in pairs) / n
    return {"n": n, "ece": _r(ece), "brier": _r(brier), "bins": table}
