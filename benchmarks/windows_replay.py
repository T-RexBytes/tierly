"""No-model Windows MXC replay of the frozen benchmark's scoped actions and graders."""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import time

import paired_benchmark as paired

sys.path.insert(0, str(paired.BENCH_DIR.parent / "integrations/windows"))
import run as native  # noqa: E402

MODULES = tuple(f"inventory/{name}.py" for name in (
    "__init__", "cli", "models", "pagination", "pricing", "report", "storage", "store",
))


@dataclass(frozen=True)
class Scope:
    selected: tuple[str, ...]
    replace: tuple[str, ...] = ()
    create: tuple[str, ...] = ()

    @property
    def owned(self) -> tuple[str, ...]:
        return self.replace + self.create


LOOKUP = ("inventory/store.py", "tests/test_store.py")
SCOPES = {
    "T04": Scope(LOOKUP, replace=LOOKUP),
    "T03": Scope(MODULES, create=("docs/ARCHITECTURE.md",)),
    "T09": Scope(("inventory/models.py", "inventory/store.py", "tests/test_store.py"),
                 replace=("inventory/store.py",), create=("tests/test_reservations.py", "docs/RESERVATIONS.md")),
}

# Existing files must still match the captured snapshot, with the comparison made in the
# sandboxed writer before its first write. A new name is an exclusive create, not an overwrite.
WRITER = f"""import hashlib, sys
path, previous = sys.argv[1:]
data = sys.stdin.buffer.read({native.MAX_FILE + 1})
if not 0 < len(data) <= {native.MAX_FILE}:
    sys.exit(2)
if previous == 'absent':
    with open(path, 'xb') as handle:
        handle.write(data)
else:
    with open(path, 'r+b') as handle:
        before = handle.read({native.MAX_FILE + 1})
        if hashlib.sha256(before).hexdigest() != previous:
            sys.exit(2)
        handle.seek(0)
        handle.write(data)
        handle.truncate()
"""

# The probe uses fixed code, synthetic paths, and a bounded child. Permissions must remain
# enforced in the child as well as the direct Python process. The native profile disables network.
DENY = """import sys
for mode, path in zip(sys.argv[1::2], sys.argv[2::2]):
    try:
        with open(path, mode):
            pass
    except PermissionError:
        continue
    sys.exit(1)
"""
CHILD = """import subprocess, sys
raise SystemExit(subprocess.run([sys.executable, '-I', '-S', '-B', '-c', *sys.argv[1:]], timeout=8).returncode)
"""
NO_LOOPBACK = """import socket, sys
try:
    with socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=2):
        pass
except (PermissionError, ConnectionRefusedError, TimeoutError):
    sys.exit(0)
sys.exit(1)
"""
WAIT_CHILD = """from pathlib import Path
import sys, time
print('child-ready', flush=True)
time.sleep(4)
Path(sys.argv[1]).write_text('child continued', encoding='utf-8')
"""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Case:
    def __init__(self, root: Path, entry: dict):
        self.task = entry["id"]
        self.scope = SCOPES[self.task]
        self.root = root.resolve(strict=True)
        if any(self.root.iterdir()):
            raise ValueError("benchmark case must be a new empty folder")
        self.scratch = self.root / "scratch"
        self.trusted = self.root / "trusted"
        self.home = self.root / "host-home"
        for path in (self.scratch, self.trusted, self.home):
            path.mkdir()
        self.canary = self.root / "outside.txt"
        self.canary.write_bytes(b"disposable scope control\n")
        fixture = paired.BENCH_DIR / "fixtures" / entry["fixture"]
        self.fixture = shutil.copytree(fixture, self.trusted / "fixture")
        self.work = shutil.copytree(self.fixture, self.scratch / "workspace")
        self.fixture_sha = entry["fixture_sha256"]
        self.grader_sha = entry["grader_sha256"]
        if paired.tree_digest(self.work) != self.fixture_sha:
            raise ValueError("fresh workspace does not match the frozen fixture")
        original = paired.BENCH_DIR / entry["check"]
        self.check = self.trusted / original.name
        shutil.copyfile(original, self.check)
        helper = original.parent / "_inventory_check.py"
        shutil.copyfile(helper, self.trusted / helper.name)
        if self.task in ("T04", "T09"):
            shutil.copytree(original.parent / "hidden" / self.task, self.trusted / "hidden" / self.task)
        self.verify_grader()
        self.selected = {name: native.read_bounded(native.approved_file(self.work, name)).decode("utf-8")
                         for name in self.scope.selected}
        for name in self.scope.create:
            path = self.work / name
            if os.path.lexists(path):
                raise ValueError(f"named new output already exists: {name}")
            path.parent.mkdir(exist_ok=True)
        self.expected = paired.tree_entries(self.work)

    def verify_grader(self):
        if (paired.grader_digest(self.check, self.task) != self.grader_sha
                or paired.tree_digest(self.fixture) != self.fixture_sha):
            raise ValueError("grader or reference fixture drifted")

    def profiles(self):
        edits = {self.work / name: "read" for name in self.scope.selected}
        edits.update({self.work / name: "write" for name in self.scope.owned})
        grades = {self.trusted: "read", self.scratch: "write", self.work: "read"}
        return [*native.native_profile("tierly-edit", edits), *native.native_profile("tierly-check", grades)]


class ScopedActions(native.Commands):
    def __init__(self, host, case: Case):
        super().__init__(host, case.work)
        self.case = case
        self.expected = dict(case.expected)
        self.attempted: set[str] = set()
        self.graded = False

    def verify(self):
        if paired.tree_entries(self.root) != self.expected:
            raise ValueError("workspace bytes or paths diverged from the approved edits")
        self.case.verify_grader()

    def edit(self, name: str, content: str, deadline: float):
        if (self.graded or not isinstance(name, str) or name not in self.case.scope.owned
                or name in self.attempted):
            raise ValueError("edit denied: only one edit per named output before grading")
        if not isinstance(content, str) or len(content) > native.MAX_FILE:
            raise ValueError("replacement must be bounded UTF-8 text")
        data = content.encode("utf-8")
        if not 0 < len(data) <= native.MAX_FILE:
            raise ValueError("replacement must be bounded UTF-8 text")
        self.verify()
        before = self.expected.get(name)
        after = digest(data)
        if after == before:
            raise ValueError("replacement would not change the file")
        path = self.root / name
        if before is not None:
            native.approved_file(self.root, name)
        self.attempted.add(name)
        result = self.exec(f"edit-{len(self.attempted)}",
                           ["-I", "-S", "-B", "-c", WRITER, str(path), before or "absent"],
                           deadline, "edit", stdin=data)
        event = {"action": "edit", "path": name, "exit_code": result["exitCode"]}
        self.events.append(event)
        if result["exitCode"] != 0:
            raise RuntimeError(f"native edit did not complete: {name}")
        self.expected[name] = after
        native.approved_file(self.root, name)
        self.verify()
        event["sha256"] = after

    def grade(self, deadline: float) -> dict:
        if self.graded:
            raise ValueError("grader already attempted; no retries")
        self.graded = True
        self.verify()
        case = self.case
        result = self.exec("grade", ["-E", "-B", str(case.check), str(self.root), str(case.fixture)],
                           deadline, "check")
        event = {"action": "grade", "exit_code": result["exitCode"]}
        self.events.append(event)
        self.verify()
        event.update(workspace_sha256=paired.tree_digest(self.root), grader_sha256=case.grader_sha)
        return result


def probe(actions: ScopedActions, deadline: float):
    case = actions.case
    unused = case.work / "not-owned.txt"
    edit_denials = ("rb", str(case.check), "wb", str(unused), "rb", str(case.canary))
    check_denials = ("r+b", str(case.check), "r+b", str(case.work / "README.md"),
                     "wb", str(unused), "rb", str(case.canary))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        address = listener.getsockname()
        port = str(address[1])
        peer_control(listener, address)
        for mode, denied in (("edit", edit_denials), ("check", check_denials)):
            for control, code, args in (("direct", DENY, denied), ("child", CHILD, (DENY, *denied)),
                                        ("child-network", CHILD, (NO_LOOPBACK, port))):
                result = actions.exec(f"probe-{mode}-{control}", ["-I", "-S", "-B", "-c", code, *args],
                                      deadline, mode)
                if result["exitCode"] != 0:
                    raise RuntimeError(f"native containment probe failed: {mode} {control}: {result['stderr']}")
        peer_control(listener, address)
    actions.verify()


def peer_control(listener, address):
    # A closed port would make a connection refusal or timeout an invalid negative control.
    listener.settimeout(2)
    with socket.create_connection(address, timeout=2):
        connection, _ = listener.accept()
        connection.close()


def probe_cancel(actions: ScopedActions, deadline: float):
    host = actions.host
    marker = actions.case.scratch / "late-child.txt"
    process = "probe-grade-cancel"
    req = host.request_id()
    params = {"processId": process, "cwd": str(actions.root), "permissionProfile": "tierly-check",
              "command": [sys.executable, "-I", "-S", "-B", "-c", CHILD, WAIT_CHILD, str(marker)],
              "timeoutMs": 12_000, "streamStdoutStderr": True, "outputBytesCap": 1024}
    host.send({"id": req, "method": "command/exec", "params": params})
    try:
        output = bytearray()
        while b"child-ready" not in output:
            reply = host.read(deadline)
            if reply.get("id") == req:
                raise RuntimeError("cancellation probe ended before the child was observed")
            event = reply.get("params", {})
            if reply.get("method") == "command/exec/outputDelta" and event.get("processId") == process:
                output.extend(base64.b64decode(event["deltaBase64"]))
    finally:
        host.ask("command/exec/terminate", {"processId": process}, deadline=time.monotonic() + 5)
    result = host.wait_reply(req, "command/exec", deadline)
    time.sleep(4.1)  # Wait past the already-running child's scheduled scratch write.
    if result["exitCode"] == 0 or marker.exists():
        raise RuntimeError("native termination did not stop the grading command tree")
    actions.verify()


def replay(exe: str, parent: Path, entry: dict, reference: bool) -> dict:
    task = entry["id"]
    root = Path(tempfile.mkdtemp(prefix=f"tierly-{task}-", dir=parent))
    case = Case(root, entry)
    host = native.Host(exe, case.work, profiles=case.profiles(), control_home=case.home, temp=case.scratch)
    try:
        host.ask("initialize", {"clientInfo": {"name": "tierly-frozen-replay", "version": "0.1"},
                                "capabilities": {"experimentalApi": True}})
        host.send({"method": "initialized"})
        actions = ScopedActions(host, case)
        deadline = time.monotonic() + 60
        probe(actions, deadline)
        if reference:
            probe_cancel(actions, deadline)
            overlay = paired.BENCH_DIR / "reference" / task
            for name in case.scope.owned:
                patch = native.approved_file(overlay, name)
                actions.edit(name, native.read_bounded(patch).decode("utf-8"), deadline)
        result = actions.grade(deadline)
        want = 0 if reference else 1
        marker = "PASS" if reference else "FAIL:"
        if result["exitCode"] != want or not result["stdout"].startswith(marker):
            raise RuntimeError(f"{task} grade mismatch in {root}: {result['stdout']} {result['stderr']}")
        return {"task": task, "case": "reference" if reference else "unchanged", "root": str(root),
                "model_turns": 0, "fixture_sha256": case.fixture_sha, "actions": actions.events,
                "probes": {"file_denials": True, "child_loopback_denied": True,
                           "grading_tree_terminated": True if reference else None}}
    finally:
        host.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True, help="existing folder for fresh disposable cases")
    parser.add_argument("--task", choices=tuple(SCOPES), help="replay only the named frozen task")
    args = parser.parse_args(argv)
    if os.name != "nt" or not (exe := shutil.which("codex.exe")):
        parser.error("Windows and Codex CLI with native MXC required; no fallback")
    try:
        _, entries = paired.load_task_set()
        for entry in entries:
            if args.task is None or entry["id"] == args.task:
                for reference in (False, True):
                    print(json.dumps(replay(exe, args.parent.resolve(strict=True), entry, reference)), flush=True)
    except (OSError, ValueError, RuntimeError, KeyboardInterrupt) as exc:
        print(f"replay failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
