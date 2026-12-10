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
    assert all(e["relation_type"] in ("PART_OF", "MEASURED_BY", "MEASURED_FOR", "MEASURED_IN", "HAS_UNIT", "ATTRIBUTE_OF", "SEMANTIC_FK")
               for e in ont["edges"])
    cau = client.get("/causal-graph").json()
    assert cau["stats"]["edges"] >= 0
    assert all(e["relation_type"] in ("CORRELATED_WITH", "PREDICTS", "INFLUENCES", "CAUSES")
               for e in cau["edges"])
    uni = client.get("/unified-graph").json()
    assert uni["stats"]["nodes"] >= ont["stats"]["nodes"]
    assert uni["stats"]["edges"] >= ont["stats"]["edges"] + cau["stats"]["edges"] - 0  # unified ⊇ both (merged)


def test_discover_and_refresh_endpoints(client):
    r = client.get("/discover", params={"q": "inflation prices"})
    assert r.status_code == 200
    assert r.json()["datasets"][0]["dataset_code"] == "mospi_cpi"
    r2 = client.get("/refresh-status")
    codes = {d["dataset"] for d in r2.json()["datasets"]}
    assert "mospi_cpi" in codes and "rbi_dbie_macro" in codes  # candidates evaluated, not hidden


def test_releases_and_approval(client):
    rels = client.get("/releases", params={"dataset_code": "mospi_cpi"}).json()["releases"]
    assert rels
    rid = rels[0]["release_id"]
    r = client.post(f"/approve/{rid}", json={"decision": "approved", "reviewer": "tester"})
    assert r.status_code == 200 and r.json()["state"] == "published"
    bad = client.post("/approve/nope", json={"decision": "approved"})
    assert bad.status_code == 404


def test_token_guard_when_configured(client, monkeypatch):
    monkeypatch.setenv("THOTH_API_TOKEN", "s3cret-test")
    r = client.post("/ingest/mospi_cpi", json={"live": False})
    assert r.status_code == 401
    r2 = client.post("/ingest/mospi_cpi", json={"live": False},
                     headers={"X-Thoth-Token": "s3cret-test"})
    assert r2.status_code == 200


def test_acquire_endpoint_with_fake_transport(client, monkeypatch):
    from tests.test_external import PAGES, SEARCH_HTML

    def fake_get(url, timeout=20.0):
        if "duckduckgo" in url:
            return SEARCH_HTML.encode()
        return PAGES[url].encode()

    monkeypatch.setattr("thoth.layer1.external._default_get", fake_get)
    r = client.post("/acquire", json={"topic": "average smartphone price",
                                      "geography": "ALL_INDIA", "period": "2025",
                                      "unit_kind": "money",
                                      "keywords": ["smartphone", "average", "price"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "corroborated", body
    assert body["estimate"]["official"] is False
    obs = client.get(f"/external/{body['dataset_code']}").json()["observations"]
    assert obs and all(o["status"] in ("corroborated", "single_source") for o in obs)


def test_ask_returns_text_plus_separate_evidence(client):
    r = client.post("/ask", json={"question": "Inflation rate of India in 2025"})
    body = r.json()
    assert body["status"] == "ANSWERED"
    assert isinstance(body["answer"], str) and len(body["answer"]) > 20
    ev = body["evidence_bundle"]
    assert "query_summary" in ev and "query_sql_like" in ev
    assert "mospi_cpi" in ev["query_summary"]


def test_config_validation():
    import pytest as _pt
    from thoth.config import Settings
    with _pt.raises(ValueError):
        Settings(agent_engine="bogus")
    with _pt.raises(ValueError):
        Settings(rate_limit_per_minute=0)
    ok = Settings(database_url="sqlite://", agent_engine="custom")
    assert ok.agent_engine == "custom"
    assert "tok" not in repr(Settings(auth_token="tok-secret-value"))


def test_ready_endpoint(client):
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["checks"]["database"] == "ok"
    live = client.get("/health/live")
    assert live.status_code == 200 and live.json()["status"] == "ok"
