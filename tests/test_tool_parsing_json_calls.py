"""Small models (qwen2.5-coder:3b, DeepSeek) emit tool calls as bare
OpenAI-style JSON — `{"name": ..., "arguments": {...}}` — in the message
*content* instead of the structured tool_calls field. The text fallback
parser must recognize that shape and route it through the same
function_call_to_tool_block path native calls use.

Regression for: qwen echoing tool-call JSON as plain text, never executing.
"""
import src.agent_tools  # noqa: F401  (break agent_tools<->tool_parsing import cycle)
from src.tool_parsing import parse_tool_blocks, strip_tool_blocks


def test_parses_bare_json_bash_call():
    text = '{"name": "bash", "arguments": {"command": "ls ~/Desktop"}}'
    blocks = parse_tool_blocks(text)
    assert len(blocks) == 1
    assert blocks[0].tool_type == "bash"
    assert blocks[0].content == "ls ~/Desktop"


def test_parses_bare_json_call_wrapped_in_json_fence():
    text = '```json\n{"name": "bash", "arguments": {"command": "pwd"}}\n```'
    blocks = parse_tool_blocks(text)
    assert len(blocks) == 1
    assert blocks[0].tool_type == "bash"
    assert blocks[0].content == "pwd"


def test_rejects_unknown_tool_name_eg_a_skill():
    # `list-desktop-folder` is a SKILL name, not a tool — must NOT become a block.
    text = '{"name": "list-desktop-folder", "arguments": {}}'
    assert parse_tool_blocks(text) == []


def test_ignores_json_without_arguments_key():
    text = '{"name": "bash", "foo": 1}'
    assert parse_tool_blocks(text) == []


def test_ignores_plain_prose():
    assert parse_tool_blocks("here is how you would call a tool") == []


def test_fenced_bash_still_wins_and_is_not_double_counted():
    text = '```bash\nls -la\n```'
    blocks = parse_tool_blocks(text)
    assert len(blocks) == 1
    assert blocks[0].tool_type == "bash"
    assert blocks[0].content == "ls -la"


def test_strip_removes_converted_json_call():
    text = 'Sure!\n{"name": "bash", "arguments": {"command": "ls"}}'
    cleaned = strip_tool_blocks(text)
    assert "{" not in cleaned
    assert "Sure!" in cleaned


# --- print/say/echo pseudo-call unwrapping --------------------------------
# Small coder models "talk" by emitting {"name":"print","arguments":{"text":...}}.
# print is not a tool, so it must not execute — but the display should show the
# text, not the raw JSON.

def test_print_pseudo_call_is_not_executable():
    assert parse_tool_blocks('{"name": "print", "arguments": {"text": "Hello, world!"}}') == []


def test_strip_unwraps_print_to_its_text():
    text = '{"name": "print", "arguments": {"text": "Hello, world!"}}'
    assert strip_tool_blocks(text) == "Hello, world!"


def test_strip_unwraps_say_with_message_key():
    text = '{"name": "say", "arguments": {"message": "Sim! Entendi."}}'
    assert strip_tool_blocks(text) == "Sim! Entendi."


def test_strip_unwraps_print_with_string_arguments():
    text = '{"name": "echo", "arguments": "just text"}'
    assert strip_tool_blocks(text) == "just text"


def test_strip_unwrap_keeps_surrounding_prose():
    text = 'Resposta:\n{"name": "print", "arguments": {"text": "42"}}'
    cleaned = strip_tool_blocks(text)
    assert "Resposta:" in cleaned and "42" in cleaned and "{" not in cleaned
