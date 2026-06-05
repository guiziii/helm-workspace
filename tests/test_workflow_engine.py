"""Unit tests for WorkflowEngine using injected fakes — no DB, no network."""
import asyncio
from types import SimpleNamespace

import pytest

from services.workflows.engine import WorkflowEngine, StepResult


def _wf(goal="do the thing"):
    return SimpleNamespace(
        goal=goal, model="m", endpoint_url="http://x", temperature=0.3,
        max_tokens=1024, toolsets=[],
    )


def _step(position, step_type, **kw):
    base = dict(
        position=position, step_type=step_type, name=f"s{position}",
        action=None, action_args={}, instruction="", toolsets=None,
        max_rounds=None, on_result="continue", condition=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _run(engine, workflow, steps, inputs=None):
    return asyncio.run(engine.run(workflow, steps, inputs or {}, owner="alice"))


def test_runs_fixed_then_agent_and_threads_output():
    seen = {}

    async def run_fixed(action, owner, args, ctx):
        seen["fixed_args"] = args
        return ("FETCHED", True)

    async def run_agent(messages, workflow, step, ctx):
        seen["agent_prev"] = ctx["previous_output"]
        return "SUMMARY"

    engine = WorkflowEngine(run_fixed=run_fixed, run_agent=run_agent)
    steps = [
        _step(0, "fixed", action="fetch", action_args={"q": "{{inputs.topic}}"}),
        _step(1, "agent", instruction="summarize {{previous_output}}"),
    ]
    result = _run(engine, _wf(), steps, {"topic": "rust"})

    assert result.status == "succeeded"
    assert seen["fixed_args"] == {"q": "rust"}        # template rendered
    assert seen["agent_prev"] == "FETCHED"            # output threaded forward
    assert [r.output for r in result.step_results] == ["FETCHED", "SUMMARY"]


def test_stop_condition_ends_run_successfully():
    async def run_fixed(action, owner, args, ctx):
        return ("", True)

    async def run_agent(messages, workflow, step, ctx):
        raise AssertionError("agent step should not run after stop")

    engine = WorkflowEngine(run_fixed=run_fixed, run_agent=run_agent)
    steps = [
        _step(0, "fixed", action="fetch", on_result="stop", condition="output_empty"),
        _step(1, "agent", instruction="should be skipped"),
    ]
    result = _run(engine, _wf(), steps)

    assert result.status == "succeeded"
    assert len(result.step_results) == 1


def test_skip_next_jumps_one_step():
    calls = []

    async def run_fixed(action, owner, args, ctx):
        calls.append(action)
        return ("HAS error", True)

    engine = WorkflowEngine(run_fixed=run_fixed, run_agent=None)
    steps = [
        _step(0, "fixed", action="a", on_result="skip_next", condition="output_contains:error"),
        _step(1, "fixed", action="b"),   # skipped
        _step(2, "fixed", action="c"),   # runs
    ]
    result = _run(engine, _wf(), steps)

    assert calls == ["a", "c"]
    assert result.status == "succeeded"


def test_fixed_action_failure_marks_run_failed():
    async def run_fixed(action, owner, args, ctx):
        return ("boom", False)

    engine = WorkflowEngine(run_fixed=run_fixed, run_agent=None)
    steps = [_step(0, "fixed", action="a")]
    result = _run(engine, _wf(), steps)

    assert result.status == "failed"
    assert result.step_results[0].status == "failed"
    assert result.error


def test_agent_exception_marks_run_failed_and_keeps_prior_results():
    async def run_fixed(action, owner, args, ctx):
        return ("OK", True)

    async def run_agent(messages, workflow, step, ctx):
        raise RuntimeError("model down")

    engine = WorkflowEngine(run_fixed=run_fixed, run_agent=run_agent)
    steps = [_step(0, "fixed", action="a"), _step(1, "agent", instruction="x")]
    result = _run(engine, _wf(), steps)

    assert result.status == "failed"
    assert result.step_results[0].output == "OK"   # partial progress preserved
    assert "model down" in result.error
