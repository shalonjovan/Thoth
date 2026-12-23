"""Reusable, deterministic statistical operations over the current data view."""
from __future__ import annotations

from collections import defaultdict
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.canonical.models import ClassificationNode, Geography, Indicator, TimePeriod
from thoth.canonical.store import latest_observations
from thoth.layer3.understanding import ParsedQuery, StatisticalRequest


def _matches(actual, expected) -> bool:
    if isinstance(expected, (list, tuple, set)):
        return actual in expected
    return actual == expected


def _aggregate(values: list[float], method: str | None):
    method = (method or "mean").lower()
    if not values:
        return None
    if method == "mean":
        return float(mean(values))
    if method == "sum":
        return float(sum(values))
    if method == "min":
        return min(values)
    if method == "max":
        return max(values)
    if method == "count":
        return len(values)
    raise ValueError(f"unsupported aggregation {method!r}")


def _row_key(row: dict, group_by: str | None):
    if isinstance(group_by, list):
        return tuple(_row_key(row, dimension) for dimension in group_by)
    if group_by in (None, "observation"):
        return row["observation_id"]
    if group_by == "geography":
        return row["geography_name"]
    if group_by == "category":
        return row["category_name"]
    if group_by == "period":
        return row["period_code"]
    if group_by == "quarter":
        year, month = row["period_code"].split("-")
        return f"{year}-Q{(int(month) - 1) // 3 + 1}"
    if group_by == "year":
        return row["period_code"][:4]
    if group_by == "sector":
        return (row["dimensions"] or {}).get("sector")
    if group_by == "parent":
        return row.get("parent_code") or row["category_code"]
    if group_by in (row["dimensions"] or {}):
        return row["dimensions"][group_by]
    raise ValueError(f"unsupported grouping dimension {group_by!r}")


def _abstain(reason: str, detail: str) -> dict:
    return {
        "status": "ABSTAIN",
        "answer": detail,
        "groups": [],
        "computed_numbers": [],
        "observations": [],
        "calculations": [],
        "evidence_bundle": {"reason": reason},
    }


def _evidence_row(row: dict) -> dict:
    return {
        "observation_id": row["observation_id"],
        "indicator": row["indicator_code"],
        "geography": row["geography_code"],
        "period": row["period_code"],
        "category_code": row["category_code"],
        "dimensions": row["dimensions"],
        "value": row["value"],
        "unit": row["unit_code"],
        "quality_flags": row["quality_flags"],
    }


def _base_rows(
    session: Session,
    dataset_code: str,
    indicator_code: str,
    request: StatisticalRequest,
    parsed: ParsedQuery,
) -> list[dict]:
    indicator = session.scalar(select(Indicator).where(Indicator.code == indicator_code))
    if indicator is None:
        return []
    geography_metadata_by_code = {
        geo.code: geo for geo in session.scalars(select(Geography)).all()
    }
    geography_names = {
        code: geo.name for code, geo in geography_metadata_by_code.items()
    }
    period_codes = {
        period.period_id: period.code for period in session.scalars(select(TimePeriod)).all()
    }
    filters = dict(request.filters)
    if (parsed.period_code and "period_code" not in filters
            and request.operation not in ("series", "period_aggregate")):
        filters["period_code"] = parsed.period_code
    if parsed.period_start and "period_start" not in filters:
        filters["period_start"] = parsed.period_start
    if parsed.period_end and "period_end" not in filters:
        filters["period_end"] = parsed.period_end
    group_dimensions = (
        request.group_by if isinstance(request.group_by, list)
        else [request.group_by] if request.group_by else []
    )
    if (
        request.operation not in ("group_count", "threshold")
        and "category" not in group_dimensions
        and "category_codes" not in filters
        and parsed.category_code
        and "category_code" not in filters
    ):
        filters["category_code"] = parsed.category_code
    if (parsed.geography_code and "geography_code" not in filters
            and "geography_codes" not in filters
            and not (request.operation == "rank" and request.group_by == "geography")
            and not (request.operation == "compare" and request.group_by == "geography"
                     and filters.get("reference_geography"))
            and request.operation != "group_count"):
        filters["geography_code"] = parsed.geography_code
    nodes = {
        node.code: node
        for node in session.scalars(select(ClassificationNode)).all()
    }

    # Push slice filters directly into SQL so large PostgreSQL stores (800k+ rows)
    # never load unrelated observations into memory.
    sql_period_ids: list[str] | None = None
    if filters.get("period_code") or filters.get("period_start") or filters.get("period_end"):
        p_code = filters.get("period_code")
        p_start = str(filters["period_start"]) if filters.get("period_start") else None
        p_end = str(filters["period_end"]) if filters.get("period_end") else None
        sql_period_ids = [
            pid for pid, code in period_codes.items()
            if (not p_code or code == p_code)
            and (not p_start or code >= p_start)
            and (not p_end or code <= p_end)
        ]

    sql_geo_ids: list[str] | None = None
    if filters.get("geography_codes") is not None:
        sql_geo_ids = list(filters["geography_codes"])
    elif filters.get("geography_code") is not None:
        sql_geo_ids = [filters["geography_code"]]
    elif filters.get("geography_level"):
        gl = filters["geography_level"]
        sql_geo_ids = [code for code, g in geography_metadata_by_code.items() if g.level == gl]

    sql_cat_codes: list[str] | None = None
    if filters.get("category_codes") is not None:
        sql_cat_codes = list(filters["category_codes"])
    elif filters.get("category_code") is not None:
        sql_cat_codes = [filters["category_code"]]
    elif filters.get("category_parent"):
        cp = filters["category_parent"]
        desc = []
        for code, node in nodes.items():
            cur = node
            visited = set()
            while cur is not None and cur.code not in visited and cur.code != cp:
                visited.add(cur.code)
                cur = nodes.get(cur.parent_code)
            if cur is not None and cur.code == cp:
                desc.append(code)
        sql_cat_codes = desc
    elif filters.get("category_level"):
        cl = filters["category_level"]
        sql_cat_codes = [code for code, n in nodes.items() if n.level == cl]

    if request.operation == "group_count" and sql_period_ids is None and sql_geo_ids is None:
        from sqlalchemy import func as _func
        from thoth.canonical.models import Dataset, DatasetRelease, Observation, PublicationState
        gc_q = (
            select(Observation.category_code, _func.min(Observation.observation_id))
            .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
            .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
            .where(
                Dataset.code == dataset_code,
                Observation.indicator_id == indicator.indicator_id,
                Observation.value_numeric.is_not(None),
                Observation.category_code.is_not(None),
                DatasetRelease.state.in_([PublicationState.published, PublicationState.approved]),
            )
            .group_by(Observation.category_code)
        )
        if sql_cat_codes is not None:
            if not sql_cat_codes:
                return []
            gc_q = gc_q.where(Observation.category_code.in_(sql_cat_codes))
        sample_ids = [obs_id for _, obs_id in session.execute(gc_q).all()]
        if not sample_ids:
            return []
        sample_obs = session.scalars(
            select(Observation).where(Observation.observation_id.in_(sample_ids))
        ).all()
        return [
            {
                "observation_id": obs.observation_id,
                "indicator_code": indicator_code,
                "geography_code": obs.geography_id,
                "geography_name": geography_names.get(obs.geography_id, obs.geography_id),
                "period_code": period_codes.get(obs.period_id, ""),
                "category_code": obs.category_code,
                "category_name": nodes[obs.category_code].name if obs.category_code in nodes else obs.category_code,
                "dimensions": obs.dimensions or {},
                "value": float(obs.value_numeric),
                "unit_code": obs.unit_code,
                "quality_flags": list(obs.quality_flags or []),
            }
            for obs in sample_obs
        ]

    rows = []
    for observation in latest_observations(
        session,
        dataset_code=dataset_code,
        indicator_id=indicator.indicator_id,
        geography_ids=sql_geo_ids,
        period_ids=sql_period_ids,
        category_codes=sql_cat_codes,
        non_null=True,
    ):
        if observation.indicator_id != indicator.indicator_id:
            continue
        period_code = period_codes.get(observation.period_id)
        if period_code is None or observation.value_numeric is None:
            continue
        if filters.get("period_code") and period_code != filters["period_code"]:
            continue
        if filters.get("period_start") and period_code < str(filters["period_start"]):
            continue
        if filters.get("period_end") and period_code > str(filters["period_end"]):
            continue
        geographies = filters.get("geography_codes")
        if geographies is not None and observation.geography_id not in geographies:
            continue
        geography = filters.get("geography_code")
        if geography is not None and observation.geography_id != geography:
            continue
        geography_level = filters.get("geography_level")
        geography_metadata = geography_metadata_by_code.get(observation.geography_id)
        if geography_level and (
            geography_metadata is None or geography_metadata.level != geography_level
        ):
            continue
        categories = filters.get("category_codes")
        if categories is not None and observation.category_code not in categories:
            continue
        category = filters.get("category_code")
        if category is not None and observation.category_code != category:
            continue
        category_node = nodes.get(observation.category_code)
        category_level = filters.get("category_level")
        if category_level and (
            category_node is None or category_node.level != category_level
        ):
            continue
        category_parent = filters.get("category_parent")
        if category_parent:
            parent = category_node
            visited = set()
            while parent is not None and parent.code not in visited \
                    and parent.code != category_parent:
                visited.add(parent.code)
                parent = nodes.get(parent.parent_code)
            if parent is None or parent.code != category_parent:
                continue
        if any(
            not _matches((observation.dimensions or {}).get(key), value)
            for key, value in request.dimensions.items()
        ):
            continue
        if any(
            key not in {
                "period_code", "period_start", "period_end",
                "geography_code", "geography_codes", "geography_level", "category_code",
                "category_codes", "parent_level", "child_level", "limit",
                "comparator", "category_parent", "category_level",
                "reference_geography",
                "comparison_values",
            }
            and not _matches((observation.dimensions or {}).get(key), value)
            for key, value in filters.items()
        ):
            continue
        rows.append({
            "observation_id": observation.observation_id,
            "indicator_code": indicator_code,
            "geography_code": observation.geography_id,
            "geography_name": geography_names.get(
                observation.geography_id, observation.geography_id),
            "period_code": period_code,
            "category_code": observation.category_code,
            "category_name": observation.category_code,
            "dimensions": observation.dimensions or {},
            "value": float(observation.value_numeric),
            "unit_code": observation.unit_code,
            "quality_flags": list(observation.quality_flags or []),
        })

    for row in rows:
        node = nodes.get(row["category_code"])
        row["category_name"] = node.name if node is not None else row["category_code"]
    return rows


def _group_rows(rows: list[dict], group_by: str | None,
                aggregation: str | None) -> list[dict]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[_row_key(row, group_by)].append(row)
    output = []
    for key in sorted(grouped, key=str):
        items = grouped[key]
        output.append({
            "key": key,
            "value": _aggregate([row["value"] for row in items], aggregation),
            "count": len(items),
            "observation_ids": [row["observation_id"] for row in items],
        })
    return output


def _group_count(session: Session, rows: list[dict],
                 request: StatisticalRequest) -> dict:
    loaded_codes = {row["category_code"] for row in rows if row["category_code"]}
    nodes = session.scalars(select(ClassificationNode)).all()
    all_nodes_by_code = {node.code: node for node in nodes}
    loaded_nodes = [node for node in nodes if node.code in loaded_codes]
    representative_rows = {}
    for row in rows:
        code = row["category_code"]
        if code and code not in representative_rows:
            representative_rows[code] = row
    parent_level = request.filters.get("parent_level")
    child_level = request.filters.get("child_level")
    parents = [
        node for node in loaded_nodes
        if not parent_level or node.level == parent_level
    ]

    def descends_from(node: ClassificationNode, parent_code: str) -> bool:
        current = node
        visited = set()
        while current.parent_code and current.code not in visited:
            visited.add(current.code)
            if current.parent_code == parent_code:
                return True
            current = all_nodes_by_code.get(current.parent_code)
            if current is None:
                return False
        return False

    groups = []
    for parent in sorted(parents, key=lambda item: item.code):
        children = [
            node for node in loaded_nodes
            if node.code != parent.code and descends_from(node, parent.code)
            and (not child_level or node.level == child_level)
        ]
        groups.append({
            "key": parent.code,
            "name": parent.name,
            "value": len(children),
            "count": len(children),
            "child_codes": sorted(node.code for node in children),
            "observation_ids": [
                representative_rows[node.code]["observation_id"]
                for node in sorted(children, key=lambda item: item.code)
            ],
        })
    if not groups:
        return _abstain(
            "no_matching_hierarchy",
            "No loaded hierarchy nodes match the requested parent and child levels.",
        )
    observations = [
        _evidence_row(representative_rows[code])
        for code in sorted({
            code for group in groups for code in group["child_codes"]
        })
    ]
    calculations = ["count distinct loaded child nodes for each loaded parent node"]
    return {
        "status": "ANSWERED",
        "answer": "; ".join(f"{item['name']} ({item['key']}): {item['value']}"
                            for item in groups),
        "groups": groups,
        "computed_numbers": [item["value"] for item in groups],
        "observations": observations,
        "calculations": calculations,
        "evidence_bundle": {
            "observations": observations,
            "hierarchy_groups": groups,
            "calculations": calculations,
        },
    }


def execute_statistical_request(
    session: Session,
    dataset_code: str,
    indicator_code: str,
    parsed: ParsedQuery,
) -> dict:
    """Execute a typed operation against the latest loaded observations.

    The function only reads values and dimensions from the canonical store;
    missing matches are reported as abstentions and never substituted.
    """
    request = parsed.statistical_request
    if request is None:
        return _abstain(
            "operation_missing",
            "The requested statistical operation could not be resolved.",
        )
    if request.operation == "weighted":
        from thoth.layer3.answer import _weighted_analysis_answer
        from thoth.layer3.validation import validate_claims

        weighted_result = _weighted_analysis_answer(session, parsed, dataset_code)
        if isinstance(weighted_result, dict):
            evidence = weighted_result.get("evidence_bundle") or {}
            return {
                **weighted_result,
                "groups": [],
                "computed_numbers": weighted_result.get("computed_numbers", []),
                "observations": evidence.get("observations", []),
                "calculations": evidence.get("calculations", []),
            }
        if weighted_result is None:
            return _abstain(
                "weighted_inputs_unavailable",
                "The loaded observations do not support the requested weighted measure.",
            )
        answer, computed_numbers, evidence = weighted_result
        evidence = dict(evidence)
        evidence["claim_validation"] = validate_claims(
            answer, evidence.get("graph_evidence", []), computed_numbers)
        return {
            "status": "ANSWERED",
            "answer": answer,
            "groups": [],
            "computed_numbers": computed_numbers,
            "observations": evidence.get("observations", []),
            "calculations": evidence.get("calculations", []),
            "evidence_bundle": evidence,
        }
    group_dimensions = (
        request.group_by if isinstance(request.group_by, list)
        else [request.group_by] if request.group_by else []
    )
    rows = _base_rows(session, dataset_code, indicator_code, request, parsed)
    if request.operation == "group_count":
        return _group_count(session, rows, request)
    if not rows:
        return _abstain(
            "no_matching_observations",
            "No loaded observations match the requested filters; no value was substituted.",
        )
    group_by = request.group_by
    aggregation = request.aggregation
    if request.operation == "series":
        group_by = group_by or "period"
        aggregation = aggregation or "mean"
    elif request.operation == "rank":
        group_by = group_by or "geography"
        aggregation = aggregation or "mean"
    elif request.operation == "period_aggregate":
        group_by = group_by or "period"
        aggregation = aggregation or "mean"
    elif request.operation in ("lookup", "threshold"):
        group_by = "observation"
        aggregation = None
    elif request.operation == "compare":
        aggregation = aggregation or "mean"

    if request.operation == "threshold":
        threshold = request.threshold
        comparator = request.comparator or request.filters.get("comparator") or "gt"
        compare = {
            "gt": lambda value: value > threshold,
            "gte": lambda value: value >= threshold,
            "lt": lambda value: value < threshold,
            "lte": lambda value: value <= threshold,
            "eq": lambda value: value == threshold,
            "ne": lambda value: value != threshold,
        }.get(str(comparator).lower())
        if threshold is None or compare is None:
            return _abstain(
                "threshold_definition_missing",
                "A numeric threshold and supported comparator are required.",
            )
        rows = [row for row in rows if compare(row["value"])]
        if not rows:
            return _abstain(
                "no_threshold_matches",
                "No loaded observations satisfy the requested threshold.",
            )

    comparison_values = request.filters.get("comparison_values")
    if request.operation == "compare" and comparison_values and "sector" in group_dimensions:
        if len(comparison_values) != 2:
            return _abstain(
                "comparison_values_invalid",
                "Exactly two comparison values are required for a paired comparison.",
            )
        sector_dimension = request.filters.get("comparison_dimension", "sector")
        paired = defaultdict(lambda: defaultdict(list))
        observations_by_pair = defaultdict(list)
        other_dimensions = [
            dimension for dimension in group_dimensions if dimension != sector_dimension
        ]
        for row in rows:
            value_key = (row["dimensions"] or {}).get(sector_dimension)
            if value_key not in comparison_values:
                continue
            group_key = (
                tuple(_row_key(row, dimension) for dimension in other_dimensions)
                if len(other_dimensions) > 1
                else _row_key(row, other_dimensions[0]) if other_dimensions
                else "difference"
            )
            paired[group_key][value_key].append(row["value"])
            observations_by_pair[(group_key, value_key)].append(row["observation_id"])
        groups = []
        left_name, right_name = comparison_values
        for key in sorted(paired, key=str):
            values = paired[key]
            if left_name not in values or right_name not in values:
                continue
            left_value = _aggregate(values[left_name], aggregation)
            right_value = _aggregate(values[right_name], aggregation)
            groups.append({
                "key": key,
                "value": left_value - right_value,
                "left_value": left_value,
                "right_value": right_value,
                "comparison_values": list(comparison_values),
                "count": len(values[left_name]) + len(values[right_name]),
                "observation_ids": (
                    observations_by_pair[(key, left_name)]
                    + observations_by_pair[(key, right_name)]
                ),
            })
        if not groups:
            return _abstain(
                "comparison_pair_missing",
                "No loaded groups contain both requested comparison values.",
            )
        calculations = [
            f"{left_name} − {right_name} per {', '.join(other_dimensions) or 'series'}",
            f"aggregation = {aggregation}",
        ]
        observations = [_evidence_row(row) for row in rows]
        return {
            "status": "ANSWERED",
            "answer": "; ".join(
                f"{group['key']}: {group['value']:.2f}" for group in groups
            ),
            "groups": groups,
            "computed_numbers": [float(group["value"]) for group in groups],
            "observations": observations,
            "calculations": calculations,
            "evidence_bundle": {
                "observations": observations,
                "groups": groups,
                "calculations": calculations,
            },
        }

    if request.operation == "compare" and request.filters.get("reference_geography"):
        reference = request.filters["reference_geography"]
        reference_rows = [
            row for row in rows if row["geography_code"] == reference
        ]
        if not reference_rows:
            return _abstain(
                "comparison_reference_missing",
                "The requested comparison reference is not present in the loaded data.",
            )
        reference_value = _aggregate(
            [row["value"] for row in reference_rows], aggregation)
        comparator = (request.comparator
                      or request.filters.get("comparator") or "gt")
        predicates = {
            "gt": lambda value: value > reference_value,
            "gte": lambda value: value >= reference_value,
            "lt": lambda value: value < reference_value,
            "lte": lambda value: value <= reference_value,
            "eq": lambda value: value == reference_value,
            "ne": lambda value: value != reference_value,
        }
        predicate = predicates.get(str(comparator).lower())
        if predicate is None:
            return _abstain(
                "comparison_operator_unsupported",
                "The requested comparison operator is not supported.",
            )
        compared = [
            row for row in rows
            if row["geography_code"] != reference
            and predicate(row["value"])
        ]
        groups = _group_rows(compared, group_by, aggregation)
        groups.sort(key=lambda item: (-item["value"], str(item["key"])))
    else:
        groups = _group_rows(rows, group_by, aggregation)
    if request.operation == "rank":
        groups.sort(key=lambda item: (-item["value"], str(item["key"])))
        limit = request.filters.get("limit")
        if limit is not None:
            groups = groups[:max(0, int(limit))]
    elif not (
        request.operation == "compare"
        and request.filters.get("reference_geography")
    ):
        groups.sort(key=lambda item: str(item["key"]))
    if request.operation == "threshold":
        names_by_id = {
            row["observation_id"]: row["category_name"] for row in rows
        }
        for group in groups:
            group["key"] = names_by_id.get(group["key"], group["key"])

    calculations = [
        f"{request.operation} over the latest loaded observations",
        f"group by {group_by}" if group_by else "no grouping dimension",
    ]
    if aggregation:
        calculations.append(f"aggregation = {aggregation}")
    if (
        request.operation == "compare"
        and not request.filters.get("reference_geography")
        and len(groups) > 1
    ):
        values = [float(group["value"]) for group in groups]
        difference = max(values) - min(values)
        groups.append({"key": "difference", "value": difference, "count": len(values)})
        calculations.append("difference = maximum grouped value − minimum grouped value")
    elif request.operation == "compare" and request.filters.get("reference_geography"):
        calculations.append(
            f"compare grouped values against loaded reference {request.filters['reference_geography']}"
        )
    observations = [_evidence_row(row) for row in rows]
    answer = "; ".join(
        f"{group['key']}: {group['value']:.2f}"
        if isinstance(group.get("value"), (int, float))
        else f"{group['key']}: {group['value']}"
        for group in groups
    )
    return {
        "status": "ANSWERED",
        "answer": answer,
        "groups": groups,
        "computed_numbers": [
            float(group["value"])
            for group in groups
            if isinstance(group.get("value"), (int, float))
        ],
        "observations": observations,
        "calculations": calculations,
        "evidence_bundle": {
            "observations": observations,
            "groups": groups,
            "calculations": calculations,
        },
    }
