import os

import pytest
from fastapi.testclient import TestClient

os.environ["THOTH_DATABASE_URL"] = "sqlite:////tmp/opencode/thoth_api_test.db"


@pytest.fixture(scope="session")
def client():
    import pathlib
    pathlib.Path("/tmp/opencode/thoth_api_test.db").unlink(missing_ok=True)
    # seed test DB explicitly: recorded MoSPI fixture payload (connector
    # fixture mode) + recorded real IMD TN aggregation + demo graph build
    from thoth.canonical.store import session_factory as _sf
    from thoth.layer1.cli import ingest_all as _ingest
    from thoth.layer2.graph.build import build_graph as _build_graph
    from tests.support.recorded_data import seed_recorded_tn_imd
    _s = _sf()()
    try:
        _ingest(_s, live=False)
        seed_recorded_tn_imd(_s)
        _build_graph(_s)
    finally:
        _s.close()
    from thoth.api.app import app
    with TestClient(app) as c:
        yield c
