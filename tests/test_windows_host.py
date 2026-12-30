"""Offline checks for the optional host. CI never starts a model server."""

from __future__ import annotations

import base64
import hashlib
from collections import deque
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations/windows"))
import run as bridge  # noqa: E402


@pytest.mark.parametrize("request_text", ["Review this", 'Quote: "Use Tierly: edit"', "Use Tierly: "])
@pytest.mark.parametrize("flags", [[], ["--execute"]])
def test_normal_request_never_starts_host_or_reads_config(request_text, flags, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("must not start host or consult config")

    monkeypatch.setattr(bridge, "Host", forbidden)
    monkeypatch.setattr(bridge.route, "load_config", forbidden)
    monkeypatch.setattr(bridge, "approved_file", forbidden)
    assert bridge.main([*flags, request_text]) == 0
    assert '"status": "not_activated"' in capsys.readouterr().out


def test_activation_without_execute_never_starts_host_or_reads_config(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("must not start host or consult config")

    monkeypatch.setattr(bridge, "Host", forbidden)
    monkeypatch.setattr(bridge.route, "load_config", forbidden)
    monkeypatch.setattr(bridge, "approved_file", forbidden)
    with pytest.raises(SystemExit) as error:
        bridge.main(["--workspace", ".", "--owned", "owned.py", "--check", "check.py",
                     "--master", "master", "--worker", "worker", "Use Tierly: Propose a change."])
    assert error.value.code == 2
    assert "require --execute" in capsys.readouterr().err


@pytest.fixture()
def files(tmp_path):
    root = tmp_path.resolve()
    source, check = root / "owned.py", root / "check.py"
    source.write_bytes(b"value = 1\n")
    check.write_text("from owned import value\nassert value == 2\n", encoding="utf-8")
    return root, source, check


@pytest.mark.parametrize("path", ["../owned.py", "C:owned.py", "C:/owned.py", "owned.py:stream", "/owned.py"])
def test_approved_path_rejects_escape(files, path):
    with pytest.raises(ValueError, match="relative paths"):
        bridge.approved_file(files[0], path)


def test_approved_path_rejects_hardlinks(files):
    root, source, _ = files
    linked = root / "alias.py"
    linked.hardlink_to(source)
    with pytest.raises(ValueError, match="unlinked file"):
        bridge.approved_file(root, "owned.py")


class Native:
    def __init__(self, exits=(), *, apply_edits=True):
        self.exits = iter(exits)
        self.calls = []
        self.apply_edits = apply_edits

    def request_id(self):
        return 1

    def send(self, msg):
        self.calls.append((msg["method"], msg["params"]))

    def wait_reply(self, req, method, deadline):
        assert req == 1 and method == "command/exec"
        exit_code = next(self.exits)
        if exit_code == 0 and self.apply_edits:
            edit, stdin = self.calls[-2:]
            assert edit[0] == "command/exec" and stdin[0] == "command/exec/write"
            Path(edit[1]["command"][-1]).write_bytes(base64.b64decode(stdin[1]["deltaBase64"]))
        return {"exitCode": exit_code}

    def ask(self, method, params, *, deadline):
        self.calls.append((method, params))
        return {"exitCode": next(self.exits)} if method == "command/exec" else {}


@pytest.mark.parametrize(("tool", "args"), [
    ("shell", {"command": "echo unauthorized"}),
    ("run_check", {}),
    ("edit_owned", {"path": "other.py", "content": "changed"}),
    ("edit_owned", {"content": "x" * (bridge.MAX_FILE + 1)}),
    ("edit_owned", {"content": "value = 1\n"}),
])
def test_action_denials_never_start_native_process(files, tool, args):
    host = Native()
    actions = bridge.Actions(host, *files)
    with pytest.raises(ValueError):
        actions.call(tool, args, time.monotonic() + 10)
    assert host.calls == []


def test_edit_and_check_use_fixed_profiles_and_argv(files):
    root, source, check = files
    host = Native([0, 0])
    actions = bridge.Actions(host, *files)
    end = time.monotonic() + 10
    assert actions.call("edit_owned", {"content": "value = 2\n"}, end) == 0
    with pytest.raises(ValueError, match="denied"):
        actions.call("run_check", {"command": "not approved"}, end)
    assert actions.call("run_check", {}, end) == 0
    with pytest.raises(ValueError, match="denied"):
        actions.call("run_check", {}, end)
    edit, test = [params for method, params in host.calls if method == "command/exec"]
    assert edit["cwd"] == test["cwd"] == str(root)
    assert edit["permissionProfile"] == "tierly-edit" and edit["command"][-1] == str(source)
    assert edit["streamStdin"] is True and "value = 2" not in " ".join(edit["command"])
    assert host.calls[1] == ("command/exec/write", {"processId": "edit_owned", "closeStdin": True,
        "deltaBase64": base64.b64encode(b"value = 2\n").decode("ascii")})
    assert test["permissionProfile"] == "tierly-check" and test["command"] == [sys.executable, "-I", "-S", "-B", str(check)]
    assert test["streamStdin"] is False
    assert 0 < test["timeoutMs"] <= 10_000
    digest = hashlib.sha256(b"value = 2\n").hexdigest()
    assert actions.events == [
        {"action": "edit_owned", "exit_code": 0, "owned_sha256": digest},
        {"action": "run_check", "exit_code": 0, "owned_sha256": digest,
         "check_sha256": hashlib.sha256(check.read_bytes()).hexdigest()},
    ]


@pytest.mark.parametrize("name", ["owned", "check"])
def test_oversized_approved_input_rejected_before_any_action(files, name):
    root, owned, check = files
    (owned if name == "owned" else check).write_bytes(b"x" * (bridge.MAX_FILE + 1))
    host = Native()
    with pytest.raises(ValueError, match="input limit"):
        bridge.Actions(host, root, owned, check)
    assert host.calls == []


def test_optional_host_requires_matching_install(files):
    root = files[0]
    target = root / ".agents/skills/tierly"
    shutil.copytree(bridge.SKILL_DIR, target)
    assert bridge.installed_skill(root) == target / "SKILL.md"
    (target / "references/config-and-routing.md").write_text("out of date", encoding="utf-8")
    with pytest.raises(ValueError, match="differs from this checkout"):
        bridge.installed_skill(root)


def test_preflight_checks_both_profiles_without_running_checker(files):
    host = Native([0, 0])
    before = [file.read_bytes() for file in files[1:]]
    bridge.check_scope(bridge.Actions(host, *files))
    assert [params["permissionProfile"] for _, params in host.calls] == ["tierly-check", "tierly-edit"]
    assert all(params["command"][4] == "-c" for _, params in host.calls)
    assert before == [file.read_bytes() for file in files[1:]]
    # Without the sandbox, the same probe sees writable files in the read-only profile.
    command = host.calls[0][1]["command"]
    assert subprocess.run(command, capture_output=True, timeout=5).returncode == 42
    assert before == [file.read_bytes() for file in files[1:]]


@pytest.mark.parametrize(("exits", "error"), [
    ([42], "check profile did not enforce"),
    ([1100002], r"check probe failed \(exit 1100002\); file grants were not verified"),
    ([0, 1], r"edit probe failed \(exit 1\); file grants were not verified"),
    ([False], "check probe returned no valid exit code"),
])
def test_preflight_fails_closed_on_probe_failure(files, exits, error):
    host = Native(exits)
    actions = bridge.Actions(host, *files)
    with pytest.raises(RuntimeError, match=error):
        bridge.check_scope(actions)
    assert [params["processId"] for _, params in host.calls] == ["scope-check", "scope-edit"][:len(exits)]
    assert actions.events == []


@pytest.mark.parametrize("stale_after_review", [False, True])
def test_example_uses_distinct_master_and_worker_with_fixed_check(tmp_path, monkeypatch, stale_after_review):
    root = tmp_path.resolve()
    repo = bridge.SKILL_DIR.parents[1]
    for entry in (repo / "integrations/windows/example").glob("*.py"):
        shutil.copy2(entry, root / entry.name)
    owned, check = root / "labels.py", root / "check_labels.py"
    command = [sys.executable, "-I", "-S", "-B", str(check)]
    assert subprocess.run(command, capture_output=True, timeout=5).returncode != 0
    check_before = check.read_bytes()

    class ExampleHost(Native):
        def ask(self, method, params, *, deadline=None):
            if method == "model/list":
                return {"data": [{"model": model, "supportedReasoningEfforts": [{"reasoningEffort": "low"}]}
                                 for model in ("master", "worker")]}
            if method == "command/exec/write":
                owned.write_bytes(base64.b64decode(params["deltaBase64"]))
            if method == "command/exec":
                assert params["command"] == command and params["permissionProfile"] == "tierly-check"
                return {"exitCode": subprocess.run(command, capture_output=True, timeout=5).returncode}
            return super().ask(method, params, deadline=deadline)

    def fake_turn(host, model, effort, root, tools, inputs, callback, deadline, evidence):
        evidence.update(dispatched=True, terminal_status="completed", usage={"totalTokens": 10})
        assert effort == "low"
        if model == "master":
            assert [tool["name"] for tool in tools] == ["delegate_scoped"]
            assert "Host confirmed" in callback("delegate_scoped", {"brief": "Trim before lowercasing"})
            if stale_after_review:
                owned.write_bytes(b"unverified change\n")
        else:
            assert model == "worker" and [tool["name"] for tool in tools] == ["edit_owned", "run_check"]
            callback("edit_owned", {"content": "def label_key(label: str) -> str:\n    return label.strip().lower()\n"})
            callback("run_check", {})

    monkeypatch.setattr(bridge, "turn", fake_turn)
    monkeypatch.setattr(bridge.route, "config_path", lambda home=None: root / ".tierly/config.json")
    host = ExampleHost([0])
    actions = bridge.Actions(host, root, owned, check)
    evidence = {}
    args = (actions, bridge.SKILL_DIR / "SKILL.md", "Trim label whitespace", "master", "worker", "low",
            time.monotonic() + 10, evidence)
    if stale_after_review:
        with pytest.raises(ValueError, match="does not match the worker replacement"):
            bridge.dispatch(*args)
        assert "report" not in evidence
    else:
        bridge.dispatch(*args)
        assert evidence["report"]["worker_model"] == "worker" and evidence["report"]["worker_ran"] is True
    assert [event["exit_code"] for event in actions.events] == [0, 0]
    assert actions.events[0]["owned_sha256"] == actions.events[1]["owned_sha256"]
    assert check.read_bytes() == check_before
    assert not (root / ".tierly").exists()


def test_failed_edit_does_not_enable_check_or_retry(files):
    host = Native([1])
    actions = bridge.Actions(host, *files)
    end = time.monotonic() + 10
    assert actions.call("edit_owned", {"content": "value = 2\n"}, end) == 1
    with pytest.raises(ValueError, match="denied"):
        actions.call("run_check", {}, end)
    with pytest.raises(ValueError, match="denied"):
        actions.call("edit_owned", {"content": "value = 2\n"}, end)
    assert [name for name, _ in host.calls] == ["command/exec", "command/exec/write"]


def test_expired_action_and_changed_check_are_denied(files):
    _, _, check = files
    host = Native([0])
    actions = bridge.Actions(host, *files)
    with pytest.raises(TimeoutError):
        actions.call("edit_owned", {"content": "value = 2\n"}, time.monotonic() - 1)
    end = time.monotonic() + 10
    actions.call("edit_owned", {"content": "value = 2\n"}, end)
    check.write_text("changed\n", encoding="utf-8")
    with pytest.raises(ValueError, match="check changed"):
        actions.call("run_check", {}, end)
    assert [name for name, _ in host.calls] == ["command/exec", "command/exec/write"]


def test_edit_exit_zero_is_not_proof_of_intended_change(files):
    actions = bridge.Actions(Native([0], apply_edits=False), *files)
    end = time.monotonic() + 10
    with pytest.raises(ValueError, match="does not match the worker replacement"):
        actions.call("edit_owned", {"content": "value = 2\n"}, end)
    assert actions.events == [{"action": "edit_owned", "exit_code": 0}]
    with pytest.raises(ValueError, match="denied"):
        actions.call("run_check", {}, end)


@pytest.mark.parametrize("when", ["before", "during", "after"])
def test_check_receipt_cannot_certify_stale_bytes(files, when):
    root, owned, check = files

    class ChangedWhileRunning(Native):
        def ask(self, method, params, *, deadline):
            if when == "during" and method == "command/exec" and params["processId"] == "run_check":
                owned.write_bytes(b"value = 3\n")
            return super().ask(method, params, deadline=deadline)

    host = ChangedWhileRunning([0, 0])
    actions = bridge.Actions(host, root, owned, check)
    end = time.monotonic() + 10
    actions.call("edit_owned", {"content": "value = 2\n"}, end)
    if when == "before":
        owned.write_bytes(b"value = 3\n")
    if when == "after":
        actions.call("run_check", {}, end)
        owned.write_bytes(b"value = 3\n")
        with pytest.raises(ValueError, match="does not match the worker replacement"):
            actions.verify_result()
    else:
        with pytest.raises(ValueError, match="does not match the worker replacement"):
            actions.call("run_check", {}, end)
        assert all("check_sha256" not in event for event in actions.events)
        checked = any(method == "command/exec" and params["processId"] == "run_check"
                      for method, params in host.calls)
        assert checked == (when == "during")


def test_interruption_cancels_native_process(files):
    class Interrupted(Native):
        def ask(self, method, params, *, deadline):
            if method == "command/exec/write":
                raise KeyboardInterrupt()
            return super().ask(method, params, deadline=deadline)

    host = Interrupted()
    actions = bridge.Actions(host, *files)
    with pytest.raises(KeyboardInterrupt):
        actions.call("edit_owned", {"content": "value = 2\n"}, time.monotonic() + 10)
    assert [name for name, _ in host.calls] == ["command/exec", "command/exec/terminate"]
    assert host.calls[-1][1] == {"processId": "edit_owned"}


def turn_event(method, *, thread="thread", status="inProgress"):
    return {"method": method, "params": {"threadId": thread, "turn": {"id": "turn", "status": status}}}


TOOL_CALL = {"id": 5, "method": "item/tool/call", "params": {
    "threadId": "thread", "turnId": "turn", "tool": "edit_owned", "arguments": {},
}}


class TurnHost(bridge.Host):
    def __init__(self, start, *, ack=True, terminal=True):
        self.seq = 0
        self.events = deque()
        self.incoming = deque()
        self.start = start
        self.ack = ack
        self.terminal = terminal
        self.calls = []

    def send(self, msg):
        self.calls.append(msg)
        method = msg["method"]
        if method == "thread/start":
            self.incoming.append({"id": msg["id"], "result": {"thread": {"id": "thread"},
                "model": "worker", "reasoningEffort": "low", "isolatedDynamicTools": True,
                "instructionSources": []}})
        elif method == "turn/start":
            self.incoming.extend(self.start(msg["id"]))
        else:
            assert method == "turn/interrupt"
            assert msg["params"] == {"threadId": "thread", "turnId": "turn"}
            if self.terminal:
                self.incoming.append(turn_event("turn/completed", status="interrupted"))
            if self.ack:
                self.incoming.append({"id": msg["id"], "result": {}})

    def read(self, deadline):
        msg = self.incoming.popleft() if self.incoming else None
        if msg is None:
            raise TimeoutError("simulated deadline expired")
        return msg


def test_native_host_keeps_out_of_order_replies():
    host = TurnHost(None)
    host.incoming.extend([{"id": 1, "result": {"exitCode": 0}}, {"id": 2, "result": {}}])
    end = time.monotonic() + 5
    assert host.wait_reply(2, "command/exec/write", end) == {}
    assert host.wait_reply(1, "command/exec", end) == {"exitCode": 0}
    assert not host.events


def test_native_turn_records_observed_completion(files):
    usage = {"totalTokens": 9}
    host = TurnHost(lambda req: [
        {"id": req, "result": {"turn": {"id": "turn"}}},
        {"method": "thread/tokenUsage/updated", "params": {"threadId": "thread", "turnId": "turn",
                                                           "tokenUsage": {"total": usage}}},
        turn_event("turn/completed", status="completed"),
    ])
    evidence = {}
    bridge.turn(host, "worker", "low", files[0], [], [], lambda *_: pytest.fail("unexpected action"),
                time.monotonic() + 10, evidence)
    assert evidence == {"dispatched": True, "usage": usage, "terminal_status": "completed",
                        "model": "worker", "effort": "low", "thread_id": "thread", "turn_id": "turn"}
    assert [msg["method"] for msg in host.calls] == ["thread/start", "turn/start"]


def test_native_turn_interrupts_on_denied_tool(files):
    def deny(name, args):
        raise ValueError("denied")

    host = TurnHost(lambda req: [{"id": req, "result": {"turn": {"id": "turn"}}}, TOOL_CALL])
    evidence = {}
    with pytest.raises(ValueError, match="denied"):
        bridge.turn(host, "worker", "low", files[0], [], [], deny, time.monotonic() + 10, evidence)
    assert evidence["dispatched"] is True
    assert evidence["cancellation"] == {"requested": True, "acknowledged": True, "terminal_status": "interrupted"}


@pytest.mark.parametrize(("source", "ack", "terminal"), [
    ("late_reply", True, True), ("queued_event", False, True), ("late_event", True, False), ("none", False, False),
])
def test_start_timeout_recovers_only_this_turn_without_running_tools(files, source, ack, terminal):
    foreign = turn_event("turn/started", thread="master")

    def start(req):
        if source == "late_reply":
            return [foreign, None, {"id": req, "result": {"turn": {"id": "turn"}}}, TOOL_CALL]
        if source == "queued_event":
            return [foreign, turn_event("turn/started"), TOOL_CALL, None]
        if source == "late_event":
            return [foreign, None, turn_event("turn/started"), TOOL_CALL]
        return [foreign, None]

    host = TurnHost(start, ack=ack, terminal=terminal)
    evidence = {}
    with pytest.raises(TimeoutError, match="simulated deadline expired"):
        bridge.turn(host, "worker", "low", files[0], [], [], lambda *_: pytest.fail("late action ran"),
                    time.monotonic() + 10, evidence)
    assert evidence["dispatched"] is (None if source == "none" else True)
    assert evidence["cancellation"] == {"requested": source != "none", "acknowledged": True if ack else None,
                                        "terminal_status": "interrupted" if terminal else None}
    assert [msg["method"] for msg in host.calls].count("turn/interrupt") == int(source != "none")
    assert list(host.events) == [foreign]