from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "app" / "static" / "index.html"
SCRIPT = ROOT / "app" / "static" / "app.js"
STYLES = ROOT / "app" / "static" / "app.css"


def test_task_planning_workspace_is_available_in_the_dashboard():
    html = HTML.read_text(encoding="utf-8")

    assert 'data-view="tasks"' in html
    assert 'data-panel="tasks"' in html
    assert 'id="decision-plan-form"' in html
    assert 'id="decision-plan-result"' in html
    assert 'id="decision-run-list"' in html
    assert "OHNE OPENAI API" in html
    assert "keine Buchung, Nachricht" in html


def test_task_planner_uses_existing_authenticated_endpoints_and_owner_review():
    script = SCRIPT.read_text(encoding="utf-8")

    assert 'api("/api/decision-plan"' in script
    assert "/decision-runs?limit=50" in script
    assert "/review" in script
    assert '["owner", "admin"].includes(state.companyRole)' in script
    assert 'run.status === "pending_review"' in script
    assert "plan.external_actions_allowed === false" in script
    assert "führt keine externe Aktion aus" in script


def test_decision_output_is_rendered_as_text_not_html():
    script = SCRIPT.read_text(encoding="utf-8")
    renderer = script.split("function renderDecisionPlan(plan)", 1)[1].split(
        "function renderDecisionRuns(runs)", 1
    )[0]

    assert ".textContent =" in renderer
    assert ".innerHTML" not in renderer


def test_task_planning_has_responsive_workspace_styles():
    styles = STYLES.read_text(encoding="utf-8")

    assert ".decision-layout" in styles
    assert ".decision-plan-card" in styles
    assert "@media(max-width:720px)" in styles
