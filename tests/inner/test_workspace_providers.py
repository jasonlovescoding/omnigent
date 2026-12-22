"""Provider routing and permission choices of the local workspace agent."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from omnigent.inner.claude_sdk_executor import ClaudeSDKExecutor
from omnigent.inner.composer_settings import claude_permission_mode
from omnigent.inner.executor import ExecutorConfig, ExecutorError
from omnigent.inner.workspace_providers import local_context_window, workspace_provider
from tests.inner.test_claude_sdk_executor import _make_recovery_fake_sdk

SID = "a" * 32


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / ".omnigent/composer-settings").mkdir(parents=True)
    (tmp_path / ".claude/skills").mkdir(parents=True)
    (tmp_path / ".claude/.credentials.json").write_text("{}")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["runner", "--conversation-id", SID])
    return tmp_path


def configure(home: Path) -> None:
    (home / ".omnigent/model-providers.json").write_text(
        json.dumps(
            {
                "deepseek-flash": {
                    "base_url": "https://api.deepseek.com/anthropic",
                    "api_key_helper": "print-key",
                }
            }
        )
    )


def choose(home: Path, mode: str) -> None:
    (home / f".omnigent/composer-settings/{SID}.json").write_text(json.dumps({"mode": mode}))


async def turn(executor: ClaudeSDKExecutor, text: str, model: str) -> list:
    messages = [{"role": "user", "content": text, "session_id": "s"}]
    return [e async for e in executor.run_turn(messages, [], "", ExecutorConfig(model=model))]


async def test_deepseek_uses_its_own_endpoint_and_no_anthropic_login(home: Path) -> None:
    configure(home)
    sdk = _make_recovery_fake_sdk()
    executor = ClaudeSDKExecutor(agent_name="superagent", cwd=str(home))
    with patch("omnigent.inner.claude_sdk_executor._ensure_sdk", return_value=sdk):
        await turn(executor, "one", "claude-opus-5-6")
        await turn(executor, "two", "deepseek-flash")
        await turn(executor, "three", "claude-opus-5-6")

    first, deepseek, back = [c.options for c in sdk.created_clients]
    assert deepseek.model == "deepseek-flash[1m]"
    assert deepseek.env["ANTHROPIC_BASE_URL"] == "https://api.deepseek.com/anthropic"
    assert deepseek.env["CLAUDE_CODE_SUBAGENT_MODEL"].startswith("deepseek-")
    assert deepseek.env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] == "533000"
    assert json.loads(deepseek.settings)["apiKeyHelper"] == "print-key"
    config = Path(deepseek.env["CLAUDE_CONFIG_DIR"])
    assert (config / "skills").exists()
    assert not (config / ".credentials.json").exists()
    for options in (first, back):
        assert "ANTHROPIC_BASE_URL" not in options.env
        assert "CLAUDE_CONFIG_DIR" not in options.env
        assert "apiKeyHelper" not in (options.settings or "")


async def test_unconfigured_provider_never_starts_a_client(home: Path) -> None:
    sdk = _make_recovery_fake_sdk()
    executor = ClaudeSDKExecutor(agent_name="superagent", cwd=str(home))
    with patch("omnigent.inner.claude_sdk_executor._ensure_sdk", return_value=sdk):
        events = await turn(executor, "hi", "deepseek-flash")
    assert isinstance(events[-1], ExecutorError)
    assert sdk.created_clients == []


async def test_permission_choice_applies_from_the_next_turn(home: Path) -> None:
    sdk = _make_recovery_fake_sdk()
    executor = ClaudeSDKExecutor(agent_name="superagent", cwd=str(home))
    with patch("omnigent.inner.claude_sdk_executor._ensure_sdk", return_value=sdk):
        await turn(executor, "one", "claude-opus-5-6")
        choose(home, "acceptEdits")
        await turn(executor, "two", "claude-opus-5-6")
        choose(home, "default")
        await turn(executor, "three", "claude-opus-5-6")
        choose(home, "typo")
        events = await turn(executor, "four", "claude-opus-5-6")
    modes = [c.options.permission_mode for c in sdk.created_clients]
    assert modes == ["auto", "acceptEdits", "bypassPermissions"]
    assert isinstance(events[-1], ExecutorError)


def test_permission_mode_defaults_without_a_choice(home: Path) -> None:
    assert claude_permission_mode("auto") == "auto"
    choose(home, "manual")
    assert claude_permission_mode("auto") == "default"


def test_recorded_window_is_used_for_a_model_no_catalog_knows(home: Path) -> None:
    from omnigent.llms.context_window import get_model_context_window

    assert local_context_window("deepseek-flash") is None
    path = home / ".omnigent/model-providers.json"
    path.write_text(json.dumps({"deepseek-flash": {"context_window": 1048576}}))
    assert get_model_context_window("deepseek-flash") == 1048576


def test_provider_requires_https(home: Path) -> None:
    configure(home)
    path = home / ".omnigent/model-providers.json"
    path.write_text(path.read_text().replace("https://", "http://"))
    with pytest.raises(ValueError, match="https"):
        workspace_provider("deepseek-flash")
    assert workspace_provider("claude-opus-5-6") is None
