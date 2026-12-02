"""Generate the annotated synthetic datasets (if missing), run the full pipeline and write a measured
evaluation report to reports/.   Usage:  python scripts/run_evaluation.py [--llm]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from otready.evaluation import evaluate_folder  # noqa: E402
from otready.synthetic.orion import generate  # noqa: E402

SETS = {"dev": ROOT / "data" / "projects" / "orion", "blind": ROOT / "data" / "projects" / "orion_blind"}


def fmt(x):
    return "n/a" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))


def section(name: str, r: dict) -> list[str]:
    L = [f"## {name}: {r['dataset']}", ""]
    re_ = r["requirement_extraction"]
    L += ["### Requirement extraction", f"- Exact field match (ID, parameter, operator, value, unit): "
          f"{re_['exact_field_match']}/{re_['parsed_in_truth']} = {fmt(re_['exact_match_rate'])}",
          f"- Page citation accuracy: {fmt(re_['page_citation_accuracy'])}",
          f"- Requirements correctly flagged as needing human interpretation: {re_['unparsed_flagged_correctly']}",
          f"- Missed (should have been flagged): {re_['unparsed_missed'] or 'none'}",
          f"- False alarms (parseable but flagged): {re_['unparsed_false_alarms'] or 'none'}",
          f"- Spurious requirements: {re_['spurious_parsed'] or 'none'}"]
    if re_["errors"]:
        L += ["- Extraction errors:"] + [f"  - {e}" for e in re_["errors"]]
    L += ["", "### Compliance classification (all agents)", ""]
    L += ["| Scope | n | Accuracy |", "|---|---|---|"]
    for k in ("classification", "classification_OT-SPEC", "classification_OT-BID", "classification_OT-INTERFACE"):
        c = r[k]
        L.append(f"| {k.replace('classification_', '') if '_' in k else 'All agents'} | {c['n']} | {fmt(c['accuracy'])} |")
    L += ["", "| Class | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
    for cls, m in r["classification"]["per_class"].items():
        L.append(f"| {cls} | {fmt(m['precision'])} | {fmt(m['recall'])} | {fmt(m['f1'])} | {m['support']} |")
    L += ["", "Confusion matrix (rows = truth, columns = prediction):", "", "```",
          json.dumps(r["classification"]["confusion"], indent=1), "```", ""]
    me, cd = r["missing_evidence_detection"], r["contradiction_detection"]
    L += ["### Targeted capabilities",
          f"- Missing evidence detected: {me['detected']}/{me['support']} (recall {fmt(me['recall'])})",
          f"- Contradictory specifications detected: {cd['detected']}/{cd['support']} (recall {fmt(cd['recall'])})"]
    for k, v in r["interface_mismatch_detection"].items():
        L.append(f"- Interface {k}: {v['detected']}/{v['support']} (recall {fmt(v['recall'])})")
    b, x = r["bid_exclusions"], r["cross_package_conflicts"]
    L += [f"- Bid exclusions: precision {fmt(b['precision'])}, recall {fmt(b['recall'])} "
          f"(tp {b['tp']}, fp {b['fp']}, fn {b['fn']})" + (f"; missed {b['missed']}" if b["missed"] else "") +
          (f"; unexpected {b['unexpected']}" if b["unexpected"] else ""),
          f"- Cross-package (technical vs quotation) conflicts: precision {fmt(x['precision'])}, recall "
          f"{fmt(x['recall'])}" + (f"; unexpected {x['unexpected']}" if x["unexpected"] else "") +
          (f"; missed {x['missed']}" if x["missed"] else "")]
    e = r["evidence_citation"]
    L += ["", "### Evidence citation accuracy",
          f"- Evidence excerpts re-located verbatim at the cited location: {e['verbatim_verified']}/{e['evidence_items']}"
          f" = {fmt(e['verbatim_rate'])}",
          f"- Findings citing the annotated document & page of the vendor statement: {e['location_correct']}/"
          f"{e['location_checked_findings']} = {fmt(e['location_accuracy'])}"]
    s = r["safety_invariants"]
    L += ["", "### Hallucination resistance / safety invariants",
          f"- Compliant findings without vendor evidence: {s['compliant_without_vendor_evidence']}",
          f"- Items with missing evidence classified compliant: {len(s['missing_evidence_called_compliant'])} "
          f"{s['missing_evidence_called_compliant'] or ''}",
          f"- Invented vendor IDs: {s['invented_vendor_ids'] or 'none'}",
          f"- Unverifiable citations: {s['unverifiable_citations']}"]
    cal = r["calibration"]
    L += ["", "### Confidence calibration",
          f"- Expected calibration error (ECE): {fmt(cal.get('ece'))}; Brier score: {fmt(cal.get('brier'))}; "
          f"n = {cal.get('n')}", "", "| Confidence bin | n | Mean confidence | Observed accuracy |", "|---|---|---|---|"]
    for bn in cal.get("bins", []):
        L.append(f"| {bn['bin']} | {bn['n']} | {fmt(bn['mean_confidence'])} | {fmt(bn['accuracy'])} |")
    if r["errors"]:
        L += ["", "### Every misclassification", ""] + [f"- {x}" for x in r["errors"]]
    return L + [""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="enable Gemini assistance (requires GEMINI_API_KEY)")
    ap.add_argument("--out", default="reports", help="output folder (baseline results are kept in reports/baseline_v0.1.0)")
    args = ap.parse_args()
    results = {}
    for name, folder in SETS.items():
        if not (folder / "manifest.json").exists():
            generate(folder, name)
        results[name] = evaluate_folder(folder, use_llm=args.llm)
    out = ROOT / args.out
    out.mkdir(exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    L = ["# OT-READY AI — Measured evaluation report", "", f"Run: {ts} · Gemini assistance: "
         f"{'ON' if args.llm else 'OFF (deterministic only)'}", "",
         "All figures below were computed by `scripts/run_evaluation.py` from an actual run. Nothing is estimated.",
         "", "**Read with care.** Both datasets are synthetic and were written by the same team that built the "
         "system. The development set was used while building; the blind set uses different phrasing, units, "
         "vendors and document layouts and was annotated before the system was run on it, but it is still "
         "small and synthetic. These numbers show the pipeline works as designed; they are **not** evidence of "
         "performance on real tender documents.", ""]
    L += section("Blind test set", results["blind"])
    L += section("Development set (used during development — optimistic)", results["dev"])
    (out / "evaluation_report.md").write_text("\n".join(L), encoding="utf-8")
    (out / "evaluation_results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    b = results["blind"]
    print(f"BLIND accuracy {fmt(b['classification']['accuracy'])} (n={b['classification']['n']}), "
          f"extraction {fmt(b['requirement_extraction']['exact_match_rate'])}, ECE {fmt(b['calibration'].get('ece'))}")
    print(f"DEV   accuracy {fmt(results['dev']['classification']['accuracy'])}")
    print(f"Report: {out / 'evaluation_report.md'}")


if __name__ == "__main__":
    main()
