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
    ingest_all(s, live=False)
    from tests.support.recorded_data import seed_recorded_tn_imd
    seed_recorded_tn_imd(s)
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
    p1, food = _var_series(session, "CPI_INDEX", "01")
    p2, head = _var_series(session, "CPI_INDEX", "GEN")
    smap = {
        "CPI_INDEX:01": AlignedSeries("CPI_INDEX:01", p1, food, _desc()),
        "CPI_INDEX:GEN": AlignedSeries("CPI_INDEX:GEN", p2, head, _desc()),
    }
    expert = {("CPI_INDEX:01", "CPI_INDEX:GEN"): "plausible"}
    return discover(smap, expert_constraints=expert)


def test_unified_graph_published_partof_and_causal_coexist(session):
    b = OntologyBuilder()
    ont_cpi = b.build(session, "mospi_cpi"); b.publish(session, ont_cpi)
    ont_rain = b.build(session, "imd_rainfall_tn_monthly"); b.publish(session, ont_rain)
    res = _demo_causal(session)
    kv = integrate(session, [ont_cpi, ont_rain], res["artifacts"])
    assert kv.version == "kg-v1"
    ns = nodes(session, kv.version)
    ids = {n["node_id"] for n in ns}
    assert "cpt:variable:CPI_INDEX:01" in ids
    assert "cpt:variable:CPI_INDEX:GEN" in ids
    es = edges(session, kv.version)
    types = {e["relation_type"] for e in es}
    assert "PART_OF" in types  # hierarchy preserved, distinct from causal edges
    v = kv.validation
    assert v["nodes"] > 20 and "conflicts" in v


def test_traversal_paths_carry_evidence_status(session):
    kv = latest_version(session)
    food_var = "cpt:variable:CPI_INDEX:01"
    nb = neighbors(session, food_var, kv.version)
    assert any(e["relation_type"] == "MEASURED_FOR" for e in nb)
    ps = paths(session, food_var, "cpt:category:01", max_depth=2, graph_version=kv.version)
    assert ps and all("evidence_status" in e for p in ps for e in p["edges"])


def test_incremental_update_new_dataset_only(session):
    b = OntologyBuilder()
    prior = b.latest(session, "mospi_cpi")
    kv2 = incremental_update(session, new_ontology=b.latest(session, "imd_rainfall_tn_monthly") or b.build(session, "imd_rainfall_tn_monthly"),
                             prior_ontologies=[prior], causal_artifacts=[])
    assert kv2.version == "kg-v2"
    assert kv2.parent_version == "kg-v1"
    assert kv2.changes["incremental"] is True
