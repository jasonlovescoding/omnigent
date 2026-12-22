"""Per-conversation permission and effort choices of Codex turns."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from omnigent.inner.composer_settings import apply_composer_turn


class ComposerTests(unittest.TestCase):
    def test_scope_and_restore(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            owner = SimpleNamespace(_default_effort="low")

            def run(sid="a" * 32, model="gpt-6.3-astra", sandbox="danger-full-access"):
                params = {}
                apply_composer_turn(
                    owner,
                    params,
                    model,
                    sandbox,
                    None,
                    ["--conversation-id", sid],
                    home,
                )
                return params

            path = home / ("a" * 32 + ".json")
            self.assertEqual(run(), {})
            for mode in ("read", "read-net", "workspace", "workspace-net"):
                path.write_text(
                    json.dumps(
                        {"mode": mode, "extended": {"gpt-6.3-astra": "persistent"}}
                    )
                )
                self.assertEqual(run(sid="b" * 32), {})
                with self.assertRaises(ValueError):
                    run(sandbox="read-only")
                value = run()
                self.assertEqual(value["effort"], "persistent")
                self.assertEqual(
                    value["sandboxPolicy"]["networkAccess"], mode.endswith("-net")
                )
                self.assertEqual(
                    value["sandboxPolicy"]["type"],
                    "readOnly" if mode.startswith("read") else "workspaceWrite",
                )
                self.assertEqual(run(model="gpt-6.2-sol")["effort"], "low")
            path.write_text('{"mode":"default"}')
            self.assertEqual(
                run(),
                {
                    "sandboxPolicy": {"type": "dangerFullAccess"},
                    "approvalPolicy": "never",
                },
            )
            self.assertEqual(run(), {})

    def test_presets(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            sid = "b" * 32
            for name, (sandbox, policy, reviewer) in {
                "auto": ("workspaceWrite", "on-request", "auto_review"),
                "manual": ("readOnly", "on-request", "user"),
                "acceptEdits": ("workspaceWrite", "on-request", "user"),
                "dontAsk": ("workspaceWrite", "never", "user"),
                "plan": ("readOnly", "never", "user"),
            }.items():
                (home / (sid + ".json")).write_text(json.dumps({"mode": name}))
                out = {"input": []}
                apply_composer_turn(
                    SimpleNamespace(),
                    out,
                    None,
                    "danger-full-access",
                    None,
                    ["--conversation-id", sid],
                    home,
                )
                self.assertEqual(
                    (
                        out["sandboxPolicy"]["type"],
                        out["approvalPolicy"],
                        out["approvalsReviewer"],
                    ),
                    (sandbox, policy, reviewer),
                )
                self.assertEqual(bool(out["input"]), name == "plan")

    def test_a_started_conversation_keeps_the_permission(self):
        from omnigent.inner.composer_settings import inherit_composer_settings

        source, fork, child = "a" * 32, "b" * 32, "c" * 32
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            inherit_composer_settings(source, fork, folder=home)
            self.assertFalse((home / f"{fork}.json").exists())
            prefs = {"mode": "plan", "extended": {"gpt-6.3-astra": "max"}}
            (home / f"{source}.json").write_text(json.dumps(prefs))
            inherit_composer_settings(source, fork, folder=home)
            inherit_composer_settings(source, child, permission_only=True, folder=home)
            read = lambda name: json.loads((home / f"{name}.json").read_text())  # noqa: E731
            self.assertEqual(read(fork), prefs)
            self.assertEqual(read(child), {"mode": "plan"})
            (home / f"{source}.json").write_text(json.dumps({"mode": "default"}))
            inherit_composer_settings(source, child, permission_only=True, folder=home)
            self.assertEqual(read(child), {"mode": "plan"})
