"""Wire WorkflowEngine to real persistence + the agent loop.

start_run(): load definition, create a WorkflowRun + chat session, build the
real run_fixed/run_agent callables, drive the engine, persist results.
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from core.database import get_db_session, Workflow, WorkflowStep, WorkflowRun
from services.workflows.engine import WorkflowEngine

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _create_session(owner: str, name: str) -> str:
    """Create a chat session to stream the run into; return its id.

    Uses the shared SessionManager (same instance the UI reads from), falling
    back to a fresh one if the app hasn't wired it yet. Kept as a module
    function so tests can monkeypatch it without importing the session stack.
    """
    from src.ai_interaction import get_session_manager
    mgr = get_session_manager()
    if mgr is None:
        from core.session_manager import SessionManager
        mgr = SessionManager()
    sid = str(uuid.uuid4())[:8]
    # endpoint_url/model are left blank on the container session; each agent
    # step streams against the workflow's own endpoint/model (see _make_run_agent).
    mgr.create_session(session_id=sid, name=name, endpoint_url="", model="", rag=False, owner=owner)
    return sid


async def _run_fixed(action, owner, args, ctx):
    from src.builtin_actions import BUILTIN_ACTIONS
    fn = BUILTIN_ACTIONS.get(action)
    if fn is None:
        return (f"Unknown action: {action}", False)
    return await fn(owner, **args)


def _make_run_agent(session_id: str):
    async def _run_agent(messages, workflow, step, ctx):
        from src.agent_loop import stream_agent_loop
        import json
        chunks = []
        toolsets = step.toolsets if step.toolsets is not None else workflow.toolsets
        async for evt in stream_agent_loop(
            endpoint_url=workflow.endpoint_url, model=workflow.model, messages=messages,
            temperature=workflow.temperature, max_tokens=workflow.max_tokens,
            session_id=session_id, owner=ctx.get("owner"),
            max_rounds=step.max_rounds or 0 or 8,
        ):
            line = evt[6:].strip() if evt.startswith("data: ") else evt.strip()
            if line and line != "[DONE]":
                try:
                    obj = json.loads(line)
                    if "delta" in obj:
                        chunks.append(obj["delta"])
                except (ValueError, TypeError):
                    pass
        return "".join(chunks)
    return _run_agent


class WorkflowOrchestrator:
    def __init__(self):
        # Hold strong refs to in-flight background runs so the event loop
        # doesn't garbage-collect them mid-execution.
        self._background_tasks: set = set()

    async def start_run(self, workflow_id: str, inputs: dict, owner: str):
        """Create the run + session, then execute the workflow in the
        background and return immediately. Agent steps on a local model can
        take far longer than an HTTP request timeout, so the request must not
        block on the full pipeline; the UI watches the streamed session and the
        Runs tab reflects status transitioning running -> succeeded/failed.
        """
        with get_db_session() as db:
            wf = db.query(Workflow).filter_by(id=workflow_id).first()
            if wf is None:
                raise ValueError("Workflow not found")
            steps = db.query(WorkflowStep).filter_by(workflow_id=workflow_id).all()
            session_id = _create_session(owner, f"Workflow: {wf.name}")
            run_id = uuid.uuid4().hex[:12]
            db.add(WorkflowRun(
                id=run_id, workflow_id=workflow_id, owner=owner, status="running",
                inputs=inputs, session_id=session_id, started_at=_now(), step_results=[],
            ))
            db.flush()
            # Snapshot the plain values the engine needs into detached-safe
            # objects WHILE the session is open. Passing live ORM instances
            # past the `with` block makes the engine read attributes off a
            # closed session -> DetachedInstanceError (HTTP 500). See
            # tests/test_workflow_orchestrator_detached.py.
            wf_snap = SimpleNamespace(
                id=wf.id, name=wf.name, goal=wf.goal, model=wf.model,
                endpoint_url=wf.endpoint_url, temperature=wf.temperature,
                max_tokens=wf.max_tokens, toolsets=list(wf.toolsets or []),
            )
            steps_snap = [
                SimpleNamespace(
                    position=s.position, step_type=s.step_type, name=s.name,
                    action=s.action, action_args=dict(s.action_args or {}),
                    instruction=s.instruction,
                    toolsets=(list(s.toolsets) if s.toolsets is not None else None),
                    max_rounds=s.max_rounds, on_result=s.on_result, condition=s.condition,
                )
                for s in steps
            ]

        task = asyncio.create_task(
            self._finish_run(run_id, session_id, wf_snap, steps_snap, inputs, owner)
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return run_id, session_id

    async def _finish_run(self, run_id, session_id, wf_snap, steps_snap, inputs, owner):
        """Drive the engine and persist the final run status. Runs detached
        from any HTTP request (scheduled via start_run)."""
        try:
            engine = WorkflowEngine(
                run_fixed=_run_fixed,
                run_agent=_make_run_agent(session_id),
            )
            result = await engine.run(wf_snap, steps_snap, dict(inputs or {}), owner)
            status, error = result.status, result.error
            step_results = [
                {"position": r.position, "status": r.status,
                 "output": r.output, "error": r.error}
                for r in result.step_results
            ]
        except Exception as exc:  # noqa: BLE001 — record failure, never crash the loop
            logger.exception("Workflow run %s failed", run_id)
            status, error, step_results = "failed", str(exc), []

        with get_db_session() as db:
            run = db.query(WorkflowRun).filter_by(id=run_id).first()
            if run is not None:
                run.status = status
                run.error = error
                run.finished_at = _now()
                run.step_results = step_results
