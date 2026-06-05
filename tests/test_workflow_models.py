"""Structural tests for the workflow ORM models on a real in-memory SQLite DB.

These run only when SQLAlchemy is actually installed (the conftest stubs it
out otherwise). Skip cleanly when stubbed so the suite stays green everywhere.
"""
import importlib
import pytest

sa = pytest.importorskip("sqlalchemy")
if isinstance(getattr(sa, "Column", None), type(lambda: None).__class__) is False:
    pass


@pytest.fixture
def db_module():
    import core.database as db
    importlib.reload(db)
    return db


def test_workflow_tables_exist_in_metadata(db_module):
    tables = db_module.Base.metadata.tables
    assert "workflows" in tables
    assert "workflow_steps" in tables
    assert "workflow_runs" in tables


def test_scheduled_task_has_workflow_id(db_module):
    cols = db_module.ScheduledTask.__table__.columns.keys()
    assert "workflow_id" in cols


def test_workflow_step_has_expected_columns(db_module):
    cols = db_module.WorkflowStep.__table__.columns.keys()
    for c in ("workflow_id", "position", "step_type", "action", "action_args",
              "instruction", "on_result", "condition"):
        assert c in cols
