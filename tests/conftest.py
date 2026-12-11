import os

import pytest
from fastapi.testclient import TestClient

os.environ["THOTH_DATABASE_URL"] = "sqlite:////tmp/opencode/thoth_api_test.db"
os.environ.setdefault("THOTH_BOOTSTRAP_MODE", "fixture")  # tests seed from recorded fixture


@pytest.fixture(scope="session")
def client():
    import pathlib
    pathlib.Path("/tmp/opencode/thoth_api_test.db").unlink(missing_ok=True)
    from thoth.api.app import app
    with TestClient(app) as c:
        yield c
