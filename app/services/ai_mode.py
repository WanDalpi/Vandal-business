"""Explicit control for whether VANDAL may call a generative AI provider."""
import os


class AIProviderModeError(ValueError):
    """The configured AI provider mode is not recognized."""


def generative_provider_enabled() -> bool:
    """Enable OpenAI only in auto mode and only when a key is present."""
    mode = os.getenv("VANDAL_AI_MODE", "auto").strip().lower()
    if mode == "offline":
        return False
    if mode != "auto":
        raise AIProviderModeError(
            "VANDAL_AI_MODE must be either 'offline' or 'auto'."
        )
    return bool(os.getenv("OPENAI_API_KEY", "").strip())
