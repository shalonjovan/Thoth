"""Security: SSRF guard, token middleware, rate limiting, headers."""
import ipaddress

import pytest

from thoth.security import SSRFBlocked, validate_public_url


def test_ssrf_blocks_private_and_loopback():
    resolver = lambda host: ["127.0.0.1"]  # noqa: E731
    with pytest.raises(SSRFBlocked):
        validate_public_url("http://evil.example.com/x", resolver=resolver)


@pytest.mark.parametrize("ip", ["10.0.0.5", "172.16.0.1", "192.168.1.1", "169.254.1.1", "::1", "0.0.0.0"])
def test_ssrf_blocks_all_non_global(ip):
    assert not ipaddress.ip_address(ip).is_global
    with pytest.raises(SSRFBlocked):
        validate_public_url("https://example.com/x", resolver=lambda h: [ip])


def test_ssrf_allows_public():
    ips = validate_public_url("https://example.com/x", resolver=lambda h: ["93.184.216.34"])
    assert ips == ["93.184.216.34"]


def test_ssrf_blocks_weird_schemes():
    with pytest.raises(SSRFBlocked):
        validate_public_url("file:///etc/passwd", resolver=lambda h: ["93.184.216.34"])
    with pytest.raises(SSRFBlocked):
        validate_public_url("gopher://example.com/x", resolver=lambda h: ["93.184.216.34"])


def test_token_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("THOTH_API_TOKEN", "secret-token")
    # public paths still open
    assert client.get("/health/live").status_code == 200
    # catalogue now requires the token
    assert client.get("/catalogue").status_code == 401
    ok = client.get("/catalogue", headers={"X-Thoth-Token": "secret-token"})
    assert ok.status_code == 200
    wrong = client.get("/catalogue", headers={"X-Thoth-Token": "nope"})
    assert wrong.status_code == 401


def test_security_headers_present(client):
    r = client.get("/health/live")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"


def test_rate_limit_trips(client, monkeypatch):
    monkeypatch.setenv("THOTH_RATE_LIMIT_PER_MINUTE", "3")
    monkeypatch.delenv("THOTH_API_TOKEN", raising=False)
    codes = [client.get("/discover").status_code for _ in range(5)]
    assert 429 in codes


def test_public_demo_allows_reads_and_ask_but_protects_admin_writes(client, monkeypatch):
    monkeypatch.setenv("THOTH_API_TOKEN", "secret-token")
    monkeypatch.setenv("THOTH_PUBLIC_DEMO", "1")
    for path in ("/catalogue", "/ontology-graph", "/causal-graph",
                 "/unified-graph", "/questions", "/agent-workflow"):
        assert client.get(path).status_code == 200, path
    ask_resp = client.post("/ask", json={
        "question": "What was the CPI index for All India, Combined sector, in October 2026?",
        "context": {"agent": False},
    })
    assert ask_resp.status_code == 200
    for admin_path in ("/ingest/mospi_cpi", "/refresh/mospi_cpi", "/acquire",
                       "/semantic/run", "/jobs", "/approve/fake-release"):
        assert client.post(admin_path, json={}).status_code == 401, admin_path
    assert client.get("/jobs").status_code == 401
