"""Run one frozen paired case on the experimental Windows MXC benchmark host."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

from windows_replay import Case, SCOPES, ScopedActions, digest, native, paired, probe, probe_cancel

EFFORT = "low"  # Keep the master workload fixed across the two variants.
NATIVE_VERSION = "codex-cli 0.180.0"
USAGE_FIELDS = dict(zip(paired.USAGE_KEYS, (
    "inputTokens", "outputTokens", "cachedInputTokens", "cacheWriteInputTokens",
)))
ACTION_CONTRACT = ("Use the supplied edit and check actions for the authorized workspace. "
                   "Replace every required output once, then run the fixed check once. "
                   "Do not invent paths or commands. Do not retry failed actions.")


def is_delegated(task: str, variant: str) -> bool:
    return variant == "with_tierly" and task != "T04"


def usage(turn: dict) -> dict | None:
    tokens = turn.get("usage")
    if not isinstance(tokens, dict):
        return None
    counts = {field: tokens.get(key) for field, key in USAGE_FIELDS.items()}
    return {field: count if type(count) is int and count >= 0 else None for field, count in counts.items()}


def limits(host) -> dict:
    account = host.ask("account/read", {"refreshToken": False})["account"]
    if not account or account.get("type") != "chatgpt":
        raise ValueError("an existing ChatGPT subscription is required; no API key fallback")
    primary = host.ask("account/rateLimits/read")["rateLimits"]["primary"]
    used = primary.get("usedPercent") if primary else None
    if not primary or primary.get("windowDurationMins") != 300 or type(used) not in (int, float) or not 0 <= used <= 60:
        raise ValueError("requires at least 40% of the five-hour subscription window remaining")
    return primary


def model_check(host, *models: str):
    catalog = host.ask("model/list", {"includeHidden": False})["data"]
    for model in models:
        entries = [entry for entry in catalog if entry.get("model") == model]
        if len(entries) != 1 or not any(item.get("reasoningEffort") == EFFORT
                                       for item in entries[0]["supportedReasoningEfforts"]):
            raise ValueError("a pinned model or its requested effort is not in the native catalog")


def run_case(actions: ScopedActions, entry: dict, variant: str, master: str,
             worker: str | None, deadline: float, evidence: dict):
    case = actions.case
    scope = case.scope
    requires_worker = is_delegated(case.task, variant)
    if requires_worker != (worker is not None) or worker == master:
        raise ValueError("a delegated treatment requires one explicit worker distinct from the master")
    master_turn = evidence.setdefault("master", {"dispatched": False})
    worker_turn = evidence.setdefault("worker", {"dispatched": False})
    shared_input = {"type": "text", "text": json.dumps({"selected_files": case.selected, "owned_paths": scope.owned},
                                                         ensure_ascii=False)}
    master_input = [{"type": "text", "text": paired.request_text(entry["prompt"], variant)}, shared_input]
    if variant == "with_tierly":
        install = case.root / ".agents/skills/tierly"
        for name in native.SKILL_FILES:
            target = install / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(native.SKILL_DIR / name, target)
        skill = native.installed_skill(case.root)
        master_input.append({"type": "skill", "name": "tierly", "path": str(skill)})
    edit_tool = {"type": "function", "name": "edit_owned", "description": "Replace one named UTF-8 output once.",
                 "inputSchema": {"type": "object", "properties": {
                     "path": {"type": "string", "enum": list(scope.owned)}, "content": {"type": "string"}},
                     "required": ["path", "content"], "additionalProperties": False}}
    edit_tools = [edit_tool, native.tool("run_check", "Grade the workspace once after all required edits.")]

    def execution(actor, name, args):
        start = len(actions.events)
        try:
            if name == "edit_owned" and isinstance(args, dict) and args.keys() == {"path", "content"}:
                actions.edit(args["path"], args["content"], deadline)
                return "Verified scoped edit."
            if name == "run_check" and args == {} and actions.attempted == set(scope.owned):
                result = actions.grade(deadline)
                evidence["grader_output"] = {key: result[key] for key in ("stdout", "stderr", "exitCode")}
                evidence["check_passed"] = result["exitCode"] == 0 and result["stdout"].strip() == "PASS"
                # The model receives no grader source, paths, stdout, or stderr.
                return "Approved check passed." if evidence["check_passed"] else "Approved check did not pass. Stop."
            raise ValueError("action denied or required outputs missing; no retries")
        finally:
            for event in actions.events[start:]:
                event["actor"] = actor

    delegate_called = False

    def delegate(name, args):
        nonlocal delegate_called
        if (delegate_called or name != "delegate_scoped" or not isinstance(args, dict) or args.keys() != {"brief"}
                or not isinstance(args["brief"], str) or not 0 < len(args["brief"].encode("utf-8")) <= 2_000):
            raise ValueError("only one bounded worker brief is authorized")
        delegate_called = True
        native.turn(actions.host, worker, EFFORT, case.root, edit_tools,
                    [{"type": "text", "text": entry["prompt"] + "\nMaster brief: " + args["brief"]}, shared_input],
                    lambda *call: execution("worker", *call), deadline, worker_turn,
                    permission_profile="tierly-model", instructions=ACTION_CONTRACT)
        if not evidence.get("check_passed"):
            # A completed worker with a failed outcome is not a transport error. Let the
            # master record the failure and finish so the attempted review can be measured.
            return "The worker did not pass the required check. Report failure and stop; do not retry."
        evidence["worker_scope_passed"] = True
        updated = {name: native.read_bounded(native.approved_file(case.work, name)).decode("utf-8")
                   for name in scope.owned}
        return "Native scoped edits and check passed. Review the updated outputs:\n" + json.dumps(updated, ensure_ascii=False)

    if requires_worker:
        tools = [native.tool("delegate_scoped", "Send one bounded brief to the pinned worker; the worker edits and checks.", "brief")]
        callback = delegate
        instructions = (f"Worker model: {worker}. The user authorized scoped worker execution for this benchmark. "
                        "Call delegate_scoped and review its verified output. Do not edit or check as the master.")
    else:
        tools = edit_tools
        callback = lambda *call: execution("master", *call)
        instructions = ACTION_CONTRACT
        if variant == "with_tierly":
            instructions += " This is the tiny control. Do not delegate."
    native.turn(actions.host, master, EFFORT, case.root, tools, master_input,
                callback, deadline, master_turn, permission_profile="tierly-model", instructions=instructions)
    if not evidence.get("check_passed") or (requires_worker and not evidence.get("worker_scope_passed")):
        raise ValueError("run did not complete the required actions and pass the check")
    actions.verify()


def benchmark_record(entry, args, record_host, evidence, elapsed, command):
    task, variant = entry["id"], args.variant
    position = paired.variant_order(args.pair).index(variant) + 1
    record = paired.record_template(task, variant, args.pair, position)
    delegated = is_delegated(task, variant)
    case = evidence["case"]
    selected = evidence.get("worker_selected", False)
    record.update(host=record_host, active_model=args.master, effort=EFFORT,
                  permissions=[*(f"read:{name}" for name in case.scope.selected),
                               *(f"replace:{name}" for name in case.scope.replace),
                               *(f"create:{name}" for name in case.scope.create), "fixed_check", "network_off"],
                  command=command, task_prompt_sha256=paired.prompt_hash(entry["prompt"]),
                  request_sha256=paired.prompt_hash(paired.request_text(entry["prompt"], variant)),
                  fixture_sha256=case.fixture_sha, grader_before_sha256=case.grader_sha,
                  grader_after_sha256=evidence.get("grader_after_sha256"), failure=evidence.get("failure"),
                  latency_s=elapsed, check_passed=evidence.get("check_passed", False),
                  passed=bool(evidence.get("check_passed") and not evidence.get("failure")),
                  parent_usage=usage(evidence.get("master", {})))
    record["routing_decision"].update(route="manual" if selected else "fallback" if delegated else
                                     "skip_tiny" if variant == "with_tierly" else "baseline",
                                     worker_selected=selected, worker_model=args.worker if selected else None,
                                     effort=EFFORT if selected else None,
                                     fallback_reason="tiny_task" if variant == "with_tierly" and not delegated else None)
    worker = evidence.get("worker", {})
    ran = worker.get("dispatched", False)
    status = "not_dispatched"
    if ran is None:
        status = "unknown"
    elif ran is True:
        status = "ok" if evidence.get("worker_scope_passed") else "failed"
        if worker.get("cancellation", {}).get("terminal_status") == "interrupted":
            status = "cancelled"
        record["worker_usage"] = usage(worker)
    record["actual_dispatch"].update(worker_ran=ran, status=status,
                                     worker_model=worker.get("model") if ran is True else None,
                                     effort=worker.get("effort") if ran is True else None)
    # Subscription quota is not price. Keep the total null until dated prices are reconciled.
    return record


def live(exe: str, args, entry: dict, command) -> dict:
    codex = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10, check=True).stdout.strip()
    if codex != NATIVE_VERSION:
        raise ValueError(f"this benchmark runner requires {NATIVE_VERSION}; requalify native scope before upgrading")
    modules = (Path(__file__), Path(native.__file__), Path(paired.__file__), Path(__file__).with_name("windows_replay.py"))
    ingredients = {path.name: digest(path.read_bytes()) for path in modules}
    ingredients.update({name: digest((native.SKILL_DIR / name).read_bytes()) for name in native.SKILL_FILES})
    revision = paired.prompt_hash(json.dumps(ingredients, sort_keys=True))
    record_host = f"{codex}; MXC; Windows {platform.version()}; Python {platform.python_version()}; runner {revision}"
    root = Path(tempfile.mkdtemp(prefix=f"tierly-live-{entry['id']}-", dir=args.parent.resolve(strict=True)))
    case = Case(root, entry)
    evidence = {"case": case, "started_ns": time.time_ns()}
    host = None
    started = time.monotonic()
    try:
        profiles = case.profiles() + native.native_profile("tierly-model", {})
        host = native.Host(exe, case.work, profiles=profiles, temp=case.scratch, default_profile="tierly-model")
        host.ask("initialize", {"clientInfo": {"name": "tierly-matched-benchmark", "version": "0.1"},
                                "capabilities": {"experimentalApi": True}})
        host.send({"method": "initialized"})
        actions = ScopedActions(host, case)
        evidence["actions"] = actions.events
        preflight_deadline = time.monotonic() + 35
        probe(actions, preflight_deadline)
        probe_cancel(actions, preflight_deadline)
        evidence["quota_before"] = limits(host)
        model_check(host, args.master, *([args.worker] if args.worker else []))
        if args.worker:
            decision = native.route.resolve_route(args.master, home=case.home, worker_model=args.worker, effort=EFFORT)
            if not decision["worker_selected"]:
                raise ValueError(decision["fallback_reason"])
            evidence["worker_selected"] = True
        run_case(actions, entry, args.variant, args.master, args.worker, time.monotonic() + 90, evidence)
    except (OSError, ValueError, RuntimeError, KeyboardInterrupt) as exc:
        evidence["failure"] = str(exc) or "interrupted"
    finally:
        try:
            case.verify_grader()
            evidence["grader_after_sha256"] = case.grader_sha
        except (OSError, ValueError) as exc:
            evidence.setdefault("failure", f"grader verification failed: {exc}")
        if host:
            try:
                host.close()
            except (OSError, subprocess.SubprocessError) as exc:
                evidence.setdefault("failure", f"host shutdown failed: {exc}")
        record = benchmark_record(entry, args, record_host, evidence, time.monotonic() - started, command)
        evidence["record_sha256"] = paired.prompt_hash(json.dumps(record, sort_keys=True))
        (root / "record.json").write_text(json.dumps(record, ensure_ascii=True) + "\n", encoding="utf-8")
        (root / "host.json").write_text(json.dumps({k: v for k, v in evidence.items() if k != "case"},
                                                  ensure_ascii=True) + "\n", encoding="utf-8")
        print(f"Evidence: {root}", file=sys.stderr)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subscription", action="store_true", required=True,
                        help="explicitly authorize one subscription-backed benchmark run")
    parser.add_argument("--parent", required=True, type=Path)
    parser.add_argument("--task", required=True, choices=tuple(SCOPES))
    parser.add_argument("--variant", required=True, choices=paired.VARIANTS)
    parser.add_argument("--pair", required=True, type=int)
    parser.add_argument("--master", required=True)
    parser.add_argument("--worker")
    args = parser.parse_args(argv)
    if args.pair < 1 or not args.master.strip() or args.master != args.master.strip():
        parser.error("supply a positive pair number and an exact master model ID")
    if (is_delegated(args.task, args.variant) != (args.worker is not None) or args.worker == args.master
            or args.worker is not None and (not args.worker.strip() or args.worker.strip() != args.worker)):
        parser.error("exact distinct worker pin required only for a T03 or T09 Tierly treatment")
    if os.name != "nt" or not (exe := shutil.which("codex.exe")):
        parser.error("Windows with native MXC required; no fallback")
    try:
        _, entries = paired.load_task_set()
        entry = next(e for e in entries if e["id"] == args.task)
        command = sys.argv if argv is None else [str(Path(__file__)), *argv]
        record = live(exe, args, entry, command)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"benchmark failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(record, ensure_ascii=True), flush=True)
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
