"""Static checks for safe offline AI defaults in deployment examples."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "render.yaml"
ENV_EXAMPLE = ROOT / ".env.example"


def test_render_blueprint_defaults_to_offline_generation():
    lines = RENDER.read_text(encoding="utf-8").splitlines()
    index = lines.index("      - key: VANDAL_AI_MODE")

    assert lines[index + 1].strip() == "value: offline"


def test_environment_example_defaults_to_offline_generation():
    env = ENV_EXAMPLE.read_text(encoding="utf-8")

    assert "VANDAL_AI_MODE=offline" in env
    assert "OPENAI_API_KEY=" in env
