"""End-to-end graph runs with a fake LLM, the local test runner and stubbed GitHub."""
import shutil
import subprocess
import sys
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import github_ops
from demo_data import DEMO_BUGGY, DEMO_FILE
from config import Settings
from graph import SAMPLE_WORKSPACE, build_graph
from tests.fakes import FakeLLM

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"


def _settings(tmp_path, **kw):
    s = Settings(sandbox="local", runs_dir=tmp_path, reviewer_use_llm=True, github_token="tok",
                 confirm_before_pr=False)
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def _run(graph, first, answers=()):
    config = {"configurable": {"thread_id": uuid.uuid4().hex}}
    arg, interrupts, answers = first, [], list(answers)
    while True:
        out = graph.invoke(arg, config)
        if "__interrupt__" not in out:
            return graph.get_state(config).values, interrupts
        payload = out["__interrupt__"][0].value
        interrupts.append(payload)
        arg = Command(resume=answers.pop(0)(payload))


def test_low_risk_fix_is_auto_approved_without_interrupt(tmp_path):
    llm = FakeLLM()
    graph = build_graph(InMemorySaver(), _settings(tmp_path), llm_factory=lambda **kw: llm)
    final, interrupts = _run(graph, {"objective": "fix library", "test_command": PYTEST})
    assert interrupts == []
    assert final["last_test_passed"] is True
    assert final["applied_diffs"][0]["approved_by"] == "reviewer agent (auto)"
    assert final["review_log"][0]["decision"] == "auto-approved"
    # sample workspace itself is untouched
    assert (SAMPLE_WORKSPACE / DEMO_FILE).read_text() == DEMO_BUGGY


def test_force_human_review_pauses_even_for_low_risk(tmp_path):
    llm = FakeLLM()
    graph = build_graph(InMemorySaver(), _settings(tmp_path, force_human_review=True),
                        llm_factory=lambda **kw: llm)
    approve_all = lambda p: {"decisions": {d["diff_id"]: {"action": "approve"} for d in p["diffs"]}}
    final, interrupts = _run(graph, {"objective": "fix library", "test_command": PYTEST}, [approve_all])
    assert len(interrupts) == 1 and interrupts[0]["forced"] is True
    assert interrupts[0]["diffs"][0]["review"]["risk"] == "low"
    assert final["last_test_passed"] and final["applied_diffs"][0]["approved_by"] == "human"


def test_risky_diff_goes_to_human_and_low_one_is_auto_approved(tmp_path):
    llm = FakeLLM(extra_edits=[("config/settings.py", "API_KEY = 'sk-123'\n")])
    graph = build_graph(InMemorySaver(), _settings(tmp_path), llm_factory=lambda **kw: llm)
    reject = lambda p: {"decisions": {d["diff_id"]: {"action": "reject", "reason": "no secrets"} for d in p["diffs"]}}
    final, interrupts = _run(graph, {"objective": "fix library", "test_command": PYTEST}, [reject])
    assert [d["file_path"] for d in interrupts[0]["diffs"]] == ["config/settings.py"]
    assert [a["file_path"] for a in interrupts[0]["auto_approved"]] == [DEMO_FILE]
    assert [d["file_path"] for d in final["applied_diffs"]] == [DEMO_FILE]
    assert final["last_test_passed"]


def _fake_issue_repo(tmp_path):
    origin = tmp_path / "origin"
    shutil.copytree(SAMPLE_WORKSPACE, origin, ignore=shutil.ignore_patterns("__pycache__"))
    for cmd in (["init", "-q", "-b", "main"], ["add", "."],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *cmd], cwd=origin, check=True)
    return origin


def test_issue_mode_ingests_and_opens_pr(tmp_path, monkeypatch):
    origin = _fake_issue_repo(tmp_path)
    issue = {"owner": "acme", "repo": "shop", "number": 12, "full_name": "acme/shop", "url": "https://x",
             "title": "Loan limit off by one", "body": "members can borrow 4 books", "labels": ["bug"], "comments": [],
             "default_branch": "main", "clone_url": str(origin)}
    monkeypatch.setattr(github_ops, "fetch_issue", lambda url, token="": issue)
    opened = {}

    def fake_open(state, token, draft=True):
        opened.update(state=state, draft=draft, body=github_ops.render_pr_body(state))
        return "https://github.com/acme/shop/pull/99"

    monkeypatch.setattr(github_ops, "open_pull_request", fake_open)
    llm = FakeLLM()
    graph = build_graph(InMemorySaver(), _settings(tmp_path / "runs", confirm_before_pr=True),
                        llm_factory=lambda **kw: llm)
    final, interrupts = _run(
        graph, {"issue_url": "https://github.com/acme/shop/issues/12", "test_command": PYTEST},
        [lambda p: {"action": "open"}],
    )
    assert interrupts[0]["type"] == "pr_confirm" and interrupts[0]["title"].startswith("Fix #12")
    assert final["pr_url"].endswith("/pull/99")
    assert final["branch"].startswith("agent/issue-12-")
    assert "<issue>" in final["objective"]
    assert opened["draft"] is True and "Fixes #12" in opened["body"]


def test_open_pull_request_commits_and_pushes(tmp_path, monkeypatch):
    """Exercise the real git half of open_pull_request against a local bare remote."""
    origin = _fake_issue_repo(tmp_path)
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(origin), str(bare)], check=True)
    issue = {"owner": "acme", "repo": "shop", "number": 5, "full_name": "acme/shop", "title": "Bug",
             "default_branch": "main", "clone_url": str(bare)}
    root, branch = github_ops.clone_repo(issue, tmp_path / "runs")
    (root / DEMO_FILE).write_text("# fixed\n")

    class Perms: push = True
    class Repo:
        permissions = Perms()
        clone_url = str(bare)
        def create_pull(self, **kw):
            Repo.kw = kw
            return type("PR", (), {"html_url": "https://github.com/acme/shop/pull/1"})()
    class Client:
        def get_repo(self, name): return Repo()

    monkeypatch.setattr(github_ops, "_client", lambda token: Client())
    # dummy token: the auth header is ignored by a local file remote
    url = github_ops.open_pull_request(
        {"issue": issue, "workspace_path": str(root), "branch": branch,
         "applied_diffs": [{"file_path": DEMO_FILE}], "test_results": [{}], "plan": ""},
        token="dummy", draft=True)
    assert url.endswith("/pull/1") and Repo.kw["head"] == branch and Repo.kw["draft"] is True
    log = subprocess.run(["git", "log", "--oneline", branch], cwd=bare, capture_output=True, text=True).stdout
    assert "Fix #5: Bug" in log


def test_default_factory_builds_gemini(monkeypatch, tmp_path):
    from graph import default_llm_factory

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    wrapper = default_llm_factory(_settings(tmp_path, provider="gemini", model="gemini-3.5-flash",
                                            thinking_level="low", fallback_model="gemini-3.6-flash"))()
    assert type(wrapper).__name__ == "ResilientLLM"
    assert wrapper.models == ["gemini-3.5-flash", "gemini-3.6-flash"]
    llm = wrapper._runnable("gemini-3.5-flash")
    assert type(llm).__name__ == "ChatGoogleGenerativeAI"
    assert llm.model.endswith("gemini-3.5-flash") and llm.thinking_level == "low"


def test_default_factory_builds_claude_with_key_from_settings(tmp_path):
    from graph import default_llm_factory

    wrapper = default_llm_factory(_settings(tmp_path, provider="anthropic", api_key="sk-ant-test"))()
    assert wrapper.models == ["claude-opus-5-5"]
    llm = wrapper._runnable("claude-opus-5-5")
    assert type(llm).__name__ == "ChatAnthropic"
    assert llm.anthropic_api_key.get_secret_value() == "sk-ant-test"
    payload = llm._get_request_payload([("user", "hi")])
    assert payload["max_tokens"] > 0 and "temperature" not in payload  # current Claude models reject sampling params


def test_default_factory_builds_openai_compatible(tmp_path):
    from graph import default_llm_factory

    settings = _settings(tmp_path, provider="openai-compatible", api_key="k", model="llama-4",
                         base_url="http://localhost:11434/v1")
    llm = default_llm_factory(settings)()._runnable("llama-4")
    assert type(llm).__name__ == "ChatOpenAI"
    assert llm.model_name == "llama-4" and llm.openai_api_base == "http://localhost:11434/v1"


def test_default_factory_refuses_missing_key(tmp_path):
    import pytest

    from graph import default_llm_factory

    with pytest.raises(RuntimeError, match="No API key for OpenAI"):
        default_llm_factory(_settings(tmp_path, provider="openai", model="some-model"))()
