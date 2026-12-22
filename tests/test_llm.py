import pytest

from llm import ResilientLLM, is_transient


class FakeServerError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"{code} {msg}")
        self.code = code


class Model:
    def __init__(self, name, failures, log):
        self.name, self.failures, self.log = name, list(failures), log

    def bind_tools(self, tools, **kw):
        self.log.append(("bind", self.name, len(tools)))
        return self

    def invoke(self, messages, **kw):
        self.log.append(("call", self.name))
        if self.failures:
            raise self.failures.pop(0)
        return f"ok from {self.name}"


def make_factory(plan, log):
    models = {}

    def make(name):
        models.setdefault(name, Model(name, plan.get(name, []), log))
        return models[name]

    return make


def test_transient_detection():
    assert is_transient(FakeServerError(503, "UNAVAILABLE"))
    assert is_transient(FakeServerError(429, "RESOURCE_EXHAUSTED"))
    assert is_transient(RuntimeError("This model is currently experiencing high demand"))
    wrapped = RuntimeError("wrapper")
    wrapped.__cause__ = FakeServerError(503, "x")
    assert is_transient(wrapped)
    assert not is_transient(FakeServerError(400, "INVALID_ARGUMENT"))
    assert not is_transient(KeyError("GEMINI_API_KEY"))


def test_retries_503_then_succeeds():
    log, waits = [], []
    llm = ResilientLLM(make_factory({"m": [FakeServerError(503, "UNAVAILABLE")] * 2}, log), ["m"],
                       attempts=4, sleep=waits.append, notify=lambda m: None)
    assert llm.bind_tools([1, 2]).invoke(["hi"]) == "ok from m"
    assert len(waits) == 2 and waits[1] > waits[0]
    assert [e for e in log if e[0] == "bind"] == [("bind", "m", 2)]  # bound once, reused


def test_falls_back_after_attempts_exhausted():
    log, notes = [], []
    llm = ResilientLLM(make_factory({"main": [FakeServerError(503, "x")] * 3}, log), ["main", "backup"],
                       attempts=3, sleep=lambda s: None, notify=notes.append)
    assert llm.invoke(["hi"]) == "ok from backup"
    assert any("fallback" in n for n in notes)


def test_non_transient_raises_immediately():
    log = []
    llm = ResilientLLM(make_factory({"m": [FakeServerError(400, "bad request")]}, log), ["m"],
                       attempts=5, sleep=lambda s: pytest.fail("should not wait"), notify=lambda m: None)
    with pytest.raises(FakeServerError):
        llm.invoke(["hi"])


def test_gives_up_with_clear_message():
    llm = ResilientLLM(make_factory({"m": [FakeServerError(503, "x")] * 9}, []), ["m", ""],
                       attempts=2, sleep=lambda s: None, notify=lambda m: None)
    with pytest.raises(RuntimeError, match="overloaded"):
        llm.invoke(["hi"])


def test_notify_hook_routes_messages():
    import llm as llm_module

    got = []
    token = llm_module.notify_hook.set(got.append)
    try:
        llm_module.default_notify("busy")
    finally:
        llm_module.notify_hook.reset(token)
    assert got == ["busy"]
