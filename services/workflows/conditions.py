"""Pure, side-effect-free evaluation of a workflow step's conditional guard.

A condition guards whether a step's `on_result` action (skip_next / stop) is
applied. None / empty / "always" always pass. Unknown operators and invalid
regexes return False (safe default: do not skip/stop on garbage).
"""
import re


def evaluate_condition(condition: str | None, output: str) -> bool:
    cond = (condition or "").strip()
    if cond == "" or cond == "always":
        return True

    text = output or ""

    if cond == "output_empty":
        return text.strip() == ""

    if cond.startswith("output_contains:"):
        needle = cond[len("output_contains:"):]
        return needle.lower() in text.lower()

    if cond.startswith("output_matches:"):
        pattern = cond[len("output_matches:"):]
        try:
            return re.search(pattern, text) is not None
        except re.error:
            return False

    return False
