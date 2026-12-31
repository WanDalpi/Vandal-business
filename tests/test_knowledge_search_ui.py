"""Static contract tests for the company knowledge search UI."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "app" / "static" / "index.html"
SCRIPT = ROOT / "app" / "static" / "app.js"
STYLES = ROOT / "app" / "static" / "app.css"


def test_knowledge_search_is_available_in_the_company_workspace():
    html = HTML.read_text(encoding="utf-8")

    assert 'id="knowledge-search-form"' in html
    assert 'id="knowledge-search-query"' in html
    assert 'id="knowledge-search-results"' in html
    assert "KEYWORD = lokaler Wortabgleich ohne API" in html
    assert "SEMANTIC = Vektorsuche" in html


def test_knowledge_search_uses_company_scoped_authenticated_api_and_method_label():
    script = SCRIPT.read_text(encoding="utf-8")

    assert "api(`/api/companies/${requestedCompanyId}/knowledge/search`" in script
    assert 'result.retrieval_method === "semantic" ? "SEMANTIC" : "KEYWORD"' in script
    assert "Quelle: ${result.document_id}" in script
    renderer = script.split("function renderKnowledgeSearchResults(results)", 1)[1].split(
        "async function searchKnowledge(event)", 1
    )[0]
    assert ".textContent =" in renderer
    assert ".innerHTML" not in renderer


def test_knowledge_search_is_cleared_when_company_changes():
    script = SCRIPT.read_text(encoding="utf-8")

    assert "elements.knowledgeSearchForm?.reset();" in script
    assert "elements.knowledgeSearchResults.replaceChildren();" in script


def test_knowledge_search_has_small_screen_layout():
    styles = STYLES.read_text(encoding="utf-8")

    assert ".knowledge-search-controls" in styles
    assert "@media(max-width:600px)" in styles



def test_knowledge_search_drops_results_from_a_previous_company_request():
    script = SCRIPT.read_text(encoding="utf-8")
    search = script.split("async function searchKnowledge(event)", 1)[1].split(
        "async function createKnowledgeDocument(event)", 1
    )[0]

    assert "const requestedCompanyId = state.companyId;" in search
    assert "if (state.companyId !== requestedCompanyId) return;" in search
    assert "if (state.companyId === requestedCompanyId)" in search
