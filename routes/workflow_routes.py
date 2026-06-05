"""Workflow CRUD + run routes. Definition/steps/runs persistence lives here;
execution is delegated to an injected orchestrator (services.workflows)."""
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request, Depends

from core.database import get_db_session, Workflow, WorkflowStep, WorkflowRun
from core.middleware import require_admin
from src.request_models import WorkflowRequest, WorkflowRunRequest
from src.auth_helpers import get_current_user, owner_filter

logger = logging.getLogger(__name__)


def _wf_dict(wf, steps) -> Dict[str, Any]:
    return {
        "id": wf.id, "name": wf.name, "description": wf.description, "goal": wf.goal,
        "preset_id": wf.preset_id, "model": wf.model, "endpoint_url": wf.endpoint_url,
        "temperature": wf.temperature, "max_tokens": wf.max_tokens,
        "toolsets": wf.toolsets or [], "skills": wf.skills or [],
        "input_schema": wf.input_schema or [], "output_target": wf.output_target,
        "status": wf.status,
        "steps": [
            {"position": s.position, "step_type": s.step_type, "name": s.name,
             "action": s.action, "action_args": s.action_args or {},
             "instruction": s.instruction, "toolsets": s.toolsets,
             "max_rounds": s.max_rounds, "on_result": s.on_result, "condition": s.condition}
            for s in sorted(steps, key=lambda x: x.position)
        ],
    }


def _replace_steps(db, workflow_id: str, steps: List[Any]):
    for old in db.query(WorkflowStep).filter_by(workflow_id=workflow_id).all():
        db.delete(old)
    for i, st in enumerate(steps):
        db.add(WorkflowStep(
            id=uuid.uuid4().hex[:12], workflow_id=workflow_id, position=i,
            step_type=st.step_type, name=st.name, action=st.action,
            action_args=st.action_args, instruction=st.instruction,
            toolsets=st.toolsets, max_rounds=st.max_rounds,
            on_result=st.on_result, condition=st.condition,
        ))


def setup_workflow_routes(orchestrator) -> APIRouter:
    router = APIRouter(tags=["workflows"])

    @router.get("/api/workflows")
    async def list_workflows(request: Request) -> Dict[str, Any]:
        owner = get_current_user(request)
        with get_db_session() as db:
            # Owned rows plus null-owner "shared" rows, matching the app-wide
            # owner_filter convention (sessions/memories/etc.). No-op when owner
            # is empty (single-user / auth-off mode).
            rows = owner_filter(db.query(Workflow), Workflow, owner).all()
            return {"workflows": [
                {"id": w.id, "name": w.name, "description": w.description, "status": w.status}
                for w in rows]}

    @router.post("/api/workflows")
    async def create_workflow(req: WorkflowRequest, request: Request,
                              _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        wid = uuid.uuid4().hex[:12]
        with get_db_session() as db:
            db.add(Workflow(
                id=wid, owner=get_current_user(request),
                name=req.name, description=req.description, goal=req.goal,
                preset_id=req.preset_id, model=req.model, endpoint_url=req.endpoint_url,
                temperature=req.temperature, max_tokens=req.max_tokens,
                toolsets=req.toolsets, skills=req.skills,
                input_schema=[i.model_dump() for i in req.inputs],
                output_target=req.output_target, status="active",
            ))
            db.flush()
            _replace_steps(db, wid, req.steps)
            db.flush()
            wf = db.query(Workflow).filter_by(id=wid).first()
            steps = db.query(WorkflowStep).filter_by(workflow_id=wid).all()
            return {"success": True, "workflow": _wf_dict(wf, steps)}

    @router.get("/api/workflows/actions")
    async def list_actions() -> Dict[str, Any]:
        # Registered before /api/workflows/{workflow_id} so "actions" is not
        # captured as a workflow id by the path-param route.
        from src.builtin_actions import BUILTIN_ACTION_INFO
        return {"actions": [{"name": k, "description": v} for k, v in BUILTIN_ACTION_INFO.items()]}

    @router.get("/api/workflows/{workflow_id}")
    async def get_workflow(workflow_id: str) -> Dict[str, Any]:
        with get_db_session() as db:
            wf = db.query(Workflow).filter_by(id=workflow_id).first()
            if not wf:
                raise HTTPException(404, "Workflow not found")
            steps = db.query(WorkflowStep).filter_by(workflow_id=workflow_id).all()
            return _wf_dict(wf, steps)

    @router.put("/api/workflows/{workflow_id}")
    async def update_workflow(workflow_id: str, req: WorkflowRequest,
                              _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        with get_db_session() as db:
            wf = db.query(Workflow).filter_by(id=workflow_id).first()
            if not wf:
                raise HTTPException(404, "Workflow not found")
            wf.name = req.name; wf.description = req.description; wf.goal = req.goal
            wf.preset_id = req.preset_id; wf.model = req.model; wf.endpoint_url = req.endpoint_url
            wf.temperature = req.temperature; wf.max_tokens = req.max_tokens
            wf.toolsets = req.toolsets; wf.skills = req.skills
            wf.input_schema = [i.model_dump() for i in req.inputs]
            wf.output_target = req.output_target
            _replace_steps(db, workflow_id, req.steps)
            db.flush()
            steps = db.query(WorkflowStep).filter_by(workflow_id=workflow_id).all()
            return {"success": True, "workflow": _wf_dict(wf, steps)}

    @router.delete("/api/workflows/{workflow_id}")
    async def delete_workflow(workflow_id: str, _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        with get_db_session() as db:
            wf = db.query(Workflow).filter_by(id=workflow_id).first()
            if not wf:
                raise HTTPException(404, "Workflow not found")
            db.delete(wf)
        return {"success": True}

    @router.post("/api/workflows/{workflow_id}/run")
    async def run_workflow(workflow_id: str, req: WorkflowRunRequest, request: Request,
                           _admin: None = Depends(require_admin)) -> Dict[str, Any]:
        # Validate BEFORE any auth-derived work so bad requests fail fast and
        # the handler stays testable without a full request object.
        with get_db_session() as db:
            wf = db.query(Workflow).filter_by(id=workflow_id).first()
            if not wf:
                raise HTTPException(404, "Workflow not found")
            missing = [i["name"] for i in (wf.input_schema or [])
                       if i.get("required") and not (req.inputs or {}).get(i["name"])]
            if missing:
                raise HTTPException(422, f"Missing required inputs: {', '.join(missing)}")
        owner = get_current_user(request)
        run_id, session_id = await orchestrator.start_run(workflow_id, req.inputs, owner)
        return {"success": True, "run_id": run_id, "session_id": session_id}

    @router.get("/api/workflows/{workflow_id}/runs")
    async def list_runs(workflow_id: str) -> Dict[str, Any]:
        with get_db_session() as db:
            runs = db.query(WorkflowRun).filter_by(workflow_id=workflow_id).all()
            return {"runs": [
                {"id": r.id, "status": r.status, "session_id": r.session_id,
                 "error": r.error, "step_results": r.step_results or []}
                for r in runs]}

    return router
