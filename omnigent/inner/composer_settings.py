"""Per-conversation Codex turn overrides. Applied at the start of each turn."""


def apply_composer_turn(
    owner, params, model, sandbox, original_effort, arguments=None, folder=None
):
    import json
    import re
    import sys
    from pathlib import Path

    args = sys.argv if arguments is None else arguments
    if "--conversation-id" not in args:
        return
    sid = args[args.index("--conversation-id") + 1].replace("-", "")
    if not re.fullmatch("[a-f0-9]{32}", sid):
        return
    directory = folder or Path.home() / ".omnigent" / "composer-settings"
    path = directory / (sid + ".json")
    if not path.exists():
        return
    prefs = json.loads(path.read_text(encoding="utf8"))
    mode = prefs.get("mode", "default")
    profiles = {
        "manual": ("readOnly", "on-request", "user"),
        "acceptEdits": ("workspaceWrite", "on-request", "user"),
        "plan": ("readOnly", "never", "user"),
        "auto": ("workspaceWrite", "on-request", "auto_review"),
        "dontAsk": ("workspaceWrite", "never", "user"),
    }
    if mode in profiles:
        if sandbox != "danger-full-access":
            raise ValueError("Existing host sandbox cannot be relaxed")
        access, approval, reviewer = profiles[mode]
        params.update(
            sandboxPolicy={"type": access, "networkAccess": False},
            approvalPolicy=approval,
            approvalsReviewer=reviewer,
        )
        if mode == "plan" and "input" in params:
            params["input"] = [
                {
                    "type": "text",
                    "text": "Plan mode: inspect and propose a plan only. Do not modify files or take external actions.",
                },
                *params["input"],
            ]
        owner._composer_restricted = True
    elif mode != "default":
        if mode not in ("read", "read-net", "workspace", "workspace-net"):
            raise ValueError("Invalid shell profile")
        if sandbox != "danger-full-access":
            raise ValueError(
                "Keep the existing host sandbox. Cannot replace managed limits."
            )
        params["sandboxPolicy"] = {
            "type": "readOnly" if mode.startswith("read") else "workspaceWrite",
            "networkAccess": mode.endswith("-net"),
        }
        owner._composer_restricted = True
    elif getattr(owner, "_composer_restricted", False):
        # Restore only the original unrestricted host profile after explicit reset.
        if sandbox != "danger-full-access":
            raise ValueError("Managed sandbox changed. Restart the runner.")
        params.update(
            sandboxPolicy={"type": "dangerFullAccess"}, approvalPolicy="never"
        )
        owner._composer_restricted = False
    extended = prefs.get("extended", {}).get(model)
    if extended:
        if extended not in ("max", "ultra", "persistent"):
            raise ValueError("Unknown Codex effort")
        params["effort"] = extended
        owner._composer_extended = True
    elif getattr(owner, "_composer_extended", False):
        params["effort"] = original_effort or owner._default_effort
        owner._composer_extended = False


# The composer's permission choices, as Claude Code permission modes.
CLAUDE_PERMISSION_MODES = {
    "manual": "default",
    "acceptEdits": "acceptEdits",
    "plan": "plan",
    "auto": "auto",
    "dontAsk": "dontAsk",
    "default": "bypassPermissions",
    # Older shell profiles, mapped to the closest mode that is no looser.
    "read": "default",
    "read-net": "default",
    "workspace": "acceptEdits",
    "workspace-net": "acceptEdits",
}


def claude_permission_mode(fallback, arguments=None, folder=None):
    """Return the permission mode chosen for this conversation, or *fallback*.

    An unreadable choice raises, so a turn never runs looser than the user set it.
    """
    import json
    import re
    import sys
    from pathlib import Path

    args = sys.argv if arguments is None else arguments
    if "--conversation-id" not in args:
        return fallback
    sid = args[args.index("--conversation-id") + 1].replace("-", "")
    if not re.fullmatch("[a-f0-9]{32}", sid):
        return fallback
    path = (folder or Path.home() / ".omnigent" / "composer-settings") / (sid + ".json")
    if not path.exists():
        return fallback
    mode = json.loads(path.read_text(encoding="utf8")).get("mode")
    if mode is None:
        return fallback
    if mode not in CLAUDE_PERMISSION_MODES:
        raise ValueError(f"Unknown permission choice {mode!r}")
    return CLAUDE_PERMISSION_MODES[mode]


def inherit_composer_settings(source, child, *, permission_only=False, folder=None):
    """Give a conversation started from *source* the same local choices.

    Without this a side chat or sub-agent of a restricted session would fall back
    to the default permission, which is looser. A choice already made for *child*
    is kept.
    """
    import json
    import re
    from pathlib import Path

    names = [str(value).replace("-", "") for value in (source, child)]
    if not all(re.fullmatch("[a-f0-9]{32}", name) for name in names):
        return
    folder = folder or Path.home() / ".omnigent" / "composer-settings"
    origin, target = (folder / (name + ".json") for name in names)
    if not origin.exists() or target.exists():
        return
    prefs = json.loads(origin.read_text(encoding="utf8"))
    if permission_only:
        prefs = {key: prefs[key] for key in ("mode",) if key in prefs}
    if prefs:
        with target.open("x", encoding="utf8") as stream:
            json.dump(prefs, stream)
