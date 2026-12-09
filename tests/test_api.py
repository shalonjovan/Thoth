import os

import pytest
from fastapi.testclient import TestClient

os.environ["THOTH_DATABASE_URL"] = "sqlite:////tmp/opencode/thoth_api_test.db"


@pytest.fixture(scope="module")
def client():
    import pathlib
    pathlib.Path("/tmp/opencode/thoth_api_test.db").unlink(missing_ok=True)
    from thoth.api.app import app
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_catalogue_and_benchmark_via_api(client):
    cat = client.get("/catalogue").json()["datasets"]
    codes = {c["dataset_code"] for c in cat}
    assert "mospi_cpi" in codes
    r = client.post("/ask", json={"question": "What was the CPI inflation for All India, Combined sector, in October 2026?"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ANSWERED" and "6.09" in body["answer"]
    assert body["evidence_bundle"]["observations"]


def test_graph_latest(client):
    r = client.get("/graph/latest")
    assert r.status_code == 200
    body = r.json()
    assert body["version"].startswith("kg-")
    assert any(n["node_id"] == "cpt:indicator:CPI_INDEX" for n in body["nodes"])


def test_ingest_idempotent_via_api(client):
    r = client.post("/ingest/mospi_cpi", json={"live": False})
    assert r.status_code == 200
    assert r.json()["status"] in ("NO_NEW_RELEASE", "SUCCESS")


def test_ui_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Thoth" in r.text
    assert "Ontology graph" in r.text and "answerText" in r.text


def test_separate_graph_endpoints(client):
    ont = client.get("/ontology-graph").json()
    assert ont["available"] and ont["stats"]["edges"] > 0
    assert all(e["relation_type"] in ("PART_OF", "MEASURED_BY", "MEASURED_FOR", "MEASURED_IN", "HAS_UNIT")
               for e in ont["edges"])
    cau = client.get("/causal-graph").json()
    assert cau["stats"]["edges"] >= 0
    assert all(e["relation_type"] in ("CORRELATED_WITH", "PREDICTS", "INFLUENCES", "CAUSES")
               for e in cau["edges"])
    uni = client.get("/unified-graph").json()
    assert uni["stats"]["nodes"] >= ont["stats"]["nodes"]
    assert uni["stats"]["edges"] >= ont["stats"]["edges"] + cau["stats"]["edges"] - 0  # unified ⊇ both (merged)


def test_ask_returns_text_plus_separate_evidence(client):
    r = client.post("/ask", json={"question": "Inflation rate of India in 2025"})
    body = r.json()
    assert body["status"] == "ANSWERED"
    assert isinstance(body["answer"], str) and len(body["answer"]) > 20
    ev = body["evidence_bundle"]
    assert "query_summary" in ev and "query_sql_like" in ev
    assert "mospi_cpi" in ev["query_summary"]
