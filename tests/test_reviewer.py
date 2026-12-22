from demo_data import DEMO_BUGGY, DEMO_FILE, DEMO_FIXED
from graph import SAMPLE_WORKSPACE
from reviewer import decide, parse_llm_review, review_diffs, score_diff
from tests.fakes import FakeLLM
from tools import Workspace

ws = Workspace(SAMPLE_WORKSPACE)


def test_small_covered_fix_is_low_risk():
    d = ws.build_file_diff(DEMO_FILE, DEMO_FIXED, "fix", 0)
    assert score_diff(d, ws)["risk"] == "low"


def test_config_with_secret_is_high_risk():
    d = ws.build_file_diff("config/settings.py", "API_KEY = 'sk-123'\n", "x", 0)
    s = score_diff(d, ws)
    assert s["risk"] == "high"
    assert "configuration file" in s["signals"] and "hard-coded secret" in s["signals"]


def test_editing_tests_is_flagged():
    d = ws.build_file_diff("tests/test_library.py", "def test_x():\n    assert True\n", "x", 0)
    s = score_diff(d, ws)
    assert "edits a test file" in s["signals"] and s["risk"] != "low"


def test_whole_file_deletion_is_high():
    d = ws.build_file_diff(DEMO_FILE, "", "delete", 0)
    assert score_diff(d, ws)["risk"] == "high"


def test_llm_can_raise_but_not_lower():
    d = ws.build_file_diff(DEMO_FILE, DEMO_FIXED, "fix", 0)
    raised = review_diffs([d], ws, "obj", FakeLLM('{"risk": "high", "concerns": ["scope creep"]}'))[0]["review"]
    assert raised["risk"] == "high" and "scope creep" in raised["concerns"]
    risky = ws.build_file_diff("config/settings.py", "API_KEY = 'sk-123'\n", "x", 0)
    kept = review_diffs([risky], ws, "obj", FakeLLM('{"risk": "low", "concerns": []}'))[0]["review"]
    assert kept["risk"] == "high"


def test_unparseable_llm_keeps_rule_score():
    assert parse_llm_review("I think it's fine") is None
    assert parse_llm_review('<think>x</think>{"risk":"medium","concerns":["a"]}') == {"risk": "medium", "concerns": ["a"]}


def test_decide_policies():
    low = {"diff_id": "1", "file_path": "a.py", "unified_diff": "+x", "review": {"risk": "low"}}
    med = {"diff_id": "2", "file_path": "b.py", "unified_diff": "+y", "review": {"risk": "medium"}}
    assert decide([low, med], force_human_review=False, auto_approve_max_risk="low") == ([low], [med])
    assert decide([low, med], force_human_review=False, auto_approve_max_risk="medium") == ([low, med], [])
    assert decide([low, med], force_human_review=True, auto_approve_max_risk="medium") == ([], [low, med])
    assert decide([low, med], force_human_review=False, auto_approve_max_risk="none") == ([], [low, med])


class _GeminiStyleLLM:
    """Gemini replies with a list of content parts, often with a fenced JSON block."""
    def invoke(self, messages):
        from langchain_core.messages import AIMessage
        return AIMessage(content=[
            {"type": "thinking", "thinking": "looking at the diff"},
            {"type": "text", "text": '```json\n{"risk": "medium", "concerns": ["edge case"]}\n```'},
        ])


def test_gemini_list_content_is_parsed():
    d = ws.build_file_diff(DEMO_FILE, DEMO_FIXED, "fix", 0)
    review = review_diffs([d], ws, "obj", _GeminiStyleLLM())[0]["review"]
    assert review["risk"] == "medium" and review["concerns"] == ["edge case"]


def test_sample_workspace_matches_demo_data():
    assert (ws.root / DEMO_FILE).read_text() == DEMO_BUGGY
