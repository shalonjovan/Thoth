"""Data-derived evaluation for the question-only benchmark set.

The runner reads an already loaded, broad MoSPI store and sends each question
through ``ask(..., {"agent": False})``. Expected observations and derived
results are checked against that store's current view; no benchmark rows are
created or ingested here.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from collections import defaultdict
from itertools import product
from pathlib import Path

from sqlalchemy import func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from thoth.canonical.models import (
    ClassificationNode,
    Dataset,
    DatasetRelease,
    Geography,
    Indicator,
    Observation,
    PublicationState,
    TimePeriod,
)
from thoth.canonical.store import make_engine, session_factory
from thoth.layer1.catalogue import observations_for_slice
from thoth.layer3.answer import ask

_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_QUESTIONS = Path("evals") / "questions.json"
_MIN_BROAD_OBSERVATIONS = 10_000
_MIN_BROAD_GEOGRAPHIES = 10
_MIN_BROAD_PERIODS = 12
_PINNED_FIELDS = {
    "expected_values",
    "expected_contains",
    "expected_status",
    "expected_answer",
    "expected_text",
    "expected_output",
}


class BenchmarkDataUnavailable(RuntimeError):
    """No sufficiently broad, pre-loaded MoSPI store is available."""


def _binom_two_sided(k: int, n: int) -> float:
    if n == 0:
        return 1.0
    probs = [math.comb(n, i) for i in range(n + 1)]
    pk = probs[k] / 2**n
    return min(1.0, sum(p / 2**n for p in probs if p / 2**n <= pk + 1e-300))


def mcnemar_exact(b: int, c: int) -> float:
    """b = baseline-only correct, c = treatment-only correct (discordants)."""
    return _binom_two_sided(min(b, c), b + c)


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def benchmark_database_url() -> str | None:
    """Use an explicitly selected benchmark store or the local broad store."""
    configured = os.environ.get("THOTH_BENCHMARK_DATABASE_URL")
    if configured:
        return configured
    for local_store in (Path.cwd() / "thoth.db", _ROOT / "thoth.db"):
        if local_store.is_file():
            return f"sqlite:///{local_store}"
    return None


def _broad_store_summary(database_url: str) -> dict | None:
    """Return observed CPI breadth, without creating or modifying a database."""
    url = make_url(database_url)
    if (
        url.get_backend_name() == "sqlite"
        and url.database not in (None, "", ":memory:")
        and not Path(url.database).is_file()
    ):
        return None
    engine = make_engine(database_url)
    try:
        required_tables = {"dataset", "dataset_release", "observation", "time_period"}
        if not required_tables <= set(inspect(engine).get_table_names()):
            return None
        statement = (
            select(
                func.count(Observation.observation_id),
                func.count(func.distinct(Observation.geography_id)),
                func.count(func.distinct(TimePeriod.code)),
            )
            .select_from(Observation)
            .join(
                DatasetRelease,
                Observation.release_id == DatasetRelease.release_id,
            )
            .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
            .join(TimePeriod, Observation.period_id == TimePeriod.period_id)
            .where(
                Dataset.code == "mospi_cpi",
                DatasetRelease.state.in_(
                    [PublicationState.published, PublicationState.approved]
                ),
            )
        )
        with engine.connect() as connection:
            count, geographies, periods = connection.execute(statement).one()
        return {
            "observations": int(count or 0),
            "geographies": int(geographies or 0),
            "periods": int(periods or 0),
        }
    except SQLAlchemyError:
        return None
    finally:
        engine.dispose()


def _require_broad_store(database_url: str) -> dict:
    summary = _broad_store_summary(database_url)
    if (
        summary is None
        or summary["observations"] < _MIN_BROAD_OBSERVATIONS
        or summary["geographies"] < _MIN_BROAD_GEOGRAPHIES
        or summary["periods"] < _MIN_BROAD_PERIODS
    ):
        raise BenchmarkDataUnavailable(
            "broad MoSPI data is unavailable or too small for benchmark "
            "acceptance (requires at least "
            f"{_MIN_BROAD_OBSERVATIONS:,} observations across "
            f"{_MIN_BROAD_GEOGRAPHIES} geographies and {_MIN_BROAD_PERIODS} "
            "periods); set THOTH_BENCHMARK_DATABASE_URL to a broad recorded "
            "store. No fixture data was seeded."
        )
    return summary


def open_benchmark_session(database_url: str):
    """Open an existing broad store after a read-only breadth preflight."""
    _require_broad_store(database_url)
    return session_factory(database_url)()


def validate_questions(data: dict) -> list[dict]:
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise ValueError("question file must contain a questions list")
    if set(data) - {"version", "questions"}:
        raise ValueError("question file contains unsupported top-level fields")
    questions = data["questions"]
    if not questions:
        raise ValueError("question file must contain at least one question")

    seen_ids = set()
    for item in questions:
        if not isinstance(item, dict):
            raise ValueError("each question must be an object")
        pinned = sorted(_PINNED_FIELDS.intersection(item))
        if pinned:
            raise ValueError(
                "pinned expectation fields are forbidden: " + ", ".join(pinned)
            )
        if set(item) != {"id", "group", "question"}:
            raise ValueError(
                "each question must contain only id, group, and question"
            )
        if not all(isinstance(item[key], str) and item[key].strip()
                   for key in ("id", "group", "question")):
            raise ValueError("question id, group, and text must be non-empty strings")
        if item["id"] in seen_ids:
            raise ValueError(f"duplicate question id: {item['id']}")
        seen_ids.add(item["id"])
    return questions


def load_questions(path: str | Path = _DEFAULT_QUESTIONS) -> list[dict]:
    questions_path = Path(path)
    if not questions_path.is_absolute() and not questions_path.exists():
        questions_path = _ROOT / questions_path
    return validate_questions(json.loads(questions_path.read_text(encoding="utf-8")))


def _evidence_observation_entries(value) -> list[dict]:
    found = []

    def visit(item):
        if isinstance(item, dict):
            if item.get("observation_id"):
                found.append(item)
            for child in item.values():
                if isinstance(child, (dict, list)):
                    visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    unique = {}
    for item in found:
        unique.setdefault(item["observation_id"], item)
    return list(unique.values())


def _same_number(left, right) -> bool:
    try:
        left = float(left)
        right = float(right)
    except (TypeError, ValueError):
        return False
    return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-8)


def _aggregate(values: list[float], method: str | None) -> float | int | None:
    if not values:
        return None
    method = (method or "mean").lower()
    if method == "mean":
        return sum(values) / len(values)
    if method == "sum":
        return sum(values)
    if method == "min":
        return min(values)
    if method == "max":
        return max(values)
    if method == "count":
        return len(values)
    return None


def _verify_derived_results(session, result: dict, stored_by_id: dict) -> tuple[int, list[str]]:
    bundle = result.get("evidence_bundle") or {}
    parsed = result.get("parsed_query") or {}
    request = parsed.get("statistical_request") or {}
    operation = request.get("operation")
    aggregation = request.get("aggregation")
    issues = []
    checks = 0
    groups = (
        bundle.get("groups")
        or bundle.get("hierarchy_groups")
        or result.get("groups")
        or []
    )

    if operation in ("series", "period_aggregate"):
        requested_geographies = set(
            (request.get("filters") or {}).get("geography_codes") or []
        )
        requested_categories = set(
            (request.get("filters") or {}).get("category_codes") or []
        )
        start, end = parsed.get("period_start"), parsed.get("period_end")
        if start and end:
            try:
                year, month = map(int, start.split("-"))
                last_year, last_month = map(int, end.split("-"))
                requested_periods = []
                while (year, month) <= (last_year, last_month):
                    requested_periods.append(f"{year:04d}-{month:02d}")
                    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
            except (ValueError, TypeError):
                requested_periods = []
        else:
            requested_periods = []
        used_ids = {
            observation_id for group in groups
            for observation_id in group.get("observation_ids") or []
        }
        used_rows = [
            stored_by_id[observation_id] for observation_id in used_ids
            if observation_id in stored_by_id
        ]
        if used_rows:
            requested_geographies = requested_geographies or {
                row["geography"] for row in used_rows
            }
            requested_categories = requested_categories or {
                row["category_code"] for row in used_rows
            }
            if requested_periods:
                expected = set(product(
                    requested_geographies, requested_categories, requested_periods
                ))
                actual = {
                    (row["geography"], row["category_code"], row["period"])
                    for row in used_rows
                }
                missing = expected - actual
                if missing:
                    issues.append(
                        "requested coverage is incomplete: "
                        f"{len(missing)} geography/category/month combinations "
                        "are absent from the returned groups"
                    )
                else:
                    checks += 1

    if operation == "rank" and groups:
        grouping = request.get("group_by")
        if grouping in ("geography", "category"):
            if grouping == "geography":
                names = {
                    node.code: node.name
                    for node in session.scalars(select(Geography)).all()
                }
                code_key = "geography"
            else:
                names = {
                    node.code: node.name
                    for node in session.scalars(select(ClassificationNode)).all()
                }
                code_key = "category_code"
            grouped_values = defaultdict(list)
            for row in stored_by_id.values():
                name = names.get(row[code_key], row[code_key])
                grouped_values[name].append(float(row["value"]))
            expected_groups = sorted(
                (
                    (name, _aggregate(values, aggregation))
                    for name, values in grouped_values.items()
                ),
                key=lambda item: (-item[1], str(item[0])),
            )
            limit = (request.get("filters") or {}).get("limit")
            if limit is not None:
                expected_groups = expected_groups[:int(limit)]
            actual_groups = [(group.get("key"), group.get("value")) for group in groups]
            if len(actual_groups) != len(expected_groups) or any(
                actual_name != expected_name or not _same_number(actual_value, expected_value)
                for (actual_name, actual_value), (expected_name, expected_value)
                in zip(actual_groups, expected_groups)
            ):
                issues.append("ranking does not match the loaded candidate observations")
            else:
                checks += 1

    if operation == "weighted":
        reconciliation = bundle.get("reconciliation") or bundle.get(
            "weighted_core", {}
        ).get("reconciliation")
        if not reconciliation or reconciliation.get("passed") is not True:
            issues.append("weighted result lacks a passing source reconciliation")
        else:
            checks += 1
        core = bundle.get("weighted_core")
        if core:
            from thoth.layer3.statistics import (
                load_official_division_weights,
                weights_for_sector,
            )

            period = parsed.get("period_code") or parsed.get("period_end")
            try:
                prior_period = f"{int(period[:4]) - 1:04d}{period[4:]}"
                weights = weights_for_sector(
                    load_official_division_weights(), parsed.get("sector") or "Combined"
                )
                included = core["included_codes"]
                values = {
                    (row["category_code"], row["period"]): row["value"]
                    for row in stored_by_id.values()
                    if row["indicator"] == "CPI_INDEX"
                }
                current = sum(weights[code] * values[(code, period)] for code in included)
                prior = sum(weights[code] * values[(code, prior_period)] for code in included)
                expected_core = (current / prior - 1) * 100
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                issues.append("weighted core cannot be reconstructed from cited source indices")
            else:
                if not _same_number(core.get("rate_pct"), expected_core):
                    issues.append("weighted core differs from source indices and official weights")
                else:
                    checks += 1

    for group in groups:
        observation_ids = group.get("observation_ids") or []
        group_rows = [
            stored_by_id[observation_id]
            for observation_id in observation_ids
            if observation_id in stored_by_id
        ]
        if not group_rows:
            continue

        if operation == "group_count":
            children = set(group.get("child_codes") or [])
            nodes = session.scalars(select(ClassificationNode)).all()
            nodes_by_code = {node.code: node for node in nodes}
            loaded_codes = {
                record["category_code"] for record in stored_by_id.values()
            }
            child_level = (request.get("filters") or {}).get("child_level")

            def descends_from(node):
                current = node
                visited = set()
                while current.parent_code and current.code not in visited:
                    visited.add(current.code)
                    if current.parent_code == group.get("key"):
                        return True
                    current = nodes_by_code.get(current.parent_code)
                    if current is None:
                        return False
                return False

            expected_children = {
                node.code for node in nodes
                if node.code in loaded_codes
                and (not child_level or node.level == child_level)
                and descends_from(node)
            }
            if not children <= expected_children:
                issues.append(
                    f"group {group.get('key')} includes children outside the loaded hierarchy"
                )
            expected_value = len(children)
            if not _same_number(group.get("value"), expected_value):
                issues.append(f"group {group.get('key')} count disagrees with its child nodes")
            else:
                checks += 1
            continue

        if "left_value" in group and "right_value" in group:
            expected_difference = float(group["left_value"]) - float(group["right_value"])
            comparison_values = group.get("comparison_values") or []
            if len(comparison_values) == 2:
                left_source = [
                    float(row["value"]) for row in group_rows
                    if row["dimensions"].get("sector") == comparison_values[0]
                ]
                right_source = [
                    float(row["value"]) for row in group_rows
                    if row["dimensions"].get("sector") == comparison_values[1]
                ]
                if (
                    not _same_number(group["left_value"], _aggregate(left_source, aggregation))
                    or not _same_number(group["right_value"], _aggregate(right_source, aggregation))
                ):
                    issues.append(
                        f"group {group.get('key')} comparison values disagree with source observations"
                    )
            if not _same_number(group.get("value"), expected_difference):
                issues.append(f"group {group.get('key')} comparison difference is inconsistent")
            else:
                checks += 1
            continue

        values = [float(row["value"]) for row in group_rows]
        expected_value = (
            values[0]
            if operation in ("lookup", "threshold")
            else _aggregate(values, aggregation)
        )
        if expected_value is None or not _same_number(group.get("value"), expected_value):
            issues.append(f"group {group.get('key')} does not match its source observations")
        else:
            checks += 1

    if groups:
        computed = result.get("computed_numbers") or []
        group_values = [group.get("value") for group in groups]
        if len(computed) != len(group_values) or any(
            not _same_number(actual, expected)
            for actual, expected in zip(computed, group_values)
        ):
            issues.append("computed numbers disagree with the operation groups")
        else:
            checks += 1
    return checks, issues


def resolve_store_expectations(session, result: dict) -> dict:
    """Resolve cited observations from current store data and check derivations."""
    bundle = result.get("evidence_bundle") or {}
    entries = _evidence_observation_entries(bundle)
    issues = []
    ids = [entry["observation_id"] for entry in entries]
    stored_by_id = {}
    resolved = []

    if ids:
        rows = session.execute(
            select(
                Observation,
                Dataset.code,
                DatasetRelease.source_release_id,
                DatasetRelease.state,
                TimePeriod.code,
                Indicator.code,
            )
            .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
            .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
            .join(TimePeriod, Observation.period_id == TimePeriod.period_id)
            .join(Indicator, Observation.indicator_id == Indicator.indicator_id)
            .where(Observation.observation_id.in_(ids))
        ).all()
        by_id = {
            observation.observation_id: (
                observation, dataset_code, source_release_id, state, period_code,
                indicator_code,
            )
            for (
                observation, dataset_code, source_release_id, state, period_code,
                indicator_code,
            ) in rows
        }
        expected_dataset = (result.get("plan") or {}).get("primary_dataset")
        slice_periods = defaultdict(set)

        for entry in entries:
            observation_id = entry["observation_id"]
            stored = by_id.get(observation_id)
            if stored is None:
                issues.append(f"evidence observation {observation_id} is absent from the store")
                continue
            observation, dataset_code, source_release_id, state, period_code, indicator_code = stored
            release_state = getattr(state, "value", str(state))
            if release_state not in ("published", "approved"):
                issues.append(f"evidence observation {observation_id} is not published")
            if expected_dataset and dataset_code != expected_dataset:
                issues.append(f"evidence observation {observation_id} belongs to another dataset")
            if "value" in entry and not _same_number(entry["value"], observation.value_numeric):
                issues.append(f"evidence value for {observation_id} differs from the store")
            evidence_period = entry.get("period", entry.get("period_code"))
            if evidence_period is not None and evidence_period != period_code:
                issues.append(f"evidence period for {observation_id} differs from the store")
            if entry.get("indicator") and entry["indicator"] != indicator_code:
                issues.append(f"evidence indicator for {observation_id} differs from the store")

            slice_key = (
                dataset_code,
                indicator_code,
                observation.geography_id,
                (observation.dimensions or {}).get("sector"),
            )
            slice_periods[slice_key].add(period_code)
            stored_by_id[observation_id] = {
                "value": float(observation.value_numeric),
                "period": period_code,
                "dataset": dataset_code,
                "indicator": indicator_code,
                "geography": observation.geography_id,
                "category_code": observation.category_code,
                "dimensions": observation.dimensions or {},
                "release_id": observation.release_id,
                "source_release_id": source_release_id,
            }
            resolved.append({
                "observation_id": observation_id,
                "value": float(observation.value_numeric),
                "period": period_code,
                "dataset": dataset_code,
                "indicator": indicator_code,
                "release_id": observation.release_id,
                "source_release_id": source_release_id,
            })

        current_ids_by_slice = {}
        for slice_key, period_codes in slice_periods.items():
            dataset_code, indicator_code, geography_code, sector = slice_key
            selected = observations_for_slice(
                session,
                dataset_code=dataset_code,
                indicator_code=indicator_code,
                geography_code=geography_code,
                period_codes=sorted(period_codes),
                sector=sector,
            )
            current_ids_by_slice[slice_key] = {
                item["observation_id"] for item in selected
            }

        for entry in entries:
            observation_id = entry["observation_id"]
            stored = by_id.get(observation_id)
            if stored is None:
                continue
            observation, dataset_code, _, _, period_code, indicator_code = stored
            slice_key = (
                dataset_code,
                indicator_code,
                observation.geography_id,
                (observation.dimensions or {}).get("sector"),
            )
            if observation_id not in current_ids_by_slice.get(slice_key, set()):
                issues.append(
                    f"evidence observation {observation_id} is not in the current view"
                )

    if result.get("status") == "ANSWERED" and not resolved:
        issues.append("answered result has no source observation evidence")
    derived_checks, derived_issues = _verify_derived_results(
        session, result, stored_by_id)
    issues.extend(derived_issues)
    return {
        "observations": resolved,
        "issues": issues,
        "derived_checks": derived_checks,
    }


def score_case(session, case: dict, result: dict) -> dict:
    issues = []
    if result.get("status") != "ANSWERED":
        issues.append(f"status {result.get('status')} is not ANSWERED")

    bundle = result.get("evidence_bundle") or {}
    claim_validation = bundle.get("claim_validation") or {}
    if result.get("status") == "ANSWERED" and claim_validation.get("valid") is not True:
        issues.append("answer lacks passing claim-validation evidence")
    if result.get("status") == "ANSWERED" and not bundle.get("calculations"):
        issues.append("answer lacks calculation evidence")

    expectations = resolve_store_expectations(session, result)
    issues.extend(expectations["issues"])
    return {
        "id": case["id"],
        "group": case["group"],
        "status": result.get("status"),
        "pass": not issues,
        "issues": issues,
        "observation_count": len(expectations["observations"]),
        "derived_checks": expectations["derived_checks"],
    }


def run_suite(
    questions_path: str | Path = _DEFAULT_QUESTIONS,
    *,
    database_url: str | None = None,
) -> dict:
    selected_url = database_url or benchmark_database_url()
    if not selected_url:
        raise BenchmarkDataUnavailable(
            "no broad MoSPI database is configured; set "
            "THOTH_BENCHMARK_DATABASE_URL or provide the local thoth.db store. "
            "No fixture data was seeded."
        )
    questions = load_questions(questions_path)
    session = open_benchmark_session(selected_url)
    try:
        results = []
        for case in questions:
            answer = ask(session, case["question"], {"agent": False})
            results.append(score_case(session, case, answer))
        by_group: dict[str, dict] = {}
        for item in results:
            group = by_group.setdefault(item["group"], {"pass": 0, "total": 0})
            group["total"] += 1
            group["pass"] += int(item["pass"])
        passed = sum(item["pass"] for item in results)
        return {
            "accuracy": passed / len(results) if results else 0.0,
            "pass": passed,
            "total": len(results),
            "wilson_95": wilson(passed, len(results)),
            "by_group": by_group,
            "results": results,
        }
    finally:
        session.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="thoth-eval")
    parser.add_argument(
        "--questions",
        default=str(_DEFAULT_QUESTIONS),
        help="question-only JSON input set (defaults to evals/questions.json)",
    )
    parser.add_argument("--out", default="evals/latest_results.json")
    args = parser.parse_args(argv)
    try:
        summary = run_suite(args.questions)
    except BenchmarkDataUnavailable as exc:
        print(f"ERROR: {exc}")
        return 2

    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"evaluation: {summary['pass']}/{summary['total']} = {summary['accuracy']:.1%}")
    for group, counts in summary["by_group"].items():
        print(f"  {group}: {counts['pass']}/{counts['total']}")
    for item in summary["results"]:
        if not item["pass"]:
            print(f"FAIL {item['id']} [{item['group']}]: {'; '.join(item['issues'])}")
    print(f"wrote {args.out}")
    return 0 if summary["pass"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
