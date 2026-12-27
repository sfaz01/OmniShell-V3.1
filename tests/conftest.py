import pytest

from omnishell import platforms


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Never touch the developer's real settings, keys or history."""
    home = tmp_path / "omnihome"
    monkeypatch.setenv("OMNISHELL_HOME", str(home))
    for name in (
        "GROQ_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY", "OMNISHELL_API_KEY", "OMNISHELL_PROVIDER", "OMNISHELL_MODEL",
        "OMNISHELL_BASE_URL", "OMNISHELL_MODE", "OMNISHELL_SHELL", "OLLAMA_HOST",
    ):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    return home


@pytest.fixture(scope="session")
def platform():
    return platforms.detect()
