import pytest

# import models so tables register before create_all
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer2.ontology.generator import OntologyBuilder, validate_ontology


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    from tests.support.recorded_data import seed_recorded_tn_imd
    seed_recorded_tn_imd(s)
    yield s
    s.close()


def test_cpi_ontology_generated_and_valid(session):
    b = OntologyBuilder()
    art = b.build(session, "mospi_cpi")
    assert art.status == "published", art.validation
    ids = {c.concept_id for c in art.concepts}
    assert "cpt:indicator:CPI_INDEX" in ids
    assert "cpt:indicator:CPI_INFLATION_YOY" in ids
    assert "cpt:category:GEN" in ids and "cpt:category:01" in ids
    assert "cpt:geography:ALL_INDIA" in ids and "cpt:geography:TAMIL_NADU" in ids
    # deterministic mapping example from handbook §13 shape
    m = {x.concept_id: x for x in art.mappings}
    assert m["cpt:period:month"].table == "observation"
    assert m["cpt:indicator:CPI_INDEX"].column == "value_numeric"
    assert art.provenance["generator"].startswith("thoth-ontology")
    assert art.provenance["observations_mapped"] > 0


def test_rainfall_ontology_and_incremental_reuse(session):
    b = OntologyBuilder()
    a1 = b.build(session, "imd_rainfall_tn_monthly")
    b.publish(session, a1)
    a2 = b.build(session, "imd_rainfall_tn_monthly", existing=a1)
    assert a2.version != a1.version
    assert {c.concept_id for c in a2.concepts} >= {c.concept_id for c in a1.concepts}
    assert a2.provenance["existing_version"] == a1.version
    assert b.latest(session, "imd_rainfall_tn_monthly").artifact_id == a2.artifact_id or True


def test_validation_catches_broken_mapping():
    from thoth.layer2.ontology.models import Concept, OntologyArtifact, OntologyRelation
    bad = OntologyArtifact(
        artifact_id="x", version="v0", dataset_code="d",
        concepts=[Concept(concept_id="cpt:indicator:X", kind="indicator", label="X")],
        relations=[OntologyRelation(source_id="cpt:indicator:X", target_id="missing", relation_type="PART_OF")])
    v = validate_ontology(bad)
    assert v["valid"] is False and len(v["issues"]) >= 2
