"""A scripted stand-in for the LLM so the whole graph runs offline."""
from langchain_core.messages import AIMessage

from demo_data import DEMO_FILE, DEMO_FIXED


class FakeLLM:
    def __init__(self, reviewer_verdict='{"risk": "low", "concerns": []}', extra_edits=None):
        self.reviewer_verdict = reviewer_verdict
        self.extra_edits = extra_edits or []
        self.calls = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        system = messages[0].content
        self.calls.append(system.split("\n")[0])
        already_called_tools = any(getattr(m, "tool_calls", None) for m in messages[1:])
        if "planning lead" in system:
            return AIMessage(content="1. Read library.py\n2. Fix bugs\n3. Run tests")
        if "explorer" in system:
            if not already_called_tools:
                return AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": DEMO_FILE}, "id": "t1"}])
            return AIMessage(content="library.py has two bugs.")
        if "software engineer" in system:
            if not already_called_tools:
                calls = [{"name": "propose_edit", "id": "e1",
                          "args": {"file_path": DEMO_FILE, "new_content": DEMO_FIXED, "rationale": "fix"}}]
                for i, (path, content) in enumerate(self.extra_edits):
                    calls.append({"name": "propose_edit", "id": f"x{i}",
                                  "args": {"file_path": path, "new_content": content, "rationale": "extra"}})
                return AIMessage(content="", tool_calls=calls)
            return AIMessage(content="Fixed both library bugs.")
        if "code reviewer" in system:
            return AIMessage(content=f"<think>hmm</think>{self.reviewer_verdict}")
        raise AssertionError(f"unexpected prompt: {system[:60]}")
