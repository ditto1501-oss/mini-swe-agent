import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent


class Tests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()

    def tool(self, name, **args):
        return agent.execute(self.root, name, args, lambda *_: True)

    def test_repair(self):
        self.assertEqual(agent.demo(), "Repair verified.")

    def test_parser(self):
        for raw in ["x", "[]", '{"tool":"oops","arguments":{}}',
                    '{"tool":"run","arguments":{"argv":"ls"}}',
                    '{"tool":"read_file","arguments":{}}']:
            with self.assertRaises(ValueError):
                agent.parse(raw)

    def test_paths(self):
        for path in ["../escape", ".env.local", ".git/config", str(self.root)]:
            with self.assertRaises(ValueError):
                self.tool("write_file", path=path, content="x")

    def test_symlink(self):
        try:
            (self.root / "link").symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(ValueError):
            self.tool("read_file", path="link/file")

    def test_files(self):
        self.tool("write_file", path="src/x", content="one\ntwo")
        self.assertEqual(self.tool("read_file", path="src/x"), "one\ntwo")
        self.assertEqual(self.tool("search", query="two"), ["src/x:2: two"])

    def test_denied(self):
        for tool, args in [("write_file", {"path": "x", "content": "x"}),
                           ("run", {"argv": ["python", "-V"]})]:
            with self.assertRaises(PermissionError):
                agent.execute(self.root, tool, args, lambda *_: False)
        self.assertFalse((self.root / "x").exists())

    def test_command(self):
        code = "import sys; print(1); print(2, file=sys.stderr); sys.exit(3)"
        self.assertEqual(self.tool("run", argv=["python", "-c", code]),
                         {"exit": 3, "stdout": "1\n", "stderr": "2\n"})

    def test_limit_and_feedback(self):
        history = []

        def model(messages):
            history.append(messages[-1]["content"])
            return "bad"

        with self.assertRaisesRegex(RuntimeError, "limit"):
            agent.solve("test", self.root, model, None, 2)
        self.assertEqual(len(history), 2)
        self.assertIn("error", json.loads(history[-1])["result"])

    @patch("agent.urllib.request.urlopen")
    def test_chat(self, send):
        send.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"ok"}}]}')
        with patch.dict(os.environ, SWE_MODEL="test", SWE_BASE_URL="http://localhost/v1"):
            self.assertEqual(agent.chat([]), "ok")
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "http://localhost/v1/chat/completions")
        self.assertEqual(json.loads(request.data)["model"], "test")
