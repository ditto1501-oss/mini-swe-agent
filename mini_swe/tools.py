"""Workspace tools. These checks are guardrails, not an OS sandbox."""
import difflib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading


def local(root, name):
    path = Path(name)
    if path.anchor or path.drive or ".." in path.parts:
        raise ValueError("Expected a workspace-relative path")
    target = root
    for part in path.parts:
        target = target / part
        if (part.lower() == ".git" or part.lower().startswith(".env")
                or target.is_symlink() or target.resolve() != target):
            raise ValueError("Path blocked")
    if target == root or not target.resolve().is_relative_to(root):
        raise ValueError("Path blocked")
    return target


def search(root, query):
    hits = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and d not in {"__pycache__", "node_modules", "venv"}
                         and not (Path(folder) / d).is_symlink())
        for file in sorted(files):
            path = Path(folder) / file
            if file.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if query in rel:
                hits.append(rel)
            if path.stat().st_size <= 100000:
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except UnicodeError:
                    continue
                for i, line in enumerate(lines, 1):
                    if query in line:
                        hits.append(f"{rel}:{i}: {line[:300]}")
                    if len(hits) >= 50:
                        break
            if len(hits) >= 50:
                return hits[:50]
    return hits


def command(root, argv, approve, timeout=20):
    argv = list(argv)
    if argv[0] == "python":
        argv[0] = sys.executable
    if not approve("run", {"argv": argv}):
        raise PermissionError("Command declined")
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LANG")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=os.name == "posix")
    result = {}

    def drain(stream, key):
        # Drain both pipes concurrently without retaining unbounded output.
        tail = b""
        total = 0
        with stream:
            while True:
                chunk = stream.read(8192)
                if not chunk:
                    break
                total += len(chunk)
                tail = (tail + chunk)[-3000:]
        prefix = "[truncated]\n" if total > len(tail) else ""
        result[key] = prefix + tail.decode("utf-8", "replace").replace("\r\n", "\n")

    readers = [threading.Thread(target=drain, args=(stream, key), daemon=True)
               for stream, key in [(proc.stdout, "stdout"), (proc.stderr, "stderr")]]
    for reader in readers:
        reader.start()
    try:
        result["exit"] = proc.wait(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            proc.kill()
        proc.wait()
        raise
    finally:
        for reader in readers:
            reader.join(timeout=1)
    if any(reader.is_alive() for reader in readers):
        raise RuntimeError("Command left output streams open")
    return result


def edit(path, args, approve):
    exists = path.exists()
    if exists and (not path.is_file() or path.stat().st_size > 100000):
        raise ValueError("Expected a regular file up to 100000 bytes")
    original = path.read_bytes() if exists else b""
    before = original.decode("utf-8")
    newline = "\r\n" if "\r\n" in before else "\n"
    before = before.replace("\r\n", "\n")
    if "old" in args:
        old = args["old"]
        if not old or old not in before or before.find(old) != before.rfind(old):
            raise ValueError("Old text must match exactly once")
        after = before.replace(old, args["new"], 1)
    else:
        after = args["content"]
    data = after.replace("\r\n", "\n").replace("\n", newline).encode("utf-8")
    if len(data) > 100000:
        raise ValueError("File exceeds 100000 bytes")
    if exists and original == data:
        return "Unchanged"
    lines = difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                 fromfile=args["path"], tofile=args["path"])
    diff = "".join(line if line.endswith("\n") else line + "\n[no final newline]\n"
                   for line in lines)
    if not approve("edit", {"path": args["path"], "diff": diff}):
        raise PermissionError("Write declined")
    if path.is_symlink() or path.exists() != exists or (exists and path.read_bytes() != original):
        raise RuntimeError("File changed during approval")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            if exists:
                shutil.copymode(path, temp)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return "Saved"


def execute(root, name, args, approve):
    root = root.resolve()
    if name == "search":
        return search(root, args["query"])
    if name == "run":
        return command(root, args["argv"], approve)
    path = local(root, args["path"])
    if name == "read_file":
        if not path.is_file() or path.stat().st_size > 100000:
            raise ValueError("Expected an existing file up to 100000 bytes")
        text = path.read_text(encoding="utf-8")
        if len(text) > 12000:
            raise ValueError("File too long. Use search and replace_text.")
        return text
    if name in ("write_file", "replace_text"):
        return edit(path, args, approve)
    raise ValueError("Unknown action")
