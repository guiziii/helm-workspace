"""Wire WorkflowEngine to real persistence + the agent loop.

start_run(): load definition, create a WorkflowRun + chat session, build the
real run_fixed/run_agent callables, drive the engine, persist results.
"""
import logging
import uuid
from datetime import datetime, timezone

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
    async def start_run(self, workflow_id: str, inputs: dict, owner: str):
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
            # snapshot plain values the engine needs (avoid detached-ORM access later)
            wf_snap, steps_snap = wf, list(steps)

        ctx_owner = owner
        engine = WorkflowEngine(
            run_fixed=_run_fixed,
            run_agent=_make_run_agent(session_id),
        )
        # inject owner into ctx via inputs-independent closure
        merged_inputs = dict(inputs or {})
        result = await engine.run(wf_snap, steps_snap, merged_inputs, ctx_owner)

        with get_db_session() as db:
            run = db.query(WorkflowRun).filter_by(id=run_id).first()
            if run is not None:
                run.status = result.status
                run.error = result.error
                run.finished_at = _now()
                run.step_results = [
                    {"position": r.position, "status": r.status,
                     "output": r.output, "error": r.error}
                    for r in result.step_results
                ]
        return run_id, session_id
