import pytest

from app.routers.agent import _greeting_response


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Siema", "Hello! I'm VANDAL. How can I help you?"),
        ("Siema byku\n\nPrepare the response in Polish.", "Cześć! Jestem VANDAL. W czym mogę Ci pomóc?"),
        ("Siema\n\nPrepare the response in German.", "Hallo! Ich bin VANDAL. Wobei kann ich dir helfen?"),
        ("Hallo!", "Hello! I'm VANDAL. How can I help you?"),
        ("Cześć\n\nPrepare the response in Polish.", "Cześć! Jestem VANDAL. W czym mogę Ci pomóc?"),
        ("Merhaba\n\nPrepare the response in Turkish.", "Merhaba! Ben VANDAL. Size nasıl yardımcı olabilirim?"),
    ],
)
def test_greetings_do_not_require_connected_apps(question, expected):
    assert _greeting_response(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Where is the latest customer invoice?",
        "Hallo, kannst du meine letzte E-Mail suchen?",
        "Siema, sprawdź status zamówienia.",
        "Siema byku, sprawdź status zamówienia.",
        "",
    ],
)
def test_non_greetings_still_use_connected_app_flow(question):
    assert _greeting_response(question) is None
