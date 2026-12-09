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
