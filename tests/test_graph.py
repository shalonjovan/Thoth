import pytest

import thoth.layer2.graph.models  # noqa: F401  (register tables)
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import series
from thoth.layer1.cli import ingest_all
from thoth.layer2.causal.discovery import AlignedSeries, discover
from thoth.layer2.graph.integrate import incremental_update, integrate, latest_version
from thoth.layer2.graph.traverse import edges, neighbors, nodes, paths
from thoth.layer2.ontology.generator import OntologyBuilder


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s)
    yield s
    s.close()


def _desc(**kw):
    d = {"frequency": "monthly", "geography_level": "country", "unit": "index_points",
         "measurement_type": "index"}
    d.update(kw); return d


def _var_series(session, indicator, category, sector="Combined"):
    rows = series(session, dataset_code="mospi_cpi", indicator_code=indicator,
                  geography_code="ALL_INDIA", category_code=category, sector=sector)
    return [r["period_code"] for r in rows], [r["value"] for r in rows]


def _demo_causal(session):
    p1, food = _var_series(session, "CPI_INFLATION_YOY", "01")
    p2, head = _var_series(session, "CPI_INFLATION_YOY", "GEN")
    rain_rows = series(session, dataset_code="demo_rainfall_monthly",
                       indicator_code="RAINFALL_MM", geography_code="ALL_INDIA",
                       category_code="TOTAL")
    smap = {
        "CPI_INFLATION_YOY:01": AlignedSeries("CPI_INFLATION_YOY:01", p1, food, _desc(unit="percent", measurement_type="rate")),
        "CPI_INFLATION_YOY:GEN": AlignedSeries("CPI_INFLATION_YOY:GEN", p2, head, _desc(unit="percent", measurement_type="rate")),
        "RAINFALL_MM:TOTAL": AlignedSeries("RAINFALL_MM:TOTAL", [r["period_code"] for r in rain_rows],
                                           [r["value"] for r in rain_rows],
                                           _desc(unit="mm", measurement_type="rainfall_mm")),
    }
    names = list(smap)
    expert = {(names[0], names[1]): "plausible", (names[2], names[0]): "plausible"}
    return discover(smap, expert_constraints=expert)


def test_unified_graph_published_partof_and_causal_coexist(session):
    b = OntologyBuilder()
    ont_cpi = b.build(session, "mospi_cpi"); b.publish(session, ont_cpi)
    ont_rain = b.build(session, "demo_rainfall_monthly"); b.publish(session, ont_rain)
    res = _demo_causal(session)
    kv = integrate(session, [ont_cpi, ont_rain], res["artifacts"])
    assert kv.version == "kg-v1"
    ns = nodes(session, kv.version)
    ids = {n["node_id"] for n in ns}
    assert "cpt:variable:CPI_INFLATION_YOY:01" in ids
    assert "cpt:variable:CPI_INFLATION_YOY:GEN" in ids
    es = edges(session, kv.version)
    types = {e["relation_type"] for e in es}
    assert "PART_OF" in types  # hierarchy preserved, distinct from causal edges
    v = kv.validation
    assert v["nodes"] > 20 and "conflicts" in v


def test_traversal_paths_carry_evidence_status(session):
    kv = latest_version(session)
    food_var = "cpt:variable:CPI_INFLATION_YOY:01"
    nb = neighbors(session, food_var, kv.version)
    assert any(e["relation_type"] == "MEASURED_FOR" for e in nb)
    ps = paths(session, food_var, "cpt:category:01", max_depth=2, graph_version=kv.version)
    assert ps and all("evidence_status" in e for p in ps for e in p["edges"])


def test_incremental_update_new_dataset_only(session):
    b = OntologyBuilder()
    prior = b.latest(session, "mospi_cpi")
    kv2 = incremental_update(session, new_ontology=b.latest(session, "demo_rainfall_monthly") or b.build(session, "demo_rainfall_monthly"),
                             prior_ontologies=[prior], causal_artifacts=[])
    assert kv2.version == "kg-v2"
    assert kv2.parent_version == "kg-v1"
    assert kv2.changes["incremental"] is True
