"""Unit tests for workflow template substitution (pure, no deps)."""
from services.workflows.templating import render_template


def test_substitutes_input_tokens():
    ctx = {"inputs": {"topic": "rust", "range": "7d"}, "previous_output": ""}
    assert render_template("Topic: {{inputs.topic}} over {{inputs.range}}", ctx) == "Topic: rust over 7d"


def test_substitutes_previous_output():
    ctx = {"inputs": {}, "previous_output": "the summary"}
    assert render_template("Use this: {{previous_output}}", ctx) == "Use this: the summary"


def test_unknown_token_becomes_empty_string():
    ctx = {"inputs": {"a": "1"}, "previous_output": ""}
    assert render_template("x={{inputs.missing}}y", ctx) == "x=y"


def test_whitespace_inside_braces_is_tolerated():
    ctx = {"inputs": {"topic": "rust"}, "previous_output": ""}
    assert render_template("{{ inputs.topic }}", ctx) == "rust"


def test_non_string_input_is_stringified():
    ctx = {"inputs": {"n": 5}, "previous_output": ""}
    assert render_template("n={{inputs.n}}", ctx) == "n=5"


def test_text_without_tokens_is_unchanged():
    assert render_template("plain text", {"inputs": {}, "previous_output": ""}) == "plain text"
