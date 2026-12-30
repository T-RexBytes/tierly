"""Offline checks for the optional host. CI never starts a model server."""

from __future__ import annotations

from collections import deque
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations/windows"))
import run as bridge  # noqa: E402


@pytest.mark.parametrize("request_text", ["Review this", 'Quote: "Use Tierly: edit"', "Use Tierly: "])
def test_normal_request_never_starts_host_or_reads_config(request_text, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("must not start host or consult config")

    monkeypatch.setattr(bridge, "Host", forbidden)
    monkeypatch.setattr(bridge.route, "resolve_route", forbidden)
    assert bridge.main([request_text]) == 0
    assert '"status": "not_activated"' in capsys.readouterr().out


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
    def __init__(self, exits=()):
        self.exits = iter(exits)
        self.calls = []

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
    assert edit["permissionProfile"] == "tierly-edit" and edit["command"][-2:] == [str(source), "value = 2\n"]
    assert test["permissionProfile"] == "tierly-check" and test["command"] == [sys.executable, "-I", "-S", "-B", str(check)]
    assert 0 < test["timeoutMs"] <= 10_000
    assert actions.events == [{"action": "edit_owned", "exit_code": 0}, {"action": "run_check", "exit_code": 0}]


def test_failed_edit_does_not_enable_check_or_retry(files):
    host = Native([1])
    actions = bridge.Actions(host, *files)
    end = time.monotonic() + 10
    assert actions.call("edit_owned", {"content": "value = 2\n"}, end) == 1
    with pytest.raises(ValueError, match="denied"):
        actions.call("run_check", {}, end)
    with pytest.raises(ValueError, match="denied"):
        actions.call("edit_owned", {"content": "value = 2\n"}, end)
    assert len(host.calls) == 1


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
    assert len(host.calls) == 1


def test_interruption_cancels_native_process(files):
    class Interrupted(Native):
        def ask(self, method, params, *, deadline):
            if method == "command/exec":
                raise KeyboardInterrupt()
            return super().ask(method, params, deadline=deadline)

    host = Interrupted()
    actions = bridge.Actions(host, *files)
    with pytest.raises(KeyboardInterrupt):
        actions.call("edit_owned", {"content": "value = 2\n"}, time.monotonic() + 10)
    assert host.calls == [("command/exec/terminate", {"processId": "edit_owned"})]


def test_native_turn_interrupts_on_denied_tool(files):
    class TurnHost:
        events = deque([{"id": 5, "method": "item/tool/call", "params": {
            "threadId": "thread", "turnId": "turn", "tool": "shell", "arguments": {},
        }}])

        def ask(self, method, params, *, deadline):
            calls.append((method, params))
            if method == "thread/start":
                return {"thread": {"id": "thread"}, "model": "worker", "reasoningEffort": "low",
                        "isolatedDynamicTools": True, "instructionSources": []}
            if method == "turn/start":
                return {"turn": {"id": "turn"}}
            assert method == "turn/interrupt"
            return {}

    def deny(name, args):
        raise ValueError("denied")

    calls = []
    evidence = {}
    with pytest.raises(ValueError, match="denied"):
        bridge.turn(TurnHost(), "worker", "low", files[0], [], [], deny,
                    time.monotonic() + 10, evidence)
    assert evidence["dispatched"] is True
    assert calls[-1] == ("turn/interrupt", {"threadId": "thread", "turnId": "turn"})