"""Minimal single-agent loop. Only use with disposable, trusted workspaces."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import urllib.request


from mini_swe.core import parse, solve
from mini_swe.tools import execute


def chat(messages):
    url = os.environ["SWE_BASE_URL"].rstrip("/") + "/chat/completions"
    payload = {"model": os.environ["SWE_MODEL"], "messages": messages}
    headers = {"Content-Type": "application/json"}
    if os.getenv("SWE_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["SWE_API_KEY"]
    request = urllib.request.Request(url, json.dumps(payload).encode(), headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read(1000001)
        if len(body) > 1000000:
            raise ValueError("Model response exceeds 1 MB")
        content = json.loads(body)["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise ValueError("Expected a text response")
    return content


def confirm(name, args):
    if name == "edit":
        print("Edit", ascii(args["path"]))
        for line in args["diff"].splitlines():
            print(ascii(line)[1:-1])
    else:
        print(json.dumps({name: args}, ensure_ascii=True))
    return input("Allow this action? [y/N] ").strip().lower() == "y"


def demo():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "calc.py").write_text("def add(a, b): return a - b\n", encoding="utf-8")
        (root / "check.py").write_text(
            "from calc import add\nassert add(2, 3) == 5\n", encoding="utf-8")
        run = ("run", {"argv": ["python", "-B", "check.py"]})
        script = iter([
            ("plan", {"steps": ["Find and reproduce", "Repair and verify"]}),
            ("search", {"query": "def add"}),
            ("read_file", {"path": "calc.py"}), run, ("advance", {}),
            ("write_file", {"path": "calc.py", "content": "def add(a, b): return a + b\n"}),
            run, ("advance", {}), ("finish", {"summary": "Repair verified."})])
        exits = []

        def scripted(messages):
            if len(messages) > 2:
                result = json.loads(messages[-1]["content"])["result"]
                if isinstance(result, dict) and "exit" in result:
                    exits.append(result["exit"])
                    print("Test exit:", result["exit"])
                elif isinstance(result, dict) and "error" in result:
                    raise RuntimeError(result["error"])
            tool, args = next(script)
            return json.dumps({"tool": tool, "arguments": args})

        summary = solve("Fix add", root, scripted, lambda *_: True)
        if exits != [1, 0]:
            raise RuntimeError("Expected failing then passing tests")
        return summary


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--task")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--max-steps", type=int, default=20)
    parser.add_argument("--trace", type=Path, help="Create a new JSONL metadata file")
    parser.add_argument("--verify", nargs=argparse.REMAINDER, help="Final check, e.g. python check.py")
    options = parser.parse_args()
    if options.verify == []:
        parser.error("Verification requires a command")
    if options.demo and (options.trace or options.verify):
        parser.error("Trace and verification require --task")
    if options.max_steps < 1:
        parser.error("Step limit must be positive")
    try:
        if options.demo:
            print(demo())
        else:
            print("Workspace:", repr(str(options.root.resolve())))
            from contextlib import nullcontext
            with (options.trace.open("x", encoding="utf-8") if options.trace
                  else nullcontext()) as log:
                def record(event):
                    if log:
                        print(json.dumps(event), file=log, flush=True)

                summary = solve(options.task, options.root, chat, confirm,
                                options.max_steps, verify=options.verify, trace=record)
            print("Verified:" if options.verify else "Unverified model report:", ascii(summary))
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, TypeError, EOFError) as exc:
        sys.exit("Agent stopped: " + ascii(str(exc)))


if __name__ == "__main__":
    main()
