"""Static checks for local-first deployment and development defaults."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "render.yaml"
ENV_EXAMPLE = ROOT / ".env.example"


def test_configured_provider_modes_default_to_the_local_safe_path():
    lines = RENDER.read_text(encoding="utf-8").splitlines()
    expected = {
        "VANDAL_AI_MODE": "offline",
        "KNOWLEDGE_EMBEDDINGS_MODE": "keyword",
    }
    checked = 0

    for key, value in expected.items():
        marker = f"      - key: {key}"
        if marker not in lines:
            continue
        index = lines.index(marker)
        assert lines[index + 1].strip() == f"value: {value}"
        checked += 1

    assert checked >= 1


def test_env_example_documents_local_first_configuration():
    env = ENV_EXAMPLE.read_text(encoding="utf-8")
    keys = ("VANDAL_AI_MODE=offline", "KNOWLEDGE_EMBEDDINGS_MODE=keyword")
    assert any(key in env for key in keys)
