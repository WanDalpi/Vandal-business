"""Static contract tests for the human-reviewed offline reply UI."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "app" / "static" / "index.html"
SCRIPT = ROOT / "app" / "static" / "app.js"
STYLES = ROOT / "app" / "static" / "app.css"


def test_reply_draft_workspace_is_reachable_and_shows_supported_languages():
    html = HTML.read_text(encoding="utf-8")

    assert 'data-view="drafts"' in html
    assert 'data-panel="drafts"' in html
    assert 'id="draft-reply-form"' in html
    assert 'id="draft-customer-message"' in html
    assert 'id="draft-reply-language"' in html
    for language in ("Deutsch", "Polski", "English", "Türkçe", "Українська", "العربية"):
        assert language in html


def test_reply_draft_calls_authenticated_api_and_displays_generation_mode():
    script = SCRIPT.read_text(encoding="utf-8")

    assert 'api("/api/draft-reply"' in script
    assert 'result.generation_mode === "offline"' in script
    assert "OFFLINE · VORLAGE" in script
    assert "Wartet auf menschliche Prüfung" in script
    assert "Nicht versendet." in script


def test_reply_draft_uses_safe_text_rendering_and_has_no_send_action():
    script = SCRIPT.read_text(encoding="utf-8")
    renderer = script.split("function renderDraftReply(result)", 1)[1].split(
        "async function prepareDraftReply(event)", 1
    )[0]

    assert ".textContent =" in renderer
    assert ".innerHTML" not in renderer
    assert 'api("/api/send' not in script


def test_reply_draft_workspace_has_mobile_layout():
    styles = STYLES.read_text(encoding="utf-8")

    assert ".draft-language-grid" in styles
    assert ".draft-reply-result" in styles
    assert "@media(max-width:720px)" in styles



def test_company_switch_clears_previous_company_draft_from_the_workspace():
    script = SCRIPT.read_text(encoding="utf-8")

    assert "elements.draftForm?.reset();" in script
    assert "if (elements.draftResult) elements.draftResult.hidden = true;" in script
