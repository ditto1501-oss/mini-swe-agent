"""Reproducible repair tasks with checks outside the editable fixture."""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile

from agent import chat, confirm
from mini_swe.core import solve
from mini_swe.tools import command

CASES = {
    "boundary": ("Return True for adults aged 18 and over.",
                 "def adult(age): return age > 18", "> 18", ">= 18",
                 "assert adult(18) and adult(21) and not adult(17)"),
    "empty": ("Return the first item or None if the list is empty.",
              "def first(xs): return xs[0]", "xs[0]", "xs[0] if xs else None",
              "assert first([]) is None and first([0, 1]) == 0"),
    "order": ("Remove duplicates preserving the first occurrence order.",
              "def unique(xs): return sorted(set(xs))", "sorted(set(xs))",
              "list(dict.fromkeys(xs))",
              "assert unique([3,1,3,2]) == [3,1,2] and unique([]) == []"),
}


def replay(old, new):
    # Deliberately finish too early to test verifier-driven recovery.
    actions = iter([
        ("plan", {"steps": ["Inspect solution.py"]}),
        ("read_file", {"path": "solution.py"}),
        ("advance", {}), ("finish", {"summary": "Initial attempt"}),
        ("replace_text", {"path": "solution.py", "old": old, "new": new}),
        ("advance", {}), ("finish", {"summary": "Patched"}),
    ])

    def model(messages):
        tool, arguments = next(actions)
        return json.dumps({"tool": tool, "arguments": arguments})
    return model


def evaluate(name, live=False):
    task, source, old, new, checks = CASES[name]
    verify = ["python", "-B", "-c", "from solution import *\n" + checks]
    events = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root / "solution.py").write_text(source + "\n", encoding="utf-8")
        baseline = command(root, verify, lambda *_: True)
        expected = "IndexError" if name == "empty" else "AssertionError"
        if baseline["exit"] != 1 or expected not in baseline["stderr"]:
            raise RuntimeError("Invalid fixture: " + name)
        model = chat if live else replay(old, new)
        approve = confirm if live else lambda *_: True
        outcome = "passed"
        try:
            solve("Fix solution.py. " + task, root, model, approve,
                  verify=verify, trace=events.append)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            outcome = type(exc).__name__
        return {"case": name, "result": outcome, "turns": len(events),
                "checks": [e["exit"] for e in events
                           if e["tool"] == "finish" and "exit" in e]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use configured model with manual approval")
    options = parser.parse_args()
    results = []
    for case in CASES:
        if options.live:
            results.append(evaluate(case, True))
        else:
            with redirect_stdout(io.StringIO()):
                results.append(evaluate(case))
    passed = sum(row["result"] == "passed" for row in results)
    print(json.dumps({"mode": "live" if options.live else "replay",
                      "passed": passed, "total": len(results), "cases": results}, indent=2))
    return int(passed != len(results))


if __name__ == "__main__":
    raise SystemExit(main())
