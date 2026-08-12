import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_settings_length_is_required_and_dashboard_yield_has_rotatable_label(app_client):
    _app, client = app_client

    settings_html = client.get("/settings").get_data(as_text=True)
    assert re.search(r'<input[^>]*name="session_length"[^>]*required', settings_html)

    dashboard_html = client.get("/").get_data(as_text=True)
    assert '<span class="road-sign sign-yield"><span class="sign-label">YIELD</span></span>' in dashboard_html


def test_frontend_keyboard_and_submitter_regressions_are_present():
    app_js = (PROJECT_ROOT / "static" / "app.js").read_text()
    app_css = (PROJECT_ROOT / "static" / "app.css").read_text()

    assert "const submitter = event.submitter;" in app_js
    assert "preservedValue.name = submitter.name;" in app_js
    assert "if (event.key === 'Enter')" in app_js
    assert "const next = document.querySelector('.next-button');" in app_js
    assert "--muted: #5f6e6f;" in app_css
    assert ".keyboard-hint { margin-top: .8rem; color: var(--muted);" in app_css
    assert ".road-sign .sign-label { display: inline-block; transform: rotate(-45deg); }" in app_css
