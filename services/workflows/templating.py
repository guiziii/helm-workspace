"""Pure template substitution for workflow step text.

Supports two token families:
  {{inputs.NAME}}     -> value from the run's inputs dict (stringified)
  {{previous_output}} -> the prior step's output text
Unknown tokens resolve to an empty string. No code execution.
"""
import re

_TOKEN = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")


def render_template(text: str, context: dict) -> str:
    if not text:
        return text or ""
    inputs = context.get("inputs") or {}
    previous_output = context.get("previous_output") or ""

    def _resolve(match: "re.Match") -> str:
        token = match.group(1)
        if token == "previous_output":
            return str(previous_output)
        if token.startswith("inputs."):
            key = token[len("inputs."):]
            if key in inputs and inputs[key] is not None:
                return str(inputs[key])
            return ""
        return ""

    return _TOKEN.sub(_resolve, text)
