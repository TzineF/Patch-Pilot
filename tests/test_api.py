"""API tests: real graph + FakeLLM + local test runner, driven over HTTP."""
import sys
import time

import pytest
from fastapi.testclient import TestClient

import api
from demo_data import DEMO_FILE
from graph import build_graph
from tests.fakes import FakeLLM

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"


@pytest.fixture
def client(tmp_path, monkeypatch):
    def factory(checkpointer, settings):
        settings.sandbox = "local"
        settings.runs_dir = tmp_path
        llm = FakeLLM(extra_edits=[("config/settings.py", "API_KEY = 'sk-123'\n")])
        return build_graph(checkpointer, settings, llm_factory=lambda **kw: llm)

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    api.RUNS.clear()
    return TestClient(api.create_app(graph_factory=factory))


def wait(client, run_id, until, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/runs/{run_id}").json()
        if body["status"] in until:
            return body
        time.sleep(0.1)
    raise AssertionError(f"run stuck in {body['status']}")


def test_config_hides_secrets(client):
    body = client.get("/api/config").json()
    assert set(body["keys"]) == {"LLM_API_KEY", "E2B_API_KEY", "GITHUB_TOKEN"}
    assert all(isinstance(v, bool) for v in body["keys"].values())
    assert "test-key" not in str(body)
    providers = {p["id"]: p for p in body["providers"]}
    assert set(providers) == {"gemini", "anthropic", "openai", "openai-compatible"}
    assert providers["gemini"]["has_key"] is True and providers["anthropic"]["has_key"] is False
    assert providers["anthropic"]["default_model"] == "claude-opus-5-5"


def test_run_without_a_key_for_the_provider_is_refused(client):
    r = client.post("/api/runs", json={"provider": "anthropic"})
    assert r.status_code == 422 and "No API key for Anthropic Claude" in r.json()["detail"]


def test_typed_api_key_is_never_returned(client):
    r = client.post("/api/runs", json={"provider": "anthropic", "api_key": "sk-ant-secret-123",
                                       "test_command": PYTEST})
    assert r.status_code == 201
    run_id = r.json()["id"]
    assert "sk-ant-secret-123" not in r.text
    assert "sk-ant-secret-123" not in client.get(f"/api/runs/{run_id}").text
    assert client.get(f"/api/runs/{run_id}").json()["settings"]["provider"] == "anthropic"


def test_bad_issue_url_rejected(client):
    r = client.post("/api/runs", json={"issue_url": "https://example.com/nope"})
    assert r.status_code == 422


def test_demo_run_pauses_for_risky_diff_then_finishes(client):
    run = client.post("/api/runs", json={"test_command": PYTEST}).json()
    paused = wait(client, run["id"], {"paused", "error", "done", "failed"})
    assert paused["status"] == "paused", paused.get("error")
    assert paused["pending"]["type"] == "diff_review"
    assert [d["file_path"] for d in paused["pending"]["diffs"]] == ["config/settings.py"]
    assert paused["pending"]["diffs"][0]["review"]["risk"] == "high"
    assert {r["decision"] for r in paused["review_log"]} == {"auto-approved", "sent to human"}
    assert "github_token" not in paused["settings"]

    # resuming without every decision is refused
    assert client.post(f"/api/runs/{run['id']}/resume", json={"decisions": {}}).status_code == 422

    diff_id = paused["pending"]["diffs"][0]["diff_id"]
    r = client.post(f"/api/runs/{run['id']}/resume",
                    json={"decisions": {diff_id: {"action": "reject", "reason": "no secrets"}}})
    assert r.status_code == 200
    done = wait(client, run["id"], {"done", "failed", "error"})
    assert done["status"] == "done"
    assert [d["file_path"] for d in done["applied_diffs"]] == [DEMO_FILE]
    assert done["test_results"][-1]["passed"] is True
    assert "tester" in done["completed_nodes"]
    assert client.get("/api/runs").json()[0]["id"] == run["id"]
    # resuming a finished run is a conflict
    assert client.post(f"/api/runs/{run['id']}/resume", json={"pr_action": "open"}).status_code == 409
