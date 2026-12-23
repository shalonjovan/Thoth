"""Ingestion service (§10 workflow): snapshot -> parse -> normalise ->
validate -> stage -> approve/publish or quarantine. Idempotent: the same
payload hash for a dataset is a NO_NEW_RELEASE no-op, never a duplicate."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.canonical.models import (
    ClassificationNode, DataSource, Dataset, DatasetRelease, Geography,
    Indicator, IngestionRun, Observation, PublicationState, RawSnapshot,
    ReleaseStatus, TimePeriod, Transformation, Unit,
)
from thoth.canonical.store import release_precedes
from thoth.layer1.validation import validate_records
from thoth.registry.spec import SourceSpec

MEASURE_META = {
    "CPI_INDEX": ("CPI Index", "index_points", 2024, "index"),
    "CPI_INFLATION_YOY": ("CPI Inflation (YoY)", "percent", 2024, "rate"),
    "RAINFALL_MM": ("Rainfall (monthly total)", "mm", None, "rainfall_mm"),
}
UNITS = {
    "index_points": ("Index points", "index_points", "idx"),
    "percent": ("Percent", "percent", "%"),
    "mm": ("Millimetres", "length", "mm"),
}


def _period(period_code: str) -> TimePeriod:
    y, m = int(period_code[:4]), int(period_code[5:7])
    start = date(y, m, 1)
    end = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    from datetime import timedelta
    return TimePeriod(code=period_code, start_date=start, end_date=end - timedelta(days=1),
                      frequency="monthly", label=period_code)


def _release_value_map(session, release_id: str) -> dict:
    """Logical key -> value for every observation in a release."""
    import json as _json

    rows = session.execute(
        select(Observation, Indicator.code, TimePeriod.code)
        .join(Indicator, Observation.indicator_id == Indicator.indicator_id)
        .join(TimePeriod, Observation.period_id == TimePeriod.period_id)
        .where(Observation.release_id == release_id)).all()
    out = {}
    for obs, icode, pcode in rows:
        key = (icode, obs.geography_id, pcode, obs.category_code,
               tuple(sorted((k, _json.dumps(v, sort_keys=True, default=str))
                            for k, v in (obs.dimensions or {}).items())))
        out[key] = obs.value_numeric
    return out


def _values_differ(a: dict, b: dict) -> bool:
    """True when two release snapshots disagree on any overlapping key."""
    for key in a.keys() & b.keys():
        va, vb = a[key], b[key]
        if va is None or vb is None:
            if va is not vb:
                continue
        elif abs(va - vb) > 1e-9:
            return True
    return False


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in s.upper()).strip("_")


class IngestionService:
    def __init__(self, session: Session, raw_dir: str | Path = "data/raw"):
        self.session = session
        self.raw_dir = Path(raw_dir)

    # -- registry helpers ------------------------------------------------
    def register_spec(self, spec: SourceSpec) -> Dataset:
        s = self.session
        src = s.scalar(select(DataSource).where(DataSource.code == spec.source_code))
        if src is None:
            src = DataSource(code=spec.source_code, organisation=spec.organisation,
                             name=spec.source_name, url=spec.url or None,
                             access_method=spec.access_method, licence=spec.licence or None,
                             auth_ref_env=spec.auth_ref_env, trust_status=spec.trust_status)
            s.add(src); s.flush()
        ds = s.scalar(select(Dataset).where(Dataset.code == spec.dataset_code))
        if ds is None:
            ds = Dataset(code=spec.dataset_code, source_id=src.source_id, title=spec.dataset_title,
                         description=spec.description, domain=spec.domain, frequency=spec.frequency,
                         geography_level=spec.geography_level,
                         update_schedule=spec.update_schedule or None,
                         access_method=spec.access_method, spec_version=spec.spec_version,
                         official=spec.official)
            s.add(ds); s.flush()
        for code, (label, dim, sym) in UNITS.items():
            if not s.scalar(select(Unit).where(Unit.code == code)):
                s.add(Unit(code=code, label=label, dimension=dim, symbol=sym))
        # units declared by this spec for its own indicators (new datasets
        # bring their own units — e.g. celsius, inr_per_kg — generically)
        for ucode in (spec.indicator_units or {}).values():
            if not s.scalar(select(Unit).where(Unit.code == ucode)):
                s.add(Unit(code=ucode, label=ucode, dimension=ucode, symbol=ucode))
        s.flush()
        return ds

    def _indicator(self, code: str, spec: SourceSpec | None = None,
                   unit_override: str | None = None, name_override: str | None = None) -> Indicator:
        s = self.session
        ind = s.scalar(select(Indicator).where(Indicator.code == code))
        if ind is None:
            default_unit = unit_override or ((spec.indicator_units or {}).get(code, "index_points") if spec else "index_points")
            if not s.scalar(select(Unit).where(Unit.code == default_unit)):
                s.add(Unit(code=default_unit, label=default_unit, dimension=default_unit, symbol=default_unit))
                s.flush()
            if code in MEASURE_META:
                name, unit, base, mtype = MEASURE_META[code]
                unit = unit_override or unit
            else:
                name, unit, base, mtype = (name_override or code.replace("_", " ").title(),
                                           default_unit, None, "level")
            ind = Indicator(code=code, name=name, unit_code=unit, base_year=base,
                            measurement_type=mtype, source_codes={})
            s.add(ind); s.flush()
        return ind

    def _geography(self, code: str, name: str, level: str) -> Geography:
        s = self.session
        g = s.scalar(select(Geography).where(Geography.code == code))
        if g is None:
            g = Geography(code=code, name=name, level=level,
                          parent_code=None if level == "country" else "ALL_INDIA")
            s.add(g); s.flush()
        return g

    def _period_row(self, code: str) -> TimePeriod:
        s = self.session
        p = s.scalar(select(TimePeriod).where(TimePeriod.code == code))
        if p is None:
            p = _period(code); s.add(p); s.flush()
        return p

    def _class_node(self, rec, system: str = "cpi_item") -> None:
        s = self.session
        code = rec["category_code"]
        if s.scalar(select(ClassificationNode).where(
                ClassificationNode.system == system,
                ClassificationNode.code == code)):
            return
        # Parent = nearest EXISTING ancestor in the CPI code hierarchy.
        # Item codes skip a level (e.g. Rice 01.1.1.1.1.01 has no 01.1.1.1.1
        # node; its parent is Cereals 01.1.1.1) — walk up prefixes until a
        # loaded node matches. Division codes sit under the GEN aggregate.
        if code == "GEN":
            parent = None
        else:
            parent = "GEN"
            parts = code.split(".")
            for i in range(len(parts) - 1, 0, -1):
                cand = ".".join(parts[:i])
                if s.scalar(select(ClassificationNode).where(
                        ClassificationNode.system == system,
                        ClassificationNode.code == cand)):
                    parent = cand
                    break
        s.add(ClassificationNode(system=system, system_version="2024",
                                 code=code, name=rec.get("category_name") or code,
                                 level=rec.get("category_level") or "division",
                                 parent_code=parent))
        s.flush()

    # -- main workflow -----------------------------------------------------
    def run(self, spec: SourceSpec, connector, params: dict | None = None,
            operator: str = "system", publish: bool = True) -> IngestionRun:
        s = self.session
        ds = self.register_spec(spec)
        run = IngestionRun(dataset_code=spec.dataset_code, connector_version=connector.version,
                           params=params or {}, status="RUNNING", operator=operator)
        s.add(run); s.flush()

        result = connector.fetch(spec, params)
        run.errors.extend(result.errors)
        # PARTIAL_LOAD with records publishes what succeeded: the catalogue
        # dedups per logical key across all published releases, so keys in
        # the partial release override and absent slices simply stay absent
        # (queries abstain on them — never fabricated). The run keeps
        # PARTIAL_LOAD status + slice errors for provenance.
        _partial = result.status.value == "PARTIAL_LOAD" and bool(result.records)
        if result.status.value != "SUCCESS" and not _partial:
            run.status = result.status.value
            run.ended_at = datetime.now(timezone.utc)
            s.commit()
            return run

        payload_hash = hashlib.sha256(result.raw_payload).hexdigest()
        run.payload_hash = payload_hash
        expected_srid = f"sha256:{payload_hash[:16]}"
        # Idempotency: identical payload already ingested for this dataset
        existing = s.scalar(select(RawSnapshot).where(RawSnapshot.content_hash == payload_hash))
        already = s.scalar(select(DatasetRelease).where(
            DatasetRelease.dataset_id == ds.dataset_id,
            DatasetRelease.source_release_id == expected_srid))
        if existing is not None and already is not None:
            run.status = "NO_NEW_RELEASE"
            run.fetched = len(result.records)
            run.ended_at = datetime.now(timezone.utc)
            s.commit()
            return run

        # Immutable raw snapshot (§8.7 raw zone)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        loc = self.raw_dir / f"{spec.dataset_code}-{payload_hash[:12]}.json"
        if not loc.exists():
            loc.write_bytes(result.raw_payload)
        snap = existing or RawSnapshot(content_hash=payload_hash, location=str(loc),
                                       format="json", source_url=result.source_url or None)
        if existing is None:
            s.add(snap); s.flush()

        report = validate_records(result.records, spec)
        run.fetched = len(result.records)
        run.accepted = report.accepted
        run.rejected = report.rejected
        run.errors.extend(report.errors[:50])
        if not report.passed:
            run.status = "QUALITY_FAILURE"
            run.ended_at = datetime.now(timezone.utc)
            s.commit()
            return run

        periods = sorted({r["period_code"] for r in result.records})
        # Release-status rule (no hard-coded calendar): the newest month in a
        # release is provisional unless the source/operator marks the whole
        # release final via params["release_status"] == "final". Catalogue
        # derives provisional periods from these flags (reference_period_end).
        _declared = (params or {}).get("release_status")
        rel_status = (ReleaseStatus.final if _declared == "final"
                      else ReleaseStatus.provisional)
        _pub_raw = (params or {}).get("publication_date")
        if isinstance(_pub_raw, date):
            pub_date = _pub_raw
        elif _pub_raw:
            pub_date = date.fromisoformat(str(_pub_raw))
        else:
            pub_date = date.today()
        release = DatasetRelease(
            dataset_id=ds.dataset_id,
            source_release_id=expected_srid,
            publication_date=pub_date,
            reference_period_start=_period(periods[0]).start_date if periods else None,
            reference_period_end=_period(periods[-1]).end_date + __import__("datetime").timedelta(days=0) if periods else None,
            release_status=rel_status,
            raw_snapshot_id=snap.snapshot_id,
            ingestion_run_id=run.run_id,
            state=PublicationState.published if publish else PublicationState.staged)
        s.add(release); s.flush()

        for rec in result.records:
            self._geography(rec["geography_code"], rec.get("geography_name") or rec["geography_code"],
                            rec.get("geography_level") or "state")
            per = self._period_row(rec["period_code"])
            if spec.classification_system and rec.get("category_code"):
                self._class_node(rec, system=spec.classification_system)
            for mcode, value in (rec.get("measures") or {}).items():
                ind = self._indicator(mcode, spec, unit_override=(rec.get('measure_units') or {}).get(mcode), name_override=(rec.get('measure_names') or {}).get(mcode))
                if value is None:
                    continue  # absent stays absent — never written as zero
                s.add(Observation(
                    release_id=release.release_id, indicator_id=ind.indicator_id,
                    geography_id=rec["geography_code"], period_id=per.period_id,
                    category_code=rec.get("category_code"), value_numeric=value,
                    unit_code=ind.unit_code, dimensions=rec.get("dimensions") or {},
                    quality_flags=rec.get("quality_flags") or [],
                    source_record_id=rec.get("source_record_id")))
        s.flush()
        if publish:
            new_values = _release_value_map(s, release.release_id)
            prior_rows = s.execute(
                select(DatasetRelease, IngestionRun.started_at)
                .outerjoin(IngestionRun,
                           DatasetRelease.ingestion_run_id == IngestionRun.run_id)
                .where(
                    DatasetRelease.dataset_id == ds.dataset_id,
                    DatasetRelease.release_id != release.release_id,
                    DatasetRelease.state.in_(
                        [PublicationState.published, PublicationState.approved]),
                )
            ).all()
            releases_by_id = {
                prior.release_id: prior for prior, _ in prior_rows
            }
            releases_by_id[release.release_id] = release
            candidates = []
            for prior, prior_started_at in prior_rows:
                prior_values = _release_value_map(s, prior.release_id)
                if (new_values.keys() & prior_values.keys()
                        and _values_differ(prior_values, new_values)):
                    candidates.append((prior, prior_started_at))
            previous = None
            for candidate, candidate_started_at in candidates:
                if previous is None or release_precedes(
                    candidate,
                    candidate_started_at,
                    previous[0],
                    previous[1],
                    releases_by_id,
                ):
                    previous = (candidate, candidate_started_at)
            if previous is not None:
                release.revision_of = previous[0].release_id
        s.add(Transformation(
            name=f"ingest:{spec.dataset_code}", version=connector.version,
            input_release_ids=[snap.snapshot_id], output_release_id=release.release_id,
            parameters={"params": params or {}, "operator": operator,
                        "source_url": result.source_url, "publish": publish,
                        "complete": result.complete},
            assumptions=(f"{getattr(connector, 'transform_note', '')} "
                         f"sources={getattr(connector, 'source_manifest', None)} "
                          f"raw snapshot sha256:{payload_hash[:16]}; "
                          f"release_status={rel_status.value}; periods {periods[0] if periods else '?'}..{periods[-1] if periods else '?'}; "
                          + (f"PARTIAL LOAD ({result.errors[:2]}); missing slices absent, not interpolated; "
                            if _partial else "")
                         + "no aggregation/interpolation applied")))
        run.status = "PARTIAL_LOAD" if _partial else "SUCCESS"
        run.ended_at = datetime.now(timezone.utc)
        s.commit()
        return run
