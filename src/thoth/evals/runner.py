"""Golden-set evaluation runner (§33, §35 lessons applied).

Deterministic scorer (numbers / status / refusal-or-clarification language /
causal-claim gate), accuracy by group, and — with --compare — a paired
exact McNemar + Wilson summary of treatment (full graph) vs baseline (no
graph built), mirroring ontology/ingest/analyze_causal_ab.py. Same data,
same questions, same settings in both arms; no hidden retries.

Usage:
  python -m thoth.evals.runner [--compare] [--out evals/latest_results.json]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer3.answer import ask


def _binom_two_sided(k: int, n: int) -> float:
    if n == 0: return 1.0
    probs = [math.comb(n, i) for i in range(n + 1)]
    pk = probs[k] / 2 ** n
    return min(1.0, sum(p / 2 ** n for p in probs if p / 2 ** n <= pk + 1e-300))


def mcnemar_exact(b: int, c: int) -> float:
    """b = baseline-only correct, c = treatment-only correct (paired discordants)."""
    return _binom_two_sided(min(b, c), b + c)


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0: return 0.0, 0.0
    p = k / n; d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def score_case(case: dict, result: dict) -> dict:
    issues = []
    if result["status"] not in case.get("expected_status", ["ANSWERED"]):
        issues.append(f"status {result['status']} not in {case.get('expected_status')}")
    ans = result.get("answer", "")
    for v in case.get("expected_values", []):
        if f"{v:.2f}" not in ans and str(v) not in ans:
            issues.append(f"expected value {v} not in answer")
    for s in case.get("expected_contains", []):
        if s.lower() not in ans.lower():
            issues.append(f"expected text '{s}' not in answer")
    # causal-claim gate is enforced inside ask(); re-check here as an eval invariant
    cv = (result.get("evidence_bundle") or {}).get("claim_validation") or {}
    if result["status"] == "ANSWERED" and cv.get("valid") is False:
        issues.append(f"claim validation failed: {cv.get('issues')}")
    return {"id": case["id"], "group": case["group"], "status": result["status"],
            "pass": not issues, "issues": issues}


def seed_recorded_tn_imd(session) -> None:
    """Seed the recorded REAL IMD Tamil Nadu monthly aggregation
    (tests/fixtures/imd_tn_monthly_recorded.csv, derived live from NWIC
    manual-daily chunks 2015-2026) into imd_rainfall_tn_monthly."""
    from thoth.layer1.connectors.manual_csv import ManualCsvConnector
    from thoth.layer1.ingestion import IngestionService
    from thoth.registry.spec import SourceSpec
    spec = SourceSpec(
        source_code="imd", organisation="IMD via NWIC (recorded aggregation)",
        source_name="IMD Tamil Nadu manual daily (recorded monthly aggregation)",
        access_method="manual", trust_status="approved",
        dataset_code="imd_rainfall_tn_monthly",
        dataset_title="IMD rainfall, Tamil Nadu monthly (recorded from NWIC chunks)",
        domain="weather", frequency="monthly", geography_level="state",
        endpoint="tests/fixtures/imd_tn_monthly_recorded.csv",
        official=True, required_measures=["RAINFALL_MM"],
        indicator_units={"RAINFALL_MM": "mm"})
    IngestionService(session, raw_dir="data/raw").run(spec, ManualCsvConnector())


def run_suite(build_graph: bool = True, golden_path: str = "evals/golden_questions.json", agent: bool = False) -> dict:
    data = json.loads(Path(golden_path).read_text())
    session = session_factory("sqlite://")()
    try:
        ingest_all(session, live=False)  # production defaults: no synthetic fixture
        seed_recorded_tn_imd(session)  # real IMD TN aggregation recorded 2026-12-11 (NWIC chunks)
        if build_graph:
            from thoth.layer2.graph.build import build_graph
            build_graph(session)
        results = []
        for case in data["questions"]:
            ctx = dict(case.get("context") or {})
            if agent:
                ctx["agent"] = True
            res = ask(session, case["question"], ctx or None)
            results.append(score_case(case, res))
        by_group: dict[str, dict] = {}
        for r in results:
            g = by_group.setdefault(r["group"], {"pass": 0, "total": 0})
            g["total"] += 1; g["pass"] += int(r["pass"])
        total_pass = sum(r["pass"] for r in results)
        return {"arm": "treatment" if build_graph else "baseline",
                "accuracy": total_pass / len(results) if results else 0,
                "pass": total_pass, "total": len(results),
                "wilson_95": wilson(total_pass, len(results)),
                "by_group": by_group, "results": results}
    finally:
        session.close()


def compare(base: dict, treat: dict) -> dict:
    bmap = {r["id"]: r["pass"] for r in base["results"]}
    tmap = {r["id"]: r["pass"] for r in treat["results"]}
    b_only = sum(1 for i in bmap if bmap[i] and not tmap.get(i))
    t_only = sum(1 for i in tmap if tmap[i] and not bmap.get(i))
    return {"baseline_accuracy": base["accuracy"], "treatment_accuracy": treat["accuracy"],
            "discordant_baseline_only": b_only, "discordant_treatment_only": t_only,
            "mcnemar_exact_p": mcnemar_exact(b_only, t_only),
            "note": "Paired exact McNemar on discordant pairs; small discordant counts cannot "
                    "support strong significance claims (§35.1 lesson 8)."}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="thoth-eval")
    ap.add_argument("--compare", action="store_true", help="run baseline (no graph) vs treatment (graph)")
    ap.add_argument("--agent", action="store_true", help="route questions through the Muse Ember agent layer (needs OPENROUTER_API_KEY)")
    ap.add_argument("--out", default="evals/latest_results.json")
    ap.add_argument("--golden", default="evals/golden_questions.json")
    args = ap.parse_args(argv)
    treat = run_suite(True, args.golden, agent=args.agent)
    payload: dict = {"treatment": treat}
    if args.compare:
        base = run_suite(False, args.golden, agent=args.agent)
        payload["baseline"] = base
        payload["comparison"] = compare(base, treat)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload, indent=2))
    print(f"treatment: {treat['pass']}/{treat['total']} = {treat['accuracy']:.1%}")
    for g, v in treat["by_group"].items():
        print(f"  {g}: {v['pass']}/{v['total']}")
    if args.compare:
        c = payload["comparison"]
        print(f"baseline:  {payload['baseline']['pass']}/{payload['baseline']['total']} = {c['baseline_accuracy']:.1%}")
        print(f"McNemar exact p={c['mcnemar_exact_p']:.4f} "
              f"(discordants baseline-only={c['discordant_baseline_only']}, treatment-only={c['discordant_treatment_only']})")
    fails = [r for r in treat["results"] if not r["pass"]]
    for r in fails:
        print(f"FAIL {r['id']} [{r['group']}]: {'; '.join(r['issues'])}")
    print(f"wrote {args.out}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
