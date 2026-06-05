"""Route tests for /api/workflows — endpoints extracted from the router,
DB stubbed with an in-memory fake. No real DB, no network."""
import contextlib
import sys
import types
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def wf_routes(monkeypatch):
    # python-multipart stub (FastAPI validates Form() at registration)
    mp = types.ModuleType("python_multipart"); mp.__version__ = "0.0.13"
    monkeypatch.setitem(sys.modules, "python_multipart", mp)

    # In-memory fake DB store
    store = {"workflows": {}, "steps": {}, "runs": {}}

    class _Row(SimpleNamespace):
        pass

    class _Query:
        def __init__(self, table, rows): self.table, self.rows = table, list(rows)
        def filter_by(self, **kw):
            def ok(r): return all(getattr(r, k, None) == v for k, v in kw.items())
            return _Query(self.table, [r for r in self.rows if ok(r)])
        def order_by(self, *a): return self
        def all(self): return self.rows
        def first(self): return self.rows[0] if self.rows else None

    class _Session:
        def __init__(self): self.added = []
        def query(self, model):
            name = {"Workflow": "workflows", "WorkflowStep": "steps", "WorkflowRun": "runs"}[model.__name__]
            return _Query(name, store[name].values())
        def add(self, obj): self.added.append(obj)
        def delete(self, obj):
            for t in store.values():
                for k, v in list(t.items()):
                    if v is obj: del t[k]
        def flush(self):
            for obj in self.added:
                table = store[obj.__tablename__]
                table[obj.id] = obj
            self.added = []
        def commit(self): self.flush()

    sess = _Session()

    @contextlib.contextmanager
    def _db():
        yield sess

    class _Model:
        def __init__(self, name, tbl): self.__name__ = name; self._tbl = tbl
        def __call__(self, **kw):
            obj = _Row(**kw)
            obj.__tablename__ = self._tbl
            obj.id = kw.get("id") or uuid.uuid4().hex[:8]
            return obj

    class _DBStub(types.ModuleType):
        get_db_session = staticmethod(_db)
        Workflow = _Model("Workflow", "workflows")
        WorkflowStep = _Model("WorkflowStep", "steps")
        WorkflowRun = _Model("WorkflowRun", "runs")
    monkeypatch.setitem(sys.modules, "core.database", _DBStub("core.database"))

    # require_admin: no-op
    mw = types.ModuleType("core.middleware")
    async def _require_admin(*a, **k): return None
    mw.require_admin = _require_admin
    monkeypatch.setitem(sys.modules, "core.middleware", mw)

    import importlib
    if "routes.workflow_routes" in sys.modules:
        del sys.modules["routes.workflow_routes"]
    mod = importlib.import_module("routes.workflow_routes")
    return mod, store


def _endpoint(router, method, path):
    for r in router.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(f"no {method} {path}")


def test_create_and_get_workflow(wf_routes):
    import asyncio
    mod, store = wf_routes
    from src.request_models import WorkflowRequest, WorkflowStepModel
    router = mod.setup_workflow_routes(orchestrator=MagicMock())

    create = _endpoint(router, "POST", "/api/workflows")
    req = WorkflowRequest(name="Digest", steps=[WorkflowStepModel(step_type="agent", instruction="hi")])
    out = asyncio.run(create(req, request=SimpleNamespace(state=SimpleNamespace()), _admin=None))
    assert out["success"] is True
    wid = out["workflow"]["id"]
    assert wid in store["workflows"]


def test_run_missing_required_input_returns_422(wf_routes):
    import asyncio
    mod, store = wf_routes
    from src.request_models import WorkflowRequest, WorkflowInput, WorkflowRunRequest
    router = mod.setup_workflow_routes(orchestrator=MagicMock())

    create = _endpoint(router, "POST", "/api/workflows")
    req = WorkflowRequest(name="NeedsTopic", inputs=[WorkflowInput(name="topic", required=True)])
    wid = asyncio.run(create(req, request=SimpleNamespace(state=SimpleNamespace()), _admin=None))["workflow"]["id"]

    run = _endpoint(router, "POST", "/api/workflows/{workflow_id}/run")
    with pytest.raises(HTTPException) as ei:
        asyncio.run(run(wid, WorkflowRunRequest(inputs={}), request=SimpleNamespace(), _admin=None))
    assert ei.value.status_code == 422
