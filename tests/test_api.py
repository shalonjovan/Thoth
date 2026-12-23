import os

import pytest
from fastapi.testclient import TestClient

os.environ["THOTH_DATABASE_URL"] = "sqlite:////tmp/opencode/thoth_api_test.db"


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
    assert "Ontology graph" in r.text and "/static/app.js" in r.text
    js = client.get("/static/app.js")
    assert js.status_code == 200 and "answerText" in js.text
    css = client.get("/static/app.css")
    assert css.status_code == 200 and "badge" in css.text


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
    assert "mospi_cpi" in codes and "rbi_economic_indicators" in codes  # candidates evaluated, not hidden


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


def test_ask_returns_safe_ordered_layer_trace(client):
    r = client.post("/ask", json={
        "question": "What was the CPI inflation for All India, Combined sector, in October 2026?"})
    body = r.json()
    trace = body["layer_trace"]
    layers = [event["layer"] for event in trace]
    assert layers[0] == "layer3"
    assert "layer2" in layers and "layer1" in layers and "validation" in layers
    layer1 = [e for e in trace if e["layer"] == "layer1"]
    assert any(e.get("detail", {}).get("dataset") == "mospi_cpi" for e in layer1)
    assert all(e["step"] and e["title"] for e in trace)

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                assert not any(n in key.lower() for n in
                               ("token", "password", "secret", "api_key", "authorization"))
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            lowered = value.lower()
            assert not any(n in lowered for n in
                           ("api_key", "password", "secret", "authorization", "bearer"))

    walk(trace)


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


def test_question_history_api_round_trip(client):
    r = client.post("/ask", json={
        "question": "What was the CPI inflation for All India, Combined sector, in October 2026?"})
    assert r.status_code == 200
    body = r.json()
    qid = body.get("question_id")
    assert qid and qid.startswith("q-")

    listing = client.get("/questions").json()["questions"]
    assert listing and listing[0]["run_id"]
    assert any(row["run_id"] == qid for row in listing)
    row = next(row for row in listing if row["run_id"] == qid)
    assert row["question"] == body["question"]
    assert row["status"] == body["status"]
    assert "evidence_bundle" not in row and "layer_trace" not in row

    detail = client.get(f"/questions/{qid}").json()
    assert detail["question_id"] == qid
    assert detail["answer"] == body["answer"]
    assert detail["status"] == body["status"]
    assert detail["evidence_bundle"] == body["evidence_bundle"]
    assert detail["layer_trace"] == body["layer_trace"]
    assert detail["plan"] == body["plan"]
    assert detail["parsed_query"] == body["parsed_query"]
    assert detail["created_at"]

    missing = client.get("/questions/q-nope")
    assert missing.status_code == 404 and "error" in missing.json()

    page = client.get("/history")
    assert page.status_code == 200 and "/static/app.js" in page.text


def test_question_history_honours_token_guard(client, monkeypatch):
    monkeypatch.setenv("THOTH_API_TOKEN", "history-secret")
    assert client.get("/questions").status_code == 401
    ok = client.get("/questions", headers={"X-Thoth-Token": "history-secret"})
    assert ok.status_code == 200
    assert client.get("/history").status_code == 200


def test_agent_workflow_api_selects_latest_and_requested_runs(client):
    r1 = client.post("/ask", json={
        "question": "What was the CPI inflation for All India, Combined sector, in October 2026?"})
    assert r1.status_code == 200
    first = r1.json()
    r2 = client.post("/ask", json={"question": "Inflation rate of India in 2025"})
    assert r2.status_code == 200
    second = r2.json()

    latest = client.get("/agent-workflow")
    assert latest.status_code == 200
    body = latest.json()
    assert set(body) == {"topology", "run", "semantic"}
    assert set(body["topology"]) == {"layer3", "layer2"}
    assert body["run"]["run_id"] == second["question_id"]
    assert body["run"]["question"] == "Inflation rate of India in 2025"
    assert body["semantic"]["nodes"]["graph"]["output"]["version"]

    earlier = client.get("/agent-workflow", params={"run_id": first["question_id"]})
    assert earlier.status_code == 200
    earlier_body = earlier.json()
    assert earlier_body["run"]["run_id"] == first["question_id"]
    assert earlier_body["run"]["question"] == first["question"]
    assert earlier_body["run"]["nodes"]["tools"]["output"]["status"] == "ANSWERED"

    missing = client.get("/agent-workflow", params={"run_id": "q-does-not-exist"})
    assert missing.status_code == 404 and "error" in missing.json()


def test_agent_workflow_api_exposes_agent_outputs_and_page(client):
    from tests.test_agent import FakeClient, Q
    from thoth.api.app import get_factory
    from thoth.layer3.answer import ask

    s = get_factory()()
    try:
        result = ask(s, Q, {"agent": True, "_agent_client": FakeClient(),
                            "agent_engine": "custom"})
    finally:
        s.close()
    assert result["status"] == "ANSWERED"
    run_id = result["question_id"]

    resp = client.get("/agent-workflow", params={"run_id": run_id})
    assert resp.status_code == 200
    body = resp.json()
    run = body["run"]
    assert run["engine"] == "agent"
    assert run["path"] == ["understand", "tools", "answer", "validate",
                           "evaluate", "accept"]
    assert run["nodes"]["understand"]["output"]["source"] == "llm"
    assert run["nodes"]["answer"]["output"]["text"] == result["answer"]
    assert run["nodes"]["accept"]["output"]["final_answer"] == result["answer"]
    assert "_agent_client" not in resp.text

    page = client.get("/agents")
    assert page.status_code == 200
    assert "/static/app.js" in page.text


def test_agent_workflow_token_guard(client, monkeypatch):
    monkeypatch.setenv("THOTH_API_TOKEN", "workflow-secret")
    assert client.get("/agent-workflow").status_code == 401
    ok = client.get("/agent-workflow", headers={"X-Thoth-Token": "workflow-secret"})
    assert ok.status_code == 200
    assert client.get("/agents").status_code == 200


def test_jobs_api_and_worker(client, monkeypatch):
    import time
    from thoth import jobs as jobs_mod
    # synchronous execution path (worker thread also runs; run_pending_once is idempotent-safe)
    enq = client.post("/jobs", json={"kind": "semantic",
                                     "params": {"dataset_code": "imd_rainfall_tn_monthly",
                                                "mode": "incremental", "engine": "rules"}})
    assert enq.status_code == 202, enq.text
    jid = enq.json()["job_id"]
    deadline = time.time() + 120
    while time.time() < deadline:
        j = client.get(f"/jobs/{jid}").json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(1)
    assert j["status"] == "done", j
    assert j["result"]["graph_version"]
    bad = client.post("/jobs", json={"kind": "nope", "params": {}})
    assert bad.status_code == 400


def test_job_failure_and_stale_reclaim(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from thoth.canonical.models import Job
    from thoth.jobs import enqueue, reclaim_stale, run_pending_once
    factory = client.app.state.__dict__.get("factory") if hasattr(client.app, "state") else None
    from thoth.api.app import get_factory
    factory = get_factory()
    # failed job records error
    j = enqueue(factory, "ingest", {"dataset_code": "no_such_dataset"})
    out = run_pending_once(factory)
    assert out is not None
    rec = None
    from thoth.jobs import get_job
    rec = get_job(factory, j["job_id"])
    assert rec["status"] == "failed" and "unknown dataset" in (rec["error"] or "")
    # stale running job reclaimed to queued
    s = factory()
    stale = Job(kind="semantic", params={}, status="running",
                started_at=datetime.now(timezone.utc) - timedelta(hours=2))
    s.add(stale); s.commit()
    sid = stale.job_id
    s.close()
    assert reclaim_stale(factory) >= 1
    from thoth.jobs import get_job as _gj
    assert _gj(factory, sid)["status"] == "queued"
