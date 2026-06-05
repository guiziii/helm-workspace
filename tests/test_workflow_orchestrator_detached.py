"""Regression: orchestrator must hand the engine detached-safe snapshots.

Reproduces the DetachedInstanceError 500 seen when a workflow with steps was
run: the orchestrator used to pass live ORM instances to the engine, which
read their attributes after the DB session had closed. Uses a real (temp)
SQLite DB so the ORM detachment actually happens — the fake-DB unit test can't
catch this. Skips cleanly when SQLAlchemy is stubbed.
"""
import asyncio
import importlib
import os

import pytest

pytest.importorskip("sqlalchemy")


@pytest.fixture
def real_db(monkeypatch, tmp_path):
    db_file = tmp_path / "wf.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    import core.database as db
    importlib.reload(db)
    db.init_db()
    import services.workflows.orchestrator as orch
    importlib.reload(orch)   # rebind to the reloaded core.database
    yield db, orch
    # Restore the default engine so we don't pollute later tests.
    monkeypatch.undo()
    importlib.reload(db)


def test_start_run_with_steps_does_not_detach(real_db, monkeypatch):
    db, orch = real_db

    wid = "wftest123456"
    S = db.SessionLocal()
    S.add(db.Workflow(
        id=wid, owner="alice", name="WF", goal="g",
        model="m", endpoint_url="http://x/v1/chat/completions",
        temperature=0.3, max_tokens=10, toolsets=[], skills=[],
        input_schema=[], output_target="session", status="active",
    ))
    S.add(db.WorkflowStep(
        id="step0", workflow_id=wid, position=0, step_type="agent",
        name="say", instruction="hi {{inputs.x}}", action=None, action_args={},
        toolsets=None, max_rounds=2, on_result="continue", condition=None,
    ))
    S.commit()
    S.close()

    # No session stack, no network: create a real session row (so the
    # WorkflowRun.session_id FK is satisfied, as it is in the live app) and
    # stub the agent runner.
    def _mk_session(owner, name):
        s = db.SessionLocal()
        s.add(db.Session(id="sess-1", name=name, endpoint_url="", model="", owner=owner))
        s.commit()
        s.close()
        return "sess-1"
    monkeypatch.setattr(orch, "_create_session", _mk_session)

    def _fake_make_run_agent(session_id):
        async def _run(messages, workflow, step, ctx):
            # Touch attributes the way the real runner does — must not detach.
            return f"ran {step.name} on {workflow.model}"
        return _run
    monkeypatch.setattr(orch, "_make_run_agent", _fake_make_run_agent)

    o = orch.WorkflowOrchestrator()

    async def _go():
        rid, sid = await o.start_run(wid, {"x": "yo"}, "alice")
        if o._background_tasks:
            await asyncio.gather(*o._background_tasks)   # let the run finish
        return rid, sid

    run_id, session_id = asyncio.run(_go())

    assert session_id == "sess-1"
    S = db.SessionLocal()
    run = S.query(db.WorkflowRun).filter_by(id=run_id).first()
    assert run is not None
    assert run.status == "succeeded"
    assert len(run.step_results) == 1
    assert run.step_results[0]["output"] == "ran say on m"
    S.close()
