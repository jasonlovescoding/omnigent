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
