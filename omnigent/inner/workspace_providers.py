"""Third-party models the local workspace agent runs through Claude Code.

``~/.omnigent/model-providers.json`` maps a model id to an Anthropic-compatible
endpoint. The key itself stays out of this file and out of the CLI environment:
``api_key_helper`` is a command that prints it.

    {"deepseek-flash": {"base_url": "https://api.deepseek.com/anthropic",
                        "api_key_helper": "python3 /path/key.py deepseek",
                        "small_model": "deepseek-flash",
                        "context_window": 1048576}}
"""

from __future__ import annotations

import json
import re
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

# Models that must never reach Anthropic with the subscription login.
_THIRD_PARTY = re.compile(r"(?:deepseek)-[a-z0-9.-]+")
# Credentials a parent process may export for another provider.
_FOREIGN_CREDENTIALS = ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


@dataclass(frozen=True)
class WorkspaceProvider:
    """One third-party model and how the CLI reaches it."""

    model: str
    base_url: str
    api_key_helper: str
    small_model: str

    @property
    def cli_model(self) -> str:
        """The id for the CLI. The suffix selects its 1M window and is not sent."""
        return f"{self.model}[1m]"

    def env(self) -> dict[str, str]:
        """Environment that keeps every request of the session on this provider."""
        return {
            "ANTHROPIC_BASE_URL": self.base_url,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": self.cli_model,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": self.cli_model,
            "ANTHROPIC_DEFAULT_FABLE_MODEL": self.cli_model,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": self.small_model,
            "CLAUDE_CODE_SUBAGENT_MODEL": self.cli_model,
            "CLAUDE_CONFIG_DIR": str(self.config_dir()),
            **dict.fromkeys(_FOREIGN_CREDENTIALS, ""),
        }

    @staticmethod
    def config_dir() -> Path:
        """A Claude config folder that holds no Anthropic login.

        The CLI falls back to the stored login when a key helper fails, and a
        ``claude`` started from the session's shell would use it too. Neither may
        send that login to this provider. Skills and instructions stay shared.
        """
        home = Path.home()
        folder = home / ".omnigent" / "claude-third-party"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name in ("skills", "agents", "commands", "CLAUDE.md"):
            source, link = home / ".claude" / name, folder / name
            if source.exists() and not link.exists():
                with suppress(OSError):
                    link.symlink_to(source, target_is_directory=source.is_dir())
        return folder


def is_third_party(model: str | None) -> bool:
    """Whether *model* belongs to a provider other than Anthropic."""
    return bool(model and _THIRD_PARTY.fullmatch(model))


def local_context_window(model: str | None, path: Path | None = None) -> int | None:
    """The context window the user recorded for a third-party *model*, if any."""
    if not is_third_party(model):
        return None
    path = path or Path.home() / ".omnigent" / "model-providers.json"
    try:
        window = json.loads(path.read_text(encoding="utf-8"))[model]["context_window"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return window if isinstance(window, int) and window > 0 else None


def workspace_provider(model: str | None, path: Path | None = None) -> WorkspaceProvider | None:
    """Return the provider for *model*, or ``None`` for a first-party model.

    :raises ValueError: When a third-party model is not configured. Launching it
        anyway would send the request to Anthropic.
    """
    if not is_third_party(model):
        return None
    assert model is not None
    path = path or Path.home() / ".omnigent" / "model-providers.json"
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))[model]
        provider = WorkspaceProvider(
            model=model,
            base_url=entry["base_url"],
            api_key_helper=entry["api_key_helper"],
            small_model=entry.get("small_model") or model,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{model} is not configured in {path.name}") from exc
    url = urlsplit(provider.base_url)
    if url.scheme != "https" and url.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(f"{model} needs an https endpoint")
    return provider
