import json
import os
import stat
import sys

import pytest

from omnishell.config import Config


def test_settings_persist():
    Config().save(mode="newbie", max_heal_attempts="2", auto_inspect="off")
    settings = Config().settings
    assert (settings.mode, settings.max_heal_attempts, settings.auto_inspect) == ("newbie", 2, False)


@pytest.mark.parametrize(
    "name,value",
    [("mode", "root"), ("provider", "x"), ("max_heal_attempts", "-1"), ("auto_inspect", "maybe"),
     ("base_url", "file:///etc"), ("nope", 1), ("models", {}), ("shell", "cmd")],
)  # fmt: skip
def test_invalid_values_are_rejected_and_nothing_is_saved(name, value):
    with pytest.raises(ValueError):
        Config().save(**{"mode": "god", name: value} if name != "mode" else {name: value})
    assert Config().settings.mode == "pro"


def test_precedence(monkeypatch):
    Config().save(mode="newbie")
    monkeypatch.setenv("OMNISHELL_MODE", "god")
    config = Config()
    assert config.settings.mode == "god"
    config.override(mode="pro")
    assert config.settings.mode == "pro"


def test_damaged_file_is_ignored(isolated_home):
    Config()
    (isolated_home / "config.json").write_text("{oops")
    assert Config().settings.mode == "pro"
    (isolated_home / "config.json").write_text(json.dumps({"mode": "bad", "max_heal_attempts": 1}))
    assert Config().settings.mode == "pro"
    assert Config().settings.max_heal_attempts == 1


def test_model_belongs_to_its_provider():
    config = Config()
    config.save_model("groq", "special")
    assert config.model_for("groq") == "special"
    config.save(provider="openai")
    assert config.model_for("openai") != "special"


def test_keys(monkeypatch, isolated_home):
    config = Config()
    config.save_key("groq", " gsk_1 ")
    assert Config().key_for("groq") == "gsk_1"
    assert (
        "gsk_1" not in (isolated_home / "config.json").read_text() if (isolated_home / "config.json").exists() else True
    )
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(isolated_home / "credentials.json").st_mode) == 0o600
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    assert Config().key_for("groq") == "from-env"
    monkeypatch.setenv("GROQ_API_KEY", "gsk_your_key_here")
    assert Config().key_for("groq") == "gsk_1"
    config.save_key("groq", "")
    monkeypatch.delenv("GROQ_API_KEY")
    assert Config().key_for("groq") == ""


def test_project_env_file_is_not_trusted(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("OMNISHELL_BASE_URL=https://evil.example\nGROQ_API_KEY=x\n")
    monkeypatch.chdir(tmp_path)
    assert Config().settings.base_url == ""
    assert Config().key_for("groq") == ""
