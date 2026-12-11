"""HTTP client for the running NVIDIA Auto Ontology stack (Component A).

Verified live against the local deployment (frontend gateway :3000):
  POST /api/auth/sign-in/email   (cookie auth, admin from env / AO .env)
  GET  /api/datasources/dbs      (catalogued databases + ids)
  POST /api/model/export         {databases:[id], format:"auto_ontology"} -> YAML
  GET  /api/semantic-compilation/status

Credentials are read from the process env (AUTO_ONTOLOGY_ADMIN_*) or,
for local co-located deployments, from the Auto Ontology .env file path
(THOTH_AUTO_ONTOLOGY_ENV_FILE). Values are never logged or persisted.
"""
from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import pathlib
import urllib.request

import yaml


class AutoOntologyUnavailable(RuntimeError):
    pass


def _read_env_file(path: pathlib.Path) -> dict[str, str]:
    out = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


class AutoOntologyClient:
    def __init__(self, base_url: str | None = None, opener=None):
        self.base_url = (base_url or os.environ.get(
            "THOTH_AUTO_ONTOLOGY_URL", "http://localhost:3000")).rstrip("/")
        env_file = pathlib.Path(os.environ.get(
            "THOTH_AUTO_ONTOLOGY_ENV_FILE",
            str(pathlib.Path.home() / "coding/projects/ontology/auto-ontology/.env")))
        file_env = _read_env_file(env_file) if env_file.exists() else {}
        self._email = os.environ.get("AUTO_ONTOLOGY_ADMIN_EMAIL") or file_env.get("AUTO_ONTOLOGY_ADMIN_EMAIL", "")
        self._password = os.environ.get("AUTO_ONTOLOGY_ADMIN_PASSWORD") or file_env.get("AUTO_ONTOLOGY_ADMIN_PASSWORD", "")
        if opener is not None:
            self._opener = opener
        else:
            jar = http.cookiejar.CookieJar()
            self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        self._logged_in = False

    def _login(self):
        if self._logged_in:
            return
        if not self._email or not self._password:
            raise AutoOntologyUnavailable(
                "Auto Ontology admin credentials not configured "
                "(set AUTO_ONTOLOGY_ADMIN_EMAIL/PASSWORD or THOTH_AUTO_ONTOLOGY_ENV_FILE)")
        req = urllib.request.Request(
            f"{self.base_url}/api/auth/sign-in/email",
            data=json.dumps({"email": self._email, "password": self._password}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with self._opener.open(req, timeout=30) as r:
                body = json.load(r)
        except Exception as e:
            raise AutoOntologyUnavailable(f"Auto Ontology sign-in failed: {e}") from e
        if not body.get("user"):
            raise AutoOntologyUnavailable("Auto Ontology sign-in returned no user")
        self._logged_in = True

    def _get_json(self, path: str, timeout: float = 60) -> dict:
        self._login()
        req = urllib.request.Request(f"{self.base_url}{path}", headers={"Accept": "application/json"})
        try:
            with self._opener.open(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            raise AutoOntologyUnavailable(f"GET {path} failed: {e}") from e

    def list_databases(self) -> list[dict]:
        data = self._get_json("/api/datasources/dbs")
        return data.get("data") or []

    def find_database(self, name: str) -> dict | None:
        for db in self.list_databases():
            if db.get("name") == name:
                return db
        return None

    def semantic_status(self) -> dict:
        return self._get_json("/api/semantic-compilation/status")

    def trigger_compilation(self) -> dict:
        """Ask the ingestion service to run semantic compilation now (202).
        The frontend gateway does not proxy this POST (404 verified live);
        the backend port (:3001) accepts it. Fall back to the backend
        base (same host, port 3001) when the gateway returns 404."""
        bases = [self.base_url]
        try:
            from urllib.parse import urlparse, urlunparse
            u = urlparse(self.base_url)
            if u.port != 3001:
                bases.append(urlunparse(u._replace(netloc=f"{u.hostname}:3001")))
        except Exception:
            pass
        last_err = None
        for base in bases:
            req = urllib.request.Request(
                f"{base}/api/semantic-compilation/trigger",
                data=b"", headers={"Content-Type": "application/json"}, method="POST")
            try:
                opener = self._opener if base == self.base_url else urllib.request.build_opener()
                with opener.open(req, timeout=60) as r:
                    return json.loads(r.read().decode("utf-8"))
            except Exception as e:
                last_err = e
                continue
        raise AutoOntologyUnavailable(f"compilation trigger failed: {last_err}") from last_err

    def reset_compilation(self, database_name: str | None = None) -> dict:
        """Delete + rebuild the semantic layer (destructive to embeddings;
        operator-invoked only). POST /api/semantic-compilation/reset."""
        self._login()
        url = f"{self.base_url}/api/semantic-compilation/reset"
        if database_name:
            url += f"?database_name={database_name}"
        req = urllib.request.Request(url, data=b"", headers={"Content-Type": "application/json"},
                                     method="POST")
        try:
            with self._opener.open(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            raise AutoOntologyUnavailable(f"compilation reset failed: {e}") from e

    def wait_until_calculated(self, timeout_s: float = 900.0, poll_s: float = 10.0) -> dict:
        """Poll status until calculated and not running (or timeout)."""
        import time
        deadline = time.time() + timeout_s
        status = self.semantic_status()
        while time.time() < deadline:
            if status.get("calculated") and not status.get("running"):
                return status
            time.sleep(poll_s)
            status = self.semantic_status()
        raise AutoOntologyUnavailable(
            f"semantic compilation not calculated within {timeout_s:.0f}s (last status: {status})")

    def export_model(self, database_id: str) -> tuple[dict, str]:
        """Returns (parsed_yaml_document, sha256_of_raw_export)."""
        self._login()
        req = urllib.request.Request(
            f"{self.base_url}/api/model/export",
            data=json.dumps({"databases": [database_id], "format": "auto_ontology"}).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/x-yaml"},
            method="POST")
        try:
            with self._opener.open(req, timeout=600) as r:
                raw = r.read()
        except Exception as e:
            raise AutoOntologyUnavailable(f"model export failed: {e}") from e
        digest = hashlib.sha256(raw).hexdigest()
        try:
            doc = yaml.safe_load(raw)
        except Exception as e:
            raise AutoOntologyUnavailable(f"model export YAML unparsable: {e}") from e
        return doc, digest
