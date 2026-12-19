import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import benchmark
from mini_swe.core import solve
from mini_swe.tools import command, execute


def allow(*_):
    return True


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "app.py"
        self.args = {"path": "app.py", "old": "bad", "new": "good"}

    def test_replay_requires_real_failure_and_success(self):
        for case in benchmark.CASES:
            with self.subTest(case=case):
                result = benchmark.evaluate(case)
                self.assertEqual(result["checks"], [1, 0])
                self.assertEqual(result["result"], "passed")

    def test_unique_match(self):
        for text in ["missing", "bad bad"]:
            self.file.write_text(text)
            with self.assertRaises(ValueError):
                execute(self.root, "replace_text", self.args, allow)
            self.assertEqual(self.file.read_text(), text)

    def test_preserves_crlf(self):
        self.file.write_bytes(b"bad\r\n")
        execute(self.root, "replace_text", self.args, allow)
        self.assertEqual(self.file.read_bytes(), b"good\r\n")

    def test_concurrent_change(self):
        self.file.write_text("bad")

        def approve(_, args):
            self.assertIn("+good", args["diff"])
            self.file.write_text("other edit")
            return True

        with self.assertRaises(RuntimeError):
            execute(self.root, "replace_text", self.args, approve)
        self.assertEqual(self.file.read_text(), "other edit")

    def test_large_output(self):
        result = command(self.root, ["python", "-c", "print('X'*200000+'END')"], allow)
        self.assertTrue(result["stdout"].endswith("END\n"))
        self.assertLess(len(result["stdout"]), 3100)

    def test_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            command(self.root, ["python", "-c", "import time; time.sleep(10)"],
                    allow, timeout=0.1)

    def test_denied_verification_cannot_finish(self):
        steps = iter([("plan", {"steps": ["sensitive"]}), ("advance", {}),
                      ("finish", {"summary": "sensitive"})])
        events = []

        def model(_):
            tool, args = next(steps)
            return json.dumps({"tool": tool, "arguments": args})

        with self.assertRaisesRegex(RuntimeError, "limit"):
            solve("sensitive", self.root, model, lambda *_: False, 3,
                  verify=["python", "-V"], trace=events.append)
        self.assertTrue(events[-1]["error"])
        self.assertNotIn("sensitive", json.dumps(events))
