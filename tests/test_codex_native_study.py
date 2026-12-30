import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from benchmarks.native_default import codex_events, codex_probe, compare


def event(method, **params):
    return {"method": method, "params": params}


def thread(id, parent=None, **kwargs):
    return event("thread/started", thread={"id": id, "parentThreadId": parent,
                 "model": "example/active" if parent is None else "example/worker", "reasoningEffort": "low",
                 "ephemeral": True, "turns": [], **kwargs})


def begin(id, turn):
    return event("turn/started", threadId=id, turn={"id": turn})


def done(id, turn, status="completed"):
    return event("turn/completed", threadId=id, turn={"id": turn, "status": status})


def usage(id, turn, value):
    return event("thread/tokenUsage/updated", threadId=id, turnId=turn, tokenUsage={"total": {
        "inputTokens": value, "outputTokens": value, "cachedInputTokens": 0, "cacheWriteInputTokens": 0}})


def spawn(id, turn, child):
    return event("item/completed", threadId=id, turnId=turn, item={"type": "collabAgentToolCall", "tool": "spawnAgent",
                 "senderThreadId": id, "receiverThreadIds": [child], "model": "not-the-observed-model",
                 "reasoningEffort": "high", "prompt": "PRIVATE_TASK_DO_NOT_SHARE"})


@pytest.fixture
def capture():
    return [thread("private-root"), begin("private-root", "private-turn-1"),
            spawn("private-root", "private-turn-1", "private-child"), thread("private-child", "private-root"),
            begin("private-child", "private-turn-2"), usage("private-child", "private-turn-2", 30),
            usage("private-child", "private-turn-2", 60), done("private-child", "private-turn-2", "interrupted"),
            usage("private-root", "private-turn-1", 100), done("private-root", "private-turn-1")]


def test_native_capture_uses_actual_actor_and_latest_total(capture):
    out = codex_events.extract(capture, "private-root")
    root, child = out["turns"]
    assert root["parent"] is None and child["parent"] == root["id"]
    assert child["model"] == "example/worker" and child["effort"] == "low" and child["status"] == "cancelled"
    assert child["usage"]["input_tokens"] == 60 and root["usage"]["input_tokens"] == 100
    assert out["run_status"] == "completed" and out["unresolved_child_threads"] == 0
    assert out["worker_visibility"] == out["accounting"] == "unknown"
    serialized = json.dumps(out)
    assert "private-" not in serialized and "PRIVATE_TASK" not in serialized and "not-the-observed-model" not in serialized
    # Even observed totals cannot be priced until completeness and exclusivity are independently qualified.
    assert compare.totals(out, None) == (None, None)


def test_spawn_request_alone_is_not_dispatch(capture):
    partial = capture[:3] + capture[-2:]
    out = codex_events.extract(partial, "private-root")
    assert len(out["turns"]) == 1 and out["unresolved_child_threads"] == 1
    earliest = codex_events.extract(partial[:3], "private-root")
    assert earliest["turns"] == [] and earliest["run_status"] == "unknown"


def test_model_reroute_does_not_claim_requested_identity(capture):
    capture.insert(6, event("model/rerouted", threadId="private-child", turnId="private-turn-2",
                            fromModel="example/worker", toModel="different"))
    out = codex_events.extract(capture, "private-root")
    assert len(out["turns"]) == 1 and out["unresolved_child_threads"] == 1


def test_child_reused_thread_does_not_attribute_thread_totals_to_turns(capture):
    out = codex_events.extract(capture + [begin("private-child", "new-child-turn"),
                               usage("private-child", "new-child-turn", 80), done("private-child", "new-child-turn")],
                               "private-root")
    assert len(out["turns"]) == 3
    assert all(row["usage"] is None for row in out["turns"] if row["parent"] is not None)


def test_second_root_turn_makes_single_run_attribution_unknown(capture):
    out = codex_events.extract(capture + [begin("private-root", "another-turn")], "private-root")
    assert out["turns"] == [] and out["run_status"] == "unknown"
    assert out["unattributed_or_unobserved_turns"] == 3


def test_bad_ancestry_and_backwards_counters_fail_closed(capture):
    capture[6] = usage("private-child", "private-turn-2", 29)
    with pytest.raises(ValueError, match="backwards"):
        codex_events.extract(capture, "private-root")
    with pytest.raises(ValueError, match="dedicated root"):
        codex_events.extract([thread("a", "b")], "a")


def test_capture_cli_does_not_echo_private_data(tmp_path, capture):
    path = tmp_path / "private.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in capture), encoding="utf-8")
    cli = [sys.executable, str(Path(codex_events.__file__)), str(path), "--root-thread", "private-root"]
    result = subprocess.run(cli, capture_output=True, check=True, cwd=tmp_path, timeout=10)
    assert b"PRIVATE_TASK" not in result.stdout and b"private-root" not in result.stdout
    path.write_text('{"method":"thread/started","params":{"thread":{"id":"PRIVATE_USER_PAYLOAD"}}}\n', encoding="utf-8")
    bad = subprocess.run(cli, capture_output=True, cwd=tmp_path, timeout=10)
    assert bad.returncode == 2 and b"PRIVATE_USER_PAYLOAD" not in bad.stderr and not bad.stdout


class FakeHost:
    def __init__(self, work, arm, bad=None):
        self.work, self.arm, self.bad = work, arm, bad
        self.methods = []

    def send(self, msg):
        assert msg == {"method": "initialized"}

    def ask(self, method, params):
        self.methods.append(method)
        if method == "initialize":
            return {}
        if method == "config/read":
            return {"config": {"mcp_servers": {"private": {}} if self.bad == "mcp" else {}}}
        if method == "experimentalFeature/list":
            assert params == {}
            return {"data": [{"name": "multi_agent", "enabled": self.bad != "disabled"},
                             {"name": "multi_agent_v2", "enabled": False}],
                    "nextCursor": "leftover" if self.bad == "paginated" else None}
        if method == "skills/list":
            skills = [] if self.arm != "tierly" else [{"name": "tierly", "enabled": True,
                        "path": str(self.work / ".agents/skills/tierly/SKILL.md")}]
            return {"data": [{"cwd": str(self.work), "errors": [], "skills": [] if self.bad == "discovery" else skills}]}
        if method == "thread/start":
            assert params["ephemeral"] and params["approvalPolicy"] == "never"
            assert "environments" not in params and "isolatedDynamicTools" not in params
            return {"model": codex_probe.MODEL, "reasoningEffort": codex_probe.EFFORT, "approvalPolicy": "never",
                    "activePermissionProfile": {"id": codex_probe.PROFILE}, "cwd": str(self.work),
                    "instructionSources": ["private"] if self.bad == "instructions" else [],
                    "thread": {"ephemeral": True, "environments": [] if self.bad == "environment" else [{}]}}
        if method == "account/read":
            return {"account": None}
        pytest.fail(f"unexpected native operation {method}")


def test_probe_never_starts_a_model_turn(tmp_path):
    host = FakeHost(tmp_path.resolve(), "tierly")
    evidence = codex_probe.inspect_arm(host, host.work, "tierly")
    assert evidence == {"arm": "tierly", "native_agent_features": {"multi_agent": True, "multi_agent_v2": False},
                        "tierly_discovered": True, "subscription_present": False}
    assert host.methods == ["initialize", "config/read", "experimentalFeature/list", "skills/list", "thread/start", "account/read"]


@pytest.mark.parametrize("bad", ["mcp", "disabled", "paginated", "discovery", "instructions", "environment"])
def test_probe_fails_closed_on_unmatched_controls(tmp_path, bad):
    host = FakeHost(tmp_path.resolve(), "tierly", bad)
    with pytest.raises(ValueError):
        codex_probe.inspect_arm(host, host.work, "tierly")
    assert "account/read" not in host.methods


def test_dedicated_profile_excludes_personal_home_and_repo(monkeypatch, tmp_path):
    user = tmp_path / "user"
    default = user / ".codex"
    default.mkdir(parents=True)
    dedicated = tmp_path / "study-profile"
    dedicated.mkdir()
    monkeypatch.setattr(codex_probe.Path, "home", lambda: user)
    assert codex_probe.dedicated_home(dedicated) == dedicated.resolve()
    for candidate in (default, user, codex_probe.HERE, codex_probe.HERE.parents[1]):
        with pytest.raises(ValueError, match="dedicated"):
            codex_probe.dedicated_home(candidate)


def test_preserving_native_agents_is_explicit_and_never_enables_them(monkeypatch, tmp_path):
    commands = []

    def popen(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(stdout=[])

    monkeypatch.setattr(codex_probe.run.subprocess, "Popen", popen)
    codex_probe.run.Host("codex.exe", tmp_path, profiles=[])
    codex_probe.run.Host("codex.exe", tmp_path, profiles=[], preserve_native_agents=True)
    assert "multi_agent" in commands[0] and "multi_agent_v2" in commands[0]
    assert "multi_agent" not in commands[1] and "multi_agent_v2" not in commands[1]
    assert all("--enable" not in cmd for cmd in commands)
