from collections import deque
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from integrations.proof import receipt
from integrations.windows import proposal


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    shutil.copytree(proposal.bridge.SKILL_DIR, root / ".agents/skills/tierly")
    (root / "one.py").write_text("APPROVED_SOURCE_MARKER = 1\n", encoding="utf-8")
    (root / "unrelated.py").write_text("UNRELATED_PRIVATE_MARKER = 2\n", encoding="utf-8")
    monkeypatch.setattr(proposal.bridge.route, "config_path", lambda home=None: tmp_path / "not-present.json")
    return root


def event(method, **data):
    return {"method": method, "params": {"threadId": "private-thread", "turnId": "private-turn", **data}}


class FakeHost:
    def __init__(self, scratch, case):
        self.events = deque()
        self.calls, self.seq = [], 0
        self.scratch, self.case = Path(scratch), case
        self.closed = False

    def request_id(self):
        self.seq += 1
        return self.seq

    def ask(self, method, params=None, *, deadline=None):
        self.calls.append((method, params))
        if method == "initialize":
            return {}
        if method == "account/read":
            return {"account": {"type": "chatgpt"}}
        if method == "account/rateLimits/read":
            used = 90 if self.case == "subscription_exhausted" else 10
            return {"rateLimits": {"primary": {"usedPercent": used, "windowDurationMins": 300}}}
        if method == "model/list":
            rows = [{"model": "private-worker", "supportedReasoningEfforts": [{"reasoningEffort": "low"}]}]
            return {"data": [] if self.case == "unavailable" else rows}
        assert method == "thread/start"
        assert params["dynamicTools"] == params["environments"] == []
        assert params["ephemeral"] and params["isolatedDynamicTools"]
        assert params["approvalPolicy"] == "never" and params["allowProviderModelFallback"] is False
        assert Path(params["cwd"]) == self.scratch
        assert params["permissions"] == proposal.PROFILE
        return {"model": "private-worker" if self.case != "substituted" else "other-worker",
                "reasoningEffort": "low", "isolatedDynamicTools": True, "instructionSources": [],
                "thread": {"id": "private-thread", "ephemeral": self.case != "persistent"}}

    def send(self, row):
        method, params = row["method"], row.get("params")
        self.calls.append((method, params))
        if method == "turn/start":
            assert params["environments"] == [] and params["effort"] == "low"
            sent = json.dumps(params["input"])
            assert "APPROVED_SOURCE_MARKER" in sent and "UNRELATED_PRIVATE_MARKER" not in sent
            assert "one.py" not in sent and str(self.scratch) not in sent
        if method == "turn/interrupt":
            self.events.extend([{"id": row["id"], "result": {}},
                                event("turn/completed", turn={"id": "private-turn", "status": "interrupted"})])

    def wait_reply(self, req, method, deadline):
        assert method == "turn/start"
        if self.case == "lost_start":
            raise TimeoutError("start unknown")
        if self.case == "tool":
            self.events.append({"id": 200, **event("item/tool/call", tool="never_allowed", arguments={})})
        elif self.case == "shell":
            self.events.append(event("item/started", item={"type": "commandExecution"}))
        else:
            answer = "PRIVATE_PROPOSAL_MARKER" if self.case != "missing" else ""
            self.events.extend([
                event("thread/tokenUsage/updated", tokenUsage={"total": {"totalTokens": 23}}),
                event("item/completed", item={"type": "agentMessage", "text": answer}),
                event("turn/completed", turn={"id": "private-turn", "status": "completed"}),
            ])
        return {"turn": {"id": "private-turn"}}

    def read(self, deadline):
        if not self.events:
            raise TimeoutError("simulated deadline")
        return self.events.popleft()

    def close(self):
        self.closed = True


def args(root, *flags):
    return ["--workspace", str(root), "--input", "one.py", "--active", "active-model",
            "--worker", "private-worker", *flags, "Use Tierly: propose a test"]


@pytest.mark.parametrize(("case", "expected_outcome", "dispatch"), [
    ("ok", "proposal_ready", "confirmed"),
    ("lost_start", "unverified", "unknown"),
    ("tool", "cancelled", "confirmed"),
    ("shell", "cancelled", "unknown"),
    ("missing", "unverified", "confirmed"),
    ("persistent", "blocked", "not_dispatched"),
    ("substituted", "blocked", "not_dispatched"),
    ("unavailable", "blocked", "not_dispatched"),
    ("subscription_exhausted", "blocked", "not_dispatched"),
])
def test_native_proposal_protocol_is_isolated_and_fail_closed(workspace, case, expected_outcome, dispatch, monkeypatch, capsys):
    processes = []

    def fake_host(exe, root, *, profiles, default_profile):
        assert not list(root.iterdir())
        assert root != workspace and workspace not in root.parents
        assert default_profile == proposal.PROFILE
        assert any(".network.enabled=false" in flag for flag in profiles)
        host = FakeHost(root, case)
        processes.append(host)
        return host

    monkeypatch.setattr(proposal, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(proposal.shutil, "which", lambda name: "codex.exe")
    monkeypatch.setattr(proposal.bridge, "Host", fake_host)
    before = (workspace / "one.py").read_bytes()
    assert proposal.main(args(workspace, "--subscription", "--receipt-only")) == (0 if case == "ok" else 3)
    public = capsys.readouterr().out
    raw = receipt.decode(public.encode())
    assert raw["outcome"] == expected_outcome and raw["dispatch"] == dispatch
    assert raw["review"] == "not_performed"
    assert all(x not in public for x in ("PRIVATE", "private-worker", "active-model", "one.py", "propose a test"))
    host, = processes
    methods = [m for m, _ in host.calls]
    assert methods.count("thread/start") == (0 if case in ("unavailable", "subscription_exhausted") else 1)
    assert methods.count("turn/start") == (0 if expected_outcome == "blocked" else 1)
    assert methods.count("turn/interrupt") == (1 if case in ("shell", "tool") else 0)
    assert "command/exec" not in methods
    assert host.closed and not host.scratch.exists() and (workspace / "one.py").read_bytes() == before


def test_no_native_start_or_config_for_inactive_prompt(monkeypatch, capsys):
    def forbidden(*a, **kw):
        pytest.fail("ordinary prompts cannot start a host or read config")

    monkeypatch.setattr(proposal.bridge, "Host", forbidden)
    monkeypatch.setattr(proposal.bridge.route, "load_config", forbidden)
    assert proposal.main(["--subscription", "--receipt-only", 'Quote "Use Tierly: task"']) == 0
    assert receipt.decode(capsys.readouterr().out.encode())["outcome"] == "inactive"


def test_subscription_opt_in_required(workspace, monkeypatch):
    monkeypatch.setattr(proposal.bridge, "Host", lambda *a, **kw: pytest.fail("unexpected native host"))
    with pytest.raises(SystemExit) as exc:
        proposal.main(args(workspace))
    assert exc.value.code == 2
