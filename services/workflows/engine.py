"""WorkflowEngine: execute an ordered list of steps, threading output forward.

Pure orchestration. All side effects are injected:
  run_fixed(action, owner, args, ctx) -> (text, ok)   # awaitable
  run_agent(messages, workflow, step, ctx) -> text     # awaitable

The engine renders templates, evaluates conditions, applies on_result flow
(continue / skip_next / stop), and records a per-step result list plus an
overall status. It never touches a DB or the network directly.
"""
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, List, Optional

from services.workflows.conditions import evaluate_condition
from services.workflows.templating import render_template


@dataclass
class StepResult:
    position: int
    name: str
    status: str            # "succeeded" | "failed" | "skipped"
    output: str = ""
    error: str = ""


@dataclass
class RunResult:
    status: str            # "succeeded" | "failed"
    step_results: List[StepResult] = field(default_factory=list)
    error: str = ""
    final_output: str = ""


FixedRunner = Callable[[str, str, dict, dict], Awaitable[tuple]]
AgentRunner = Callable[[list, Any, Any, dict], Awaitable[str]]


class WorkflowEngine:
    def __init__(self, run_fixed: Optional[FixedRunner] = None,
                 run_agent: Optional[AgentRunner] = None):
        self._run_fixed = run_fixed
        self._run_agent = run_agent

    def _build_messages(self, workflow, instruction: str, ctx: dict) -> list:
        messages = []
        if workflow.goal:
            messages.append({"role": "system", "content": workflow.goal})
        prev = ctx.get("previous_output") or ""
        user = instruction
        if prev:
            user = f"{instruction}\n\nPrevious step output:\n{prev}"
        messages.append({"role": "user", "content": user})
        return messages

    async def run(self, workflow, steps, inputs: dict, owner: str) -> RunResult:
        ordered = sorted(steps, key=lambda s: s.position)
        ctx = {"inputs": inputs or {}, "previous_output": "", "step_outputs": [], "owner": owner}
        results: List[StepResult] = []

        idx = 0
        while idx < len(ordered):
            step = ordered[idx]
            try:
                if step.step_type == "fixed":
                    args = {k: render_template(v, ctx) if isinstance(v, str) else v
                            for k, v in (step.action_args or {}).items()}
                    output, ok = await self._run_fixed(step.action, owner, args, ctx)
                    if not ok:
                        results.append(StepResult(step.position, step.name, "failed",
                                                  output=output or "", error=output or "action failed"))
                        return RunResult("failed", results, error=output or "action failed")
                else:
                    instruction = render_template(step.instruction or "", ctx)
                    messages = self._build_messages(workflow, instruction, ctx)
                    output = await self._run_agent(messages, workflow, step, ctx)

                results.append(StepResult(step.position, step.name, "succeeded", output=output or ""))
                ctx["previous_output"] = output or ""
                ctx["step_outputs"].append(output or "")

                if step.on_result != "continue" and evaluate_condition(step.condition, output or ""):
                    if step.on_result == "stop":
                        return RunResult("succeeded", results, final_output=output or "")
                    if step.on_result == "skip_next":
                        idx += 2
                        continue
                idx += 1
            except Exception as exc:  # noqa: BLE001 — record, don't crash the run loop
                results.append(StepResult(step.position, step.name, "failed", error=str(exc)))
                return RunResult("failed", results, error=str(exc))

        final = ctx["step_outputs"][-1] if ctx["step_outputs"] else ""
        return RunResult("succeeded", results, final_output=final)
