"""Run the public CLI against a loopback Chat Completions test double."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest


class CliTest(unittest.TestCase):
    def test_http_repair(self):
        requests = []
        actions = iter([
            ("plan", {"steps": ["Inspect"]}),
            ("advance", {}),
            ("finish", {"summary": "Too soon"}),
            ("replace_text", {"path": "app.py", "old": "False", "new": "True"}),
            ("advance", {}),
            ("finish", {"summary": "Done"}),
        ])

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, data))
                name, args = next(actions)
                message = {"content": json.dumps({"tool": name, "arguments": args})}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": message}]}).encode())

        with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory() as temp:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            root = Path(temp)
            (root / "app.py").write_text("assert False\n")
            script = Path(__file__).resolve().parents[1] / "agent.py"
            env = dict(os.environ, SWE_MODEL="fake", SWE_API_KEY="", NO_PROXY="*",
                       SWE_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1")
            try:
                proc = subprocess.run(
                    [sys.executable, str(script), "--task", "Fix app", "--trace",
                     "events.jsonl", "--verify", "python", "-B", "app.py"],
                    env=env, cwd=root, text=True, input="y\ny\ny\n",
                    capture_output=True, timeout=20)
            finally:
                server.shutdown()
                worker.join()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Verified:", proc.stdout)
            self.assertEqual(requests[0][0], "/v1/chat/completions")
            feedback = requests[3][1]["messages"][-1]["content"]
            self.assertEqual(json.loads(feedback)["result"]["exit"], 1)
            events = (root / "events.jsonl").read_text().splitlines()
            self.assertEqual(json.loads(events[-1])["exit"], 0)
            self.assertEqual((root / "app.py").read_text(), "assert True\n")
