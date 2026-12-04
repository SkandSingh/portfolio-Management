from fastapi.testclient import TestClient

from portfolioguard.api import create_app
from portfolioguard.replay import replay


def test_read_only_snapshot(tmp_path):
    path = tmp_path / "snapshot.sqlite"
    api = TestClient(create_app(path))
    assert api.get("/run").status_code == 503
    replay(path, 42)
    assert api.get("/run").json()["committed_breaches"] == 0
    assert len(api.get("/clients").json()) == 50
    assert len(api.get("/clients/PG-01/history").json()) == 504
    assert len(api.get("/clients/PG-01/journal", params={"status": "accepted"}).json()) == 24
    assert len(api.get("/commentary").json()) == 24
    assert api.get("/clients/unknown").status_code == 404
    assert api.post("/run").status_code == 405
