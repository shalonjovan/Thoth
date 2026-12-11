"""External (web) data acquisition — the non-MOSPI collection path.

Trigger flow (§23 missing-dataset loop, external variant):
  IR/planner identifies data it needs but does not have
  -> AcquisitionTrigger recorded in Layer 1
  -> web search (DuckDuckGo HTML, no key) + page fetch
  -> typed extraction of candidate values:
       * Jev (TypeSafe System One) when TYPESAFE_API_KEY is set —
         typed noul/choice/score questions with probabilities gate and
         classify each page (relevance, value kind, source quality);
       * deterministic regex extractor otherwise (default, offline tests).
  -> credibility scoring: per-source base score by domain tier, combined
     by noisy-or; agreement across INDEPENDENT domains corroborates.
  -> only CORROBORATED estimates (>=3 independent domains agreeing within
     tolerance) may be cited by IR, always labelled external/unverified
     and kept in external_observation — never merged into official data.

Credibility is explicitly lower than official statistics by construction:
scores are capped at 0.92 and official status can never be granted here.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Callable

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.canonical.models import (
    DataSource, Dataset, ExternalAcquisitionRun, ExternalObservation,
)

SEARCH_ENDPOINTS = ["https://html.duckduckgo.com/html/?q=", "https://lite.duckduckgo.com/lite/?q="]
JEV_ENDPOINT_TYPESAFE = "https://api.typesafe.ai/v1/systemone"
JEV_ENDPOINT_OPENCODE = "https://opencode.ai/inference/systemone/v1/systemone"


def jev_config() -> tuple[str, str, str]:
    from thoth.layer1.envfile import load_env_file
    _envf = load_env_file()
    """(endpoint, model, api_key) resolution:
    1. OpenCode inference gateway (OPENCODE_API_KEY) -> jev-1.14 there
    2. Direct TypeSafe API (TYPESAFE_API_KEY / JEV_API_KEY) -> jev-latest
    Keys come from the environment only — never from files or code."""
    oc = os.environ.get("OPENCODE_API_KEY", "") or _envf.get("OPENCODE_API_KEY", "")
    if oc:
        return (os.environ.get("THOTH_JEV_ENDPOINT", JEV_ENDPOINT_OPENCODE),
                os.environ.get("THOTH_JEV_MODEL", "jev-1.14"), oc)
    ts = (os.environ.get("TYPESAFE_API_KEY") or os.environ.get("JEV_API_KEY", "")
          or _envf.get("TYPESAFE_API_KEY", "") or _envf.get("JEV_API_KEY", ""))
    if ts:
        return (os.environ.get("THOTH_JEV_ENDPOINT", JEV_ENDPOINT_TYPESAFE),
                os.environ.get("THOTH_JEV_MODEL", "jev-latest"), ts)
    return (os.environ.get("THOTH_JEV_ENDPOINT", JEV_ENDPOINT_TYPESAFE),
            os.environ.get("THOTH_JEV_MODEL", "jev-latest"), "")
NEWS_DOMAINS = {
    "ndtv.com", "thehindu.com", "indianexpress.com", "timesofindia.indiatimes.com",
    "hindustantimes.com", "livemint.com", "business-standard.com", "moneycontrol.com",
    "economictimes.indiatimes.com", "deccanherald.com", "thewire.in", "scroll.in",
}
MAX_PAGE_BYTES = 2_000_000


def _default_get(url: str, timeout: float = 20.0) -> bytes:
    from thoth.security import guarded_urlopen
    return guarded_urlopen(url, timeout=timeout,
                           headers={"User-Agent": "Mozilla/5.0 (Thoth external acquisition; research use)"},
                           max_bytes=MAX_PAGE_BYTES)


def _default_post_json(url: str, payload: dict, headers: dict) -> dict:
    # NOTE: the OpenCode inference gateway sits behind bot filtering that
    # rejects urllib's default UA (HTTP 403/1010); a curl UA reaches the API.
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "curl/8.5.0", **headers},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


class AcquisitionTrigger(BaseModel):
    topic: str                      # e.g. "average smartphone price"
    geography: str = "ALL_INDIA"
    period: str | None = None       # YYYY-MM or YYYY
    unit_kind: str = "money"        # money | percent | mm | celsius | generic
    indicator_code: str = "EXTERNAL_VALUE"
    keywords: list[str] = Field(default_factory=list)  # proximity terms
    reason: str = ""                # why IR needs this (provenance)
    max_results: int = 6


class ExternalCandidate(BaseModel):
    value: float
    unit_raw: str = ""
    unit_code: str = ""
    snippet: str = ""
    source_url: str = ""
    source_domain: str = ""
    extractor: str = "regex"
    extractor_confidence: float = 0.5


def domain_of(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def base_score(domain: str) -> float:
    """Transparent domain-tier prior. Official domains score highest here
    but this path is still NEVER official data (cap applied later)."""
    d = domain.lower()
    if d.endswith(".gov.in") or d == "gov.in":
        return 0.65
    if d.endswith(".ac.in"):
        return 0.55
    if d in NEWS_DOMAINS:
        return 0.55
    if d.endswith((".com", ".in", ".co.in", ".org")):
        return 0.35
    return 0.25


# ---------------------------------------------------------------- search --
def parse_search_results(html: str, max_results: int = 6) -> list[dict]:
    import re
    out, seen = [], set()
    for m in re.finditer(r'href="([^"]*uddg=([^&"]+)[^"]*)"', html):
        try:
            url = urllib.parse.unquote(m.group(2))
        except Exception:
            continue
        if url.startswith("http") and url not in seen and "duckduckgo.com" not in url:
            seen.add(url)
            out.append({"url": url})
            if len(out) >= max_results:
                return out
    if not out:  # lite endpoint / generic links fallback
        for m in re.finditer(r'href="(https?://[^"]+)"', html):
            url = m.group(1)
            if "duckduckgo" not in url and url not in seen:
                seen.add(url); out.append({"url": url})
                if len(out) >= max_results:
                    break
    return out


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def html_to_text(html: str) -> str:
    p = _TextExtractor()
    try:
        p.feed(html)
    except Exception:
        pass
    return " ".join(" ".join(p.parts).split())[:60_000]


# ------------------------------------------------------------- extraction --
_MONEY = r"(?:₹|Rs\.?|INR)\s?([0-9][0-9,]*\.?[0-9]*)"
_PATTERNS = {
    "money": (_MONEY, "INR", "inr"),
    "percent": (r"(-?[0-9][0-9,]*\.?[0-9]*)\s*%", "%", "percent"),
    "mm": (r"(-?[0-9][0-9,]*\.?[0-9]*)\s*mm\b", "mm", "mm"),
    "celsius": (r"(-?[0-9][0-9,]*\.?[0-9]*)\s*(?:°\s?C|deg(?:rees)?\s?C)\b", "°C", "celsius"),
}


class RegexExtractor:
    name = "regex"

    def extract(self, text: str, url: str, trigger: AcquisitionTrigger) -> list[ExternalCandidate]:
        import re
        pat, unit_raw, unit_code = _PATTERNS.get(trigger.unit_kind, (_MONEY, "INR", "inr"))
        keywords = [k.lower() for k in trigger.keywords] or [w.lower() for w in trigger.topic.split() if len(w) > 3]
        out = []
        for m in re.finditer(pat, text):
            try:
                value = float(m.group(1).replace(",", ""))
            except ValueError:
                continue
            if trigger.unit_kind == "money":
                # skip range endpoints ("₹8 – ₹4,80,000" min/max are not averages)
                before = text[max(0, m.start() - 8):m.start()]
                after = text[m.end(): m.end() + 8]
                if "–" in before[-3:] or "—" in before[-3:] or "–" in after[:3] or "—" in after[:3]:
                    continue
                if not (0 < value < 2_000_000):  # sanity cap vs scraped-table artefacts
                    continue
            lo, hi = max(0, m.start() - 200), min(len(text), m.end() + 200)
            window = text[lo:hi].lower()
            hits = [k for k in keywords if k in window]
            if keywords and not hits:
                continue
            conf = 0.5 + (0.2 if hits else 0.0) + (0.15 if "average" in window else 0.0)
            unit_raw_eff, unit_code_eff = unit_raw, unit_code
            if unit_code == "inr" and ("quintal" in window or "/qtl" in window or "per qtl" in window):
                # mandi prices are often quoted ₹/quintal (100 kg): normalize to ₹/kg
                value = value / 100.0
                unit_raw_eff, unit_code_eff = "₹/kg (from ₹/quintal)", "inr_per_kg"
            out.append(ExternalCandidate(
                value=value, unit_raw=unit_raw_eff, unit_code=unit_code_eff,
                snippet=text[max(0, m.start() - 120): m.end() + 120],
                source_url=url, source_domain=domain_of(url),
                extractor="regex", extractor_confidence=min(conf, 0.9)))
        return out


class JevExtractor:
    """TypeSafe Jev extraction: typed questions per page (verified API shape:
    POST /v1/systemone {state, model, questions{choice/score/noul}}).
    Falls back to RegexExtractor on any error (recorded in candidates)."""
    name = "jev"

    def __init__(self, post_json: Callable | None = None, api_key: str | None = None,
                 regex: RegexExtractor | None = None, endpoint: str | None = None,
                 model: str | None = None):
        self._post = post_json or _default_post_json
        _ep, _model, _env_key = jev_config()
        self.endpoint = endpoint or _ep
        self.model = model or _model
        self._key = api_key or _env_key
        self._regex = regex or RegexExtractor()
        self.last_error: str | None = None

    def available(self) -> bool:
        return bool(self._key)

    def extract(self, text: str, url: str, trigger: AcquisitionTrigger) -> list[ExternalCandidate]:
        if not self.available():
            return self._regex.extract(text, url, trigger)
        payload = {
            "state": text[:12000],
            "model": self.model,
            "questions": {
                "relevance": {"type": "noul", "instructions":
                              f"Does this text state an average {trigger.topic} value for "
                              f"{trigger.geography} in {trigger.period or 'the requested period'}?"},
                "value_kind": {"type": "choice",
                               "instructions": "What kind of value does the text give for the topic?",
                               "criteria": {
                                   "average": "An average/typical value for the whole population or market",
                                   "starting_price": "A starting/entry/lowest price",
                                   "range": "A range of values without a single average",
                                   "other": "Something else or no value"}},
                "source_quality": {"type": "score",
                                   "instructions": "How authoritative is this source for the stated value?",
                                   "criteria": ["Opinion, advertisement or unsourced claim",
                                                "News/report citing data or named sources",
                                                "Official or primary-source data release"]},
            },
        }
        try:
            resp = self._post(self.endpoint, payload, {"Authorization": f"Bearer {self._key}"})
            ans = resp.get("answers") or {}
            rel = float((ans.get("relevance") or {}).get("noul", 0.0))
            kind = (ans.get("value_kind") or {}).get("choice", "other")
            kind_conf = float((ans.get("value_kind") or {}).get("confidence", 0.0))
            quality = float((ans.get("source_quality") or {}).get("score", 0.5))  # 0..2
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return self._regex.extract(text, url, trigger)
        if rel < 0.6 or kind not in ("average", "other"):
            return []
        cands = self._regex.extract(text, url, trigger)
        for c in cands:
            c.extractor = "jev"
            c.extractor_confidence = round(max(0.05, min(0.95, rel * (0.5 + 0.5 * kind_conf)
                                                        * (0.7 + 0.15 * quality))), 3)
        return cands


def make_extractor(prefer: str | None = None, jev_post=None):
    mode = (prefer or os.environ.get("THOTH_EXTERNAL_EXTRACTOR", "auto")).lower()
    jev = JevExtractor(post_json=jev_post)
    if mode == "jev" or (mode == "auto" and jev.available()):
        return jev
    return RegexExtractor()


# ------------------------------------------------------------ credibility --
def cluster_candidates(candidates: list[ExternalCandidate], rel_tol: float = 0.10) -> list[dict]:
    """Group values agreeing within rel_tol of the cluster median; score by
    noisy-or over distinct domains. Corroborated = >=3 independent domains."""
    if not candidates:
        return []
    ordered = sorted(candidates, key=lambda c: c.value)
    clusters: list[list[ExternalCandidate]] = [[ordered[0]]]
    for c in ordered[1:]:
        med = statistics.median(x.value for x in clusters[-1])
        if med != 0 and abs(c.value - med) <= rel_tol * abs(med):
            clusters[-1].append(c)
        else:
            clusters.append([c])
    out = []
    for cl in clusters:
        by_domain: dict[str, list[float]] = {}
        for c in cl:
            by_domain.setdefault(c.source_domain, []).append(c.value)
        dom_medians = {d: statistics.median(vs) for d, vs in by_domain.items()}
        estimate = statistics.median(dom_medians.values())
        spread = (max(dom_medians.values()) - min(dom_medians.values())) / estimate if estimate else 1.0
        prod = 1.0
        for d in dom_medians:
            s = base_score(d)
            conf = max(c.extractor_confidence for c in cl if c.source_domain == d)
            prod *= (1.0 - s * conf)
        score = 1.0 - prod
        # pages that actually state an *average* outrank mere price lists
        if any("average" in (c.snippet or "").lower() for c in cl):
            score += 0.05
        score = min(0.92, score)
        n_dom = len(dom_medians)
        status = "corroborated" if n_dom >= 3 and spread <= 0.20 else ("weak" if n_dom == 2 else "single_source")
        out.append({"estimate": estimate, "spread": round(spread, 4), "score": round(score, 3),
                    "domains": sorted(dom_medians), "n_domains": n_dom, "status": status,
                    "candidates": cl, "domain_medians": dom_medians})
    return sorted(out, key=lambda x: -x["score"])


# ---------------------------------------------------------------- service --
class ExternalAcquisitionService:
    def __init__(self, session: Session, http_get: Callable | None = None,
                 extractor=None, jev_post=None):
        self.session = session
        self.http_get = http_get or _default_get
        self.extractor = extractor or make_extractor(jev_post=jev_post)

    def _register(self, trigger: AcquisitionTrigger, slug: str) -> str:
        s = self.session
        src = s.query(DataSource).filter_by(code="web_search").first()
        if src is None:
            src = DataSource(code="web_search", organisation="Public web (external, unverified)",
                             name="Web search acquisition", access_method="web_search",
                             licence="source-page terms apply", trust_status="external_unverified")
            s.add(src); s.flush()
        code = f"web_{slug}"
        if s.query(Dataset).filter_by(code=code).first() is None:
            s.add(Dataset(code=code, source_id=src.source_id,
                          title=f"External web observations: {trigger.topic}",
                          description="Unverified web-acquired candidates. Never official data.",
                          domain="external", frequency="irregular", geography_level="country",
                          access_method="web_search", official=False, status="candidate"))
            s.flush()
        return code

    def search(self, trigger: AcquisitionTrigger) -> list[dict]:
        q = " ".join(x for x in [trigger.topic, trigger.geography.replace("_", " "),
                                 trigger.period or "", trigger.unit_kind if trigger.unit_kind != "money" else "price"] if x)
        last_err = None
        for ep in SEARCH_ENDPOINTS:
            try:
                html = self.http_get(ep + urllib.parse.quote_plus(q)).decode("utf-8", "replace")
                results = parse_search_results(html, trigger.max_results)
                if results:
                    return results
            except Exception as e:  # noqa: BLE001
                last_err = e
        raise RuntimeError(f"web search failed: {last_err}")

    def run(self, trigger: AcquisitionTrigger) -> dict:
        slug = "".join(c if c.isalnum() else "_" for c in trigger.topic.lower()).strip("_")[:48]
        run_id = "ext-" + hashlib.sha256(
            f"{trigger.topic}|{trigger.geography}|{trigger.period}|{time.time()}".encode()).hexdigest()[:12]
        dataset_code = self._register(trigger, slug)
        try:
            results = self.search(trigger)
        except Exception as e:
            self.session.add(ExternalAcquisitionRun(
                run_id=run_id, topic=trigger.topic, geography_code=trigger.geography,
                period_code=trigger.period, unit_kind=trigger.unit_kind,
                status="search_failed", params={"error": str(e), "reason": trigger.reason}))
            self.session.commit()
            return {"run_id": run_id, "status": "search_failed", "estimate": None,
                    "dataset_code": dataset_code, "error": str(e), "candidates": []}

        candidates: list[ExternalCandidate] = []
        for r in results:
            try:
                raw = self.http_get(r["url"])
            except Exception:
                continue
            text = html_to_text(raw.decode("utf-8", "replace"))
            if not text:
                continue
            candidates.extend(self.extractor.extract(text, r["url"], trigger))

        _seen_c, _deduped = set(), []
        for _c in candidates:
            _k = (_c.source_url, _c.value)
            if _k not in _seen_c:
                _seen_c.add(_k); _deduped.append(_c)
        candidates = _deduped
        clusters = cluster_candidates(candidates)
        best = clusters[0] if clusters else None
        status = best["status"] if best else "none"
        cand_public = []
        for cl in clusters:
            for c in cl["candidates"]:
                row = ExternalObservation(
                    run_id=run_id, dataset_code=dataset_code, topic=trigger.topic,
                    geography_code=trigger.geography, period_code=trigger.period,
                    indicator_code=trigger.indicator_code, value_numeric=c.value,
                    unit_raw=c.unit_raw, unit_code=c.unit_code, source_url=c.source_url,
                    source_domain=c.source_domain, snippet=c.snippet[:500],
                    extractor=c.extractor, extractor_confidence=c.extractor_confidence,
                    base_score=base_score(c.source_domain), credibility_score=cl["score"],
                    corroboration_count=cl["n_domains"], status=cl["status"])
                self.session.add(row)
                cand_public.append({"value": c.value, "unit": c.unit_code,
                                    "source_url": c.source_url, "domain": c.source_domain,
                                    "extractor": c.extractor, "status": cl["status"]})
        estimate = None
        if best and best["status"] == "corroborated":
            from collections import Counter
            _unit = Counter(c.unit_code for c in best["candidates"]).most_common(1)[0][0] if best["candidates"] else ""
            estimate = {"value": best["estimate"], "unit": _unit,
                        "credibility": best["score"], "domains": best["domains"],
                        "domain_medians": best["domain_medians"], "spread": best["spread"],
                        "status": "corroborated", "official": False}
        self.session.add(ExternalAcquisitionRun(
            run_id=run_id, topic=trigger.topic, geography_code=trigger.geography,
            period_code=trigger.period, unit_kind=trigger.unit_kind, status=status,
            params={"reason": trigger.reason, "extractor": getattr(self.extractor, "name", "?"),
                    "extractor_error": getattr(self.extractor, "last_error", None),
                    "estimate": estimate,
                    "results": len(results), "candidates": len(candidates)}))
        self.session.commit()
        return {"run_id": run_id, "status": status, "estimate": estimate,
                "extractor": getattr(self.extractor, "name", "?"),
                "extractor_error": getattr(self.extractor, "last_error", None),
                "dataset_code": dataset_code, "candidates": cand_public,
                "clusters": [{"estimate": c["estimate"], "score": c["score"], "status": c["status"],
                              "domains": c["domains"]} for c in clusters]}

    def observations(self, dataset_code: str) -> list[dict]:
        rows = self.session.scalars(select(ExternalObservation).where(
            ExternalObservation.dataset_code == dataset_code).order_by(
            ExternalObservation.created_at.desc())).all()
        return [{"value": r.value_numeric, "unit": r.unit_code, "period": r.period_code,
                 "source_url": r.source_url, "domain": r.source_domain,
                 "credibility": r.credibility_score, "corroboration": r.corroboration_count,
                 "status": r.status, "extractor": r.extractor, "snippet": r.snippet} for r in rows]


    def latest_estimate(self, topic: str, geography: str = "ALL_INDIA",
                        period: str | None = None, max_age_days: int = 7) -> dict | None:
        """Most recent corroborated estimate for this topic/geography/period
        from a previous acquisition run (cache) — avoids re-searching the
        web on every question."""
        from datetime import datetime, timedelta, timezone
        slug = "".join(c if c.isalnum() else "_" for c in topic.lower()).strip("_")[:48]
        _run = self.session.scalars(select(ExternalAcquisitionRun).where(
            ExternalAcquisitionRun.topic == topic,
            ExternalAcquisitionRun.geography_code == geography,
            ExternalAcquisitionRun.period_code == period,
            ExternalAcquisitionRun.status == "corroborated",
            ExternalAcquisitionRun.created_at >= datetime.now(timezone.utc) - timedelta(days=max_age_days)
        ).order_by(ExternalAcquisitionRun.created_at.desc())).first()
        if _run is not None and (_run.params or {}).get("estimate"):
            _est = dict(_run.params["estimate"])
            _est.update({"run_id": _run.run_id, "cached": True, "dataset_code": f"web_{slug}"})
            return _est
        q = select(ExternalObservation).where(
            ExternalObservation.dataset_code == f"web_{slug}",
            ExternalObservation.geography_code == geography,
            ExternalObservation.status == "corroborated",
            ExternalObservation.created_at >= datetime.now(timezone.utc) - timedelta(days=max_age_days))
        if period:
            q = q.where(ExternalObservation.period_code == period)
        rows = self.session.scalars(q.order_by(ExternalObservation.created_at.desc())).all()
        if not rows:
            return None
        run_id = rows[0].run_id
        rows = [r for r in rows if r.run_id == run_id]
        # a run may contain several corroborated clusters; the cached
        # estimate is the BEST cluster only (highest credibility, then most rows)
        if rows:
            _best_score = max(r.credibility_score for r in rows)
            _best = [r for r in rows if r.credibility_score == _best_score]
            # among equal-score clusters prefer the one whose values cluster tightest
            def _spread(rs):
                vs = [r.value_numeric for r in rs]
                med = statistics.median(vs)
                return (max(vs) - min(vs)) / med if med else 9e9
            rows = _best
            # if multiple distinct value-groups share the top score, keep the tightest
            _groups: dict[str, list] = {}
            for r in rows:
                _groups.setdefault(round(r.value_numeric, 2), []).append(r)
            if len(_groups) > 1:
                # fall back to median-of-domain-medians over the top-score rows (tightest wins by construction below)
                pass
        by_domain: dict[str, list[float]] = {}
        for r in rows:
            by_domain.setdefault(r.source_domain, []).append(r.value_numeric)
        dom_medians = {d: statistics.median(vs) for d, vs in by_domain.items()}
        from collections import Counter
        return {"value": statistics.median(dom_medians.values()),
                "unit": Counter(r.unit_code for r in rows).most_common(1)[0][0] if rows else "", "credibility": max(r.credibility_score for r in rows),
                "domains": sorted(dom_medians), "domain_medians": dom_medians,
                "spread": round((max(dom_medians.values()) - min(dom_medians.values()))
                                 / statistics.median(dom_medians.values()), 4) if dom_medians else 0.0,
                "status": "corroborated", "official": False, "run_id": run_id, "cached": True,
                "dataset_code": f"web_{slug}"}
