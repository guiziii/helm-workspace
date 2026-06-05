"""Orchestrator tests: persistence + engine wiring with fakes (no DB/network)."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


def test_start_run_creates_run_and_returns_ids(monkeypatch):
    import services.workflows.orchestrator as orch

    created = {}

    class _Wf(SimpleNamespace): pass
    wf = _Wf(id="wf1", name="Smoke", goal="g", model="m", endpoint_url="u", temperature=0.3,
             max_tokens=10, toolsets=[], output_target="session", input_schema=[])
    step = SimpleNamespace(position=0, step_type="agent", name="s", action=None,
                           action_args={}, instruction="hi", toolsets=None,
                           max_rounds=None, on_result="continue", condition=None)

    # fake DB
    class _Q:
        def __init__(self, rows): self.rows = rows
        def filter_by(self, **k): return self
        def all(self): return self.rows
        def first(self): return self.rows[0] if self.rows else None
    class _Sess:
        def query(self, m):
            return _Q([wf]) if m.__name__ == "Workflow" else _Q([step])
        def add(self, o): created["run"] = o
        def flush(self): pass
        def commit(self): pass
    import contextlib
    @contextlib.contextmanager
    def _db(): yield _Sess()
    monkeypatch.setattr(orch, "get_db_session", _db)
    monkeypatch.setattr(orch, "Workflow", type("Workflow", (), {}))
    monkeypatch.setattr(orch, "WorkflowStep", type("WorkflowStep", (), {}))
    monkeypatch.setattr(orch, "WorkflowRun", lambda **k: SimpleNamespace(**k))
    monkeypatch.setattr(orch, "_create_session", lambda owner, name: "sess-1")

    # fake engine returns succeeded
    fake_result = SimpleNamespace(status="succeeded", step_results=[], error="", final_output="done")
    async def _fake_run(self, workflow, steps, inputs, owner): return fake_result
    monkeypatch.setattr(orch.WorkflowEngine, "run", _fake_run)

    o = orch.WorkflowOrchestrator()

    async def _go():
        rid, sid = await o.start_run("wf1", {"x": 1}, "alice")
        if o._background_tasks:
            await asyncio.gather(*o._background_tasks)   # drain the bg run
        return rid, sid

    run_id, session_id = asyncio.run(_go())

    assert session_id == "sess-1"
    assert run_id
