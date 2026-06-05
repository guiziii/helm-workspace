"""The scheduler dispatches task_type='workflow' to the orchestrator."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


def test_dispatch_workflow_calls_orchestrator(monkeypatch):
    import src.task_scheduler as ts

    fake = AsyncMock(return_value=("run1", "sess1"))

    class _Orch:
        start_run = fake

    monkeypatch.setattr(ts, "_get_workflow_orchestrator", lambda: _Orch(), raising=False)

    task = SimpleNamespace(task_type="workflow", workflow_id="wf42", owner="alice")
    asyncio.run(ts.run_workflow_task(task))   # thin helper added in Step 3

    fake.assert_awaited_once()
    args, kwargs = fake.call_args
    assert "wf42" in args or kwargs.get("workflow_id") == "wf42"
