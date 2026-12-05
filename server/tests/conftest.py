"""Every test runs the API in mock mode (no GPU) with its own empty session folder."""

import pytest
from fastapi.testclient import TestClient

import settings


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    def make(mock_kind="good", rate_limit=1000):
        import app as server

        monkeypatch.setattr(settings, "MODEL_MODE", "mock")
        monkeypatch.setattr(settings, "MOCK_KIND", mock_kind)
        monkeypatch.setattr(settings, "SESSION_DIR", tmp_path / "sessions")
        monkeypatch.setattr(server, "LIMIT", server.RateLimit(rate_limit))
        return TestClient(server.app)
    return make


@pytest.fixture
def evaluated(monkeypatch):
    """The evaluated version (CHORDLOGIC_V2=0): the rules as they were before 2026-12-05."""
    monkeypatch.setattr(settings, "V2", False)


@pytest.fixture
def client(make_client):
    with make_client() as c:
        yield c


def ask(client, prompt, session_id=None, **fields):
    body = {"user_prompt": prompt, **fields}
    if session_id:
        body["session_id"] = session_id
    r = client.post("/api/generate", json=body)
    assert r.status_code == 200, r.text
    return r.json()
