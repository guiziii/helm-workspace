"""Unit tests for the workflow condition evaluator (pure, no deps)."""
from services.workflows.conditions import evaluate_condition


def test_none_and_always_are_true():
    assert evaluate_condition(None, "anything") is True
    assert evaluate_condition("", "anything") is True
    assert evaluate_condition("always", "") is True


def test_output_contains():
    assert evaluate_condition("output_contains:error", "an error happened") is True
    assert evaluate_condition("output_contains:error", "all good") is False
    # case-insensitive
    assert evaluate_condition("output_contains:ERROR", "an error happened") is True


def test_output_empty():
    assert evaluate_condition("output_empty", "") is True
    assert evaluate_condition("output_empty", "   ") is True
    assert evaluate_condition("output_empty", "x") is False


def test_output_matches_regex():
    assert evaluate_condition(r"output_matches:^\d{4}-\d{2}-\d{2}$", "2026-06-03") is True
    assert evaluate_condition(r"output_matches:^\d+$", "abc") is False


def test_unknown_operator_is_false():
    assert evaluate_condition("frobnicate:x", "x") is False


def test_invalid_regex_is_false_not_raise():
    assert evaluate_condition("output_matches:[", "x") is False
