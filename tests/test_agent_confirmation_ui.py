from pathlib import Path


_REPO = Path(__file__).resolve().parent.parent
_INDEX = (_REPO / "static" / "index.html").read_text(encoding="utf-8")
_SETTINGS_JS = (_REPO / "static" / "js" / "settings.js").read_text(encoding="utf-8")
_APP_JS = (_REPO / "static" / "app.js").read_text(encoding="utf-8")


def test_agent_confirmation_options_exist_in_settings_modal():
    assert 'id="set-agentConfirmMode"' in _INDEX
    assert 'id="chat-agent-confirm-select"' in _INDEX
    for label in (
        "Ask before edits",
        "Edit Automatically",
        "Plan Mode",
        "Auto Mode",
        "Bypass Permissions",
    ):
        assert f">{label}<" in _INDEX


def test_agent_confirmation_mode_is_persisted_via_user_prefs():
    assert "/api/prefs/agent_confirmation_mode" in _SETTINGS_JS
    assert "set-agentConfirmHelp" in _SETTINGS_JS
    assert "/api/prefs/agent_confirmation_mode" in _APP_JS
    assert "_syncAgentConfirmationModeUI" in _APP_JS
