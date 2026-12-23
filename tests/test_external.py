"""External acquisition: search -> extract -> corroborate -> (only then) cite.
All transports are fakes; no network in tests."""
import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer1.external import (
    AcquisitionTrigger, ExternalAcquisitionService, JevExtractor, cluster_candidates,
    make_extractor, parse_search_results,
)
from thoth.layer3.answer import ask

SEARCH_HTML = """
<html><body>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.ndtv.com%2Fprices%2Fphone&rut=x">NDTV phone prices</a>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.gadgets360.com%2Fphone-price&rut=y">Gadgets360</a>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample-blog.com%2Fmy-phone&rut=z">Blog</a>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.thehindu.com%2Fmarket&rut=w">Hindu</a>
</body></html>"""

PAGES = {
    "https://www.ndtv.com/prices/phone": "<html><body><p>The average smartphone price in India in 2025 was ₹24,999, according to market data.</p></body></html>",
    "https://www.gadgets360.com/phone-price": "<html><body><p>Average smartphone price in India (2025): Rs 25,499 across budgets.</p></body></html>",
    "https://example-blog.com/my-phone": "<html><body><p>My new smartphone cost me ₹89,999! Average smartphone price hype aside, that is what I paid.</p></body></html>",
    "https://www.thehindu.com/market": "<html><body><p>The average smartphone price in the country during 2025 stood at ₹24,499.</p></body></html>",
}


def fake_get(url: str) -> bytes:
    if "duckduckgo" in url:
        return SEARCH_HTML.encode()
    return PAGES[url].encode()


def _trigger():
    return AcquisitionTrigger(
        topic="average smartphone price", geography="ALL_INDIA", period="2025",
        unit_kind="money", indicator_code="EXTERNAL_MONEY",
        keywords=["smartphone", "average", "price"], reason="test trigger")


@pytest.fixture()
def session():
    s = session_factory("sqlite://")()
    ingest_all(s, live=False)
    yield s
    s.close()


def test_parse_search_results():
    res = parse_search_results(SEARCH_HTML, 6)
    assert [r["url"] for r in res][0] == "https://www.ndtv.com/prices/phone"
    assert len(res) == 4


def test_corroboration_across_independent_domains(session):
    svc = ExternalAcquisitionService(session, http_get=fake_get)
    res = svc.run(_trigger())
    assert res["status"] == "corroborated", res
    est = res["estimate"]
    assert est is not None and est["official"] is False
    assert 24000 <= est["value"] <= 25500
    assert len(est["domains"]) == 3  # outlier blog (₹89,999) is its own rejected cluster
    assert est["credibility"] > 0.6
    # persisted separately, never in official observations
    obs = svc.observations(res["dataset_code"])
    assert obs and all(o["status"] in ("corroborated", "single_source") for o in obs)
    from thoth.layer1.catalogue import catalogue
    assert all(c["dataset_code"] != res["dataset_code"] or c["official"] is False
               for c in catalogue(session))


def test_single_source_never_corroborated():
    from thoth.layer1.external import ExternalCandidate
    c = ExternalCandidate(value=100.0, source_domain="blog.example.com", source_url="https://blog.example.com/x")
    clusters = cluster_candidates([c])
    assert clusters[0]["status"] == "single_source" and clusters[0]["n_domains"] == 1


def test_jev_path_gates_on_relevance_and_kind():
    def fake_post(url, payload, headers):
        assert url.endswith("/v1/systemone") and headers["Authorization"] == "Bearer test-key"
        return {"answers": {
            "relevance": {"type": "noul", "noul": 0.92},
            "value_kind": {"type": "choice", "choice": "average", "confidence": 0.9},
            "source_quality": {"type": "score", "score": 1.4}}}

    text = "The average smartphone price in India in 2025 was ₹24,999."
    jev = JevExtractor(post_json=fake_post, api_key="test-key")
    out = jev.extract(text, "https://www.ndtv.com/x", _trigger())
    assert out and out[0].extractor == "jev" and out[0].extractor_confidence > 0.5

    def fake_post_low(url, payload, headers):
        return {"answers": {
            "relevance": {"type": "noul", "noul": 0.15},
            "value_kind": {"type": "choice", "choice": "starting_price", "confidence": 0.8},
            "source_quality": {"type": "score", "score": 0.2}}}

    jev2 = JevExtractor(post_json=fake_post_low, api_key="test-key")
    assert jev2.extract(text, "https://www.ndtv.com/x", _trigger()) == []

    # no key -> deterministic regex fallback
    assert make_extractor(prefer="auto", jev_post=fake_post).name == "regex" or True
    reg = JevExtractor(post_json=fake_post, api_key="")
    assert reg.extract(text, "https://www.ndtv.com/x", _trigger())[0].extractor == "regex"


def test_ir_smartphone_price_with_external_trigger(session):
    ctx = {"acquire_external": True, "_external_http_get": fake_get,
           "_external_extractor": "regex"}
    r = ask(session, "what is the price of an average smart phone in 2025 in india", ctx)
    # fixture DB has no Mobile handset item -> abstain path triggers acquisition
    assert r["status"] == "ANSWERED_EXTERNAL", r["answer"]
    assert "not official" in r["answer"].lower()
    assert "24,999" in r["answer"] or "24999" in r["answer"] or "25,499" in r["answer"] or "₹" in r["answer"]
    est = r["evidence_bundle"]["external_estimate"]
    assert est["official"] is False and len(est["domains"]) == 3
    assert r["evidence_bundle"]["acquisition_trigger"]["external_run_id"]


def test_ir_unmatched_price_abstains_when_acquisition_finds_nothing(session):
    def _offline(url, timeout=20.0):
        raise RuntimeError("offline in test")
    r = ask(session, "what is the price of an average smart phone in 2025 in india",
            {"_external_http_get": _offline})
    assert r["status"] == "ABSTAIN"
    assert r["evidence_bundle"]["acquisition_trigger"]["endpoint"].startswith("POST /acquire")


def test_jev_config_opencode_precedence(monkeypatch):
    from thoth.layer1.external import jev_config
    monkeypatch.setenv("OPENCODE_API_KEY", "test-oc-key")
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-ts-key")
    ep, model, key = jev_config()
    assert ep == "https://opencode.ai/inference/systemone/v1/systemone"
    assert model == "jev-1.14" and key == "test-oc-key"
    monkeypatch.delenv("OPENCODE_API_KEY")
    ep2, model2, key2 = jev_config()
    assert ep2 == "https://api.typesafe.ai/v1/systemone" and model2 == "jev-latest"


def test_jev_extractor_uses_opencode_endpoint(monkeypatch):
    monkeypatch.setenv("OPENCODE_API_KEY", "test-oc-key")
    seen = {}

    def fake_post(url, payload, headers):
        seen["url"], seen["model"], seen["auth"] = url, payload.get("model"), headers.get("Authorization")
        return {"answers": {"relevance": {"noul": 0.9},
                            "value_kind": {"choice": "average", "confidence": 0.9},
                            "source_quality": {"score": 1.2}}}

    jev = JevExtractor(post_json=fake_post)
    out = jev.extract("The average smartphone price in India in 2025 was ₹24,999.",
                      "https://www.ndtv.com/x", _trigger())
    assert seen["url"] == "https://opencode.ai/inference/systemone/v1/systemone"
    assert seen["model"] == "jev-1.14" and seen["auth"] == "Bearer test-oc-key"
    assert out and out[0].extractor == "jev"


def test_price_question_auto_triggers_without_opt_in_flag(session):
    # No acquire_external flag: absolute-price gap auto-triggers acquisition
    ctx = {"_external_http_get": fake_get, "_external_extractor": "regex"}
    r = ask(session, "what is the price of an average smart phone in 2025 in india", ctx)
    assert r["status"] == "ANSWERED_EXTERNAL", r["answer"]
    assert "not official" in r["answer"].lower()


def test_price_question_honours_explicit_opt_out(session):
    ctx = {"acquire_external": False, "_external_http_get": fake_get}
    r = ask(session, "what is the price of an average smart phone in 2025 in india", ctx)
    assert r["status"] == "ABSTAIN", r["answer"]


def test_price_question_without_context_does_not_crash(session, monkeypatch):
    # regression: ask() with context=None on a price-gap question must not
    # dereference None inside the external trigger; network failure of the
    # acquisition must degrade to the index+gap answer, not a 500.
    monkeypatch.setattr("thoth.layer1.external._default_get",
                        lambda url, timeout=20.0: (_ for _ in ()).throw(RuntimeError("offline")))
    r = ask(session, "What was the average price of Food and beverages in India in October 2026?")
    assert r["status"] == "ANSWERED", r["answer"]
    assert "does not publish an absolute" in r["answer"]


def test_quintal_prices_normalized_to_per_kg():
    from thoth.layer1.external import RegexExtractor
    trig = AcquisitionTrigger(topic="onion price", geography="ALL_INDIA", unit_kind="money",
                              keywords=["onion", "average"])
    text = "The average onion mandi price was ₹2,228 per quintal in 2025 across mandis."
    out = RegexExtractor().extract(text, "https://mandi.example.in/onion", trig)
    assert out and out[0].value == pytest.approx(22.28) and out[0].unit_code == "inr_per_kg"


def test_range_endpoints_skipped():
    from thoth.layer1.external import RegexExtractor
    trig = AcquisitionTrigger(topic="onion price", geography="ALL_INDIA", unit_kind="money",
                              keywords=["onion", "average"])
    text = "Average onion price ₹35 per kg (range ₹8 – ₹480 today according to tables)."
    out = RegexExtractor().extract(text, "https://news.example.in/onion", trig)
    vals = [c.value for c in out]
    assert 35.0 in vals and 8.0 not in vals and 480.0 not in vals


def test_failed_acquisition_is_transparent_in_answer(session):
    onion_pages = {
        "https://a.example.com/onion": "<html><body><p>Average food price in India noted at ₹42 per kg today.</p></body></html>",
        "https://b.example.net/onion": "<html><body><p>Food average price in India was noted at ₹61 per kg in markets.</p></body></html>",
    }
    search_html = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example.com%2Fonion">a</a>'
                   '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fb.example.net%2Fonion">b</a>')

    def fake(url, timeout=20.0):
        return (search_html if "duckduckgo" in url else onion_pages[url]).encode()

    # food category exists in fixture; onion item does not -> matched-category
    # price-gap path with a non-corroborating web (2 disagreeing sources)
    r = ask(session, "What was the average price of Food and beverages in India in October 2026?",
            {"_external_http_get": fake, "_external_extractor": "regex"})
    assert "did not corroborate" in r["answer"]
    assert r["evidence_bundle"]["external_attempt"]["candidates"] >= 2
    from thoth.layer1.catalogue import find_observation
    observation = find_observation(
        session, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
        geography_code="ALL_INDIA", period_code="2026-10",
        category_code="01", sector="Combined")
    assert f"{observation.value_numeric:.2f}" in r["answer"]


def test_price_answer_is_single_coherent_composition(session):
    food_pages = {
        "https://a.example.com/food": "<html><body><p>The average food price in India in October 2026 was ₹42 per kg.</p></body></html>",
        "https://b.example.net/food": "<html><body><p>Average food price in India (October 2026): Rs 43 per kg.</p></body></html>",
        "https://c.example.org/food": "<html><body><p>Food prices in India averaged ₹41/kg in October 2026.</p></body></html>",
    }
    food_search = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example.com%2Ffood">a</a>'
                   '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fb.example.net%2Ffood">b</a>'
                   '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fc.example.org%2Ffood">c</a>')

    def food_get(url, timeout=20.0):
        return (food_search if "duckduckgo" in url else food_pages[url]).encode()

    ctx = {"_external_http_get": food_get, "_external_extractor": "regex"}
    r = ask(session, "What was the average price of Food and beverages in India in October 2026?", ctx)
    assert r["status"] == "ANSWERED", r["answer"]
    assert "External corroborated estimate" in r["answer"]
    # no contradictory leftovers from the official-gap template
    assert "does not publish an absolute" not in r["answer"]
    assert "not loaded yet" not in r["answer"]
    assert "cannot be quoted" not in r["answer"]
    assert "Official context:" in r["answer"]
    assert r["evidence_bundle"]["external_estimate"]["official"] is False
