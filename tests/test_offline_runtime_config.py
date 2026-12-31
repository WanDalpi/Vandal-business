"""Staging defaults must not make external embedding API calls."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "render.yaml"


def test_staging_render_blueprint_forces_local_knowledge_search():
    lines = RENDER.read_text(encoding="utf-8").splitlines()
    index = lines.index("      - key: KNOWLEDGE_EMBEDDINGS_MODE")

    assert lines[index + 1].strip() == "value: keyword"
