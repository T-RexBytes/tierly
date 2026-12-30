#!/usr/bin/env python3
"""Extract observed Codex actor metadata from a local app-server JSONL capture.

Never certifies stream completeness or exclusive usage. Never exports prompts,
responses, commands, paths, native IDs, or raw notifications.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare  # noqa: E402

INPUTS = {"input_tokens": "inputTokens", "output_tokens": "outputTokens", "cache_read_tokens": "cachedInputTokens",
          "cache_write_tokens": "cacheWriteInputTokens"}
TERMINAL = {"completed": "completed", "failed": "failed", "interrupted": "cancelled"}
RELEVANT = {"thread/started", "turn/started", "turn/completed", "item/completed",
            "thread/tokenUsage/updated", "model/rerouted"}
MAX_EVENTS = 20_000
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def native_id(value):
    if not compare.label(value):
        raise ValueError("missing or invalid native event identity")
    return value


def breakdown(total):
    if type(total) is not dict:
        return None
    row = {key: total.get(host_key) for key, host_key in INPUTS.items()}
    compare.validate_usage(row)
    return row


def extract(events, root):
    native_id(root)
    threads, turns, edges = {}, {}, defaultdict(set)
    for index, event in enumerate(events):
        if index >= MAX_EVENTS or not isinstance(event, dict):
            raise ValueError("invalid or oversized Codex notification capture")
        method = event.get("method")
        if method not in RELEVANT:
            continue
        params = event.get("params") or {}
        if method == "thread/started":
            thread = params["thread"]
            thread_id = native_id(thread["id"])
            summary = {key: thread.get(key) for key in ("model", "reasoningEffort", "parentThreadId", "ephemeral")}
            summary["fresh"] = thread.get("turns") == [] and thread.get("forkedFromId") is None
            # A second, conflicting declaration must not change observed model/parent attribution.
            if thread_id in threads and threads[thread_id] != summary:
                raise ValueError("conflicting native thread metadata")
            threads[thread_id] = summary
            continue

        thread_id = native_id(params.get("threadId"))
        if method in ("turn/started", "turn/completed"):
            turn_id = native_id(params["turn"]["id"])
        else:
            turn_id = native_id(params.get("turnId"))
        key = (thread_id, turn_id)
        state = turns.setdefault(key, {"started": False, "terminal": None, "usage": None,
                                      "activity": False, "unpriceable": False})
        if method == "turn/started":
            if state["started"] or state["terminal"] is not None:
                raise ValueError("duplicate or out-of-order native turn start")
            state["started"] = True
        elif method == "turn/completed":
            terminal = params["turn"].get("status")
            if not isinstance(terminal, str) or state["terminal"] is not None:
                raise ValueError("duplicate or invalid native terminal event")
            state["terminal"] = TERMINAL.get(terminal, "unknown")
        elif method == "thread/tokenUsage/updated":
            usage = breakdown(params["tokenUsage"].get("total"))
            prior = state["usage"]
            if prior is not None and usage is not None and any(
                    old is not None and usage[field] is not None and usage[field] < old for field, old in prior.items()):
                raise ValueError("native cumulative usage went backwards")
            state["usage"] = usage
            if usage is not None and any(value for value in usage.values()):
                state["activity"] = True
        elif method == "model/rerouted":
            state["unpriceable"] = True
        else:
            item = params["item"]
            if item.get("type") == "agentMessage":
                state["activity"] = True
            if item.get("type") == "collabAgentToolCall" and item.get("tool") == "spawnAgent":
                if item.get("senderThreadId") != thread_id or not isinstance(item.get("receiverThreadIds"), list):
                    raise ValueError("invalid native spawn attribution")
                for child in item["receiverThreadIds"]:
                    edges[key].add(native_id(child))

    if root not in threads or threads[root]["parentThreadId"] is not None:
        raise ValueError("capture does not identify a dedicated root thread")
    by_thread = defaultdict(list)
    for key in turns:
        by_thread[key[0]].append(key)
    # Bind a child only when the parent native spawn event and child metadata agree.
    descendants, parent_turn, pending, unresolved = {root}, {}, [root], set()
    while pending:
        parent = pending.pop()
        for key in by_thread[parent]:
            for child in edges[key]:
                if child in descendants:
                    raise ValueError("native child has cyclic or ambiguous spawn attribution")
                if child not in threads or threads[child]["parentThreadId"] != parent:
                    unresolved.add(child)
                    continue
                descendants.add(child)
                parent_turn[child] = key
                pending.append(child)
    unlinked = {key for key, metadata in threads.items()
                if metadata["parentThreadId"] in descendants and key not in descendants}
    observed = {}
    # This order is stable for equivalent captures and never uses native IDs as output IDs.
    for key, state in turns.items():
        thread_id = key[0]
        if thread_id not in descendants or not state["activity"]:
            continue
        info = threads[thread_id]
        model = info["model"]
        if state["unpriceable"] or not isinstance(model, str) or not MODEL_ID.fullmatch(model):
            continue
        effort = info["reasoningEffort"]
        native_total = state["usage"] if (info["ephemeral"] is True and info["fresh"] and len(by_thread[thread_id]) == 1
                                          and state["started"] and state["terminal"] in compare.STATUSES[:-1]) else None
        observed[key] = {"model": model, "effort": effort if effort in EFFORTS else None,
                         "status": state["terminal"] or "unknown", "usage": native_total}

    # Drop unbound children from the candidate ledger, never invent a parent turn.
    bound = {key for key in observed if key[0] == root}
    while True:
        more = {key for key in observed if parent_turn.get(key[0]) in bound} - bound
        if not more:
            break
        bound.update(more)
    ordered = [key for key in observed if key in bound]
    aliases = {key: f"turn-{index}" for index, key in enumerate(ordered, 1)}
    rows = [{"id": aliases[key], "parent": aliases.get(parent_turn.get(key[0])), **observed[key]} for key in ordered]
    ledger_roots = [row for row in rows if row["parent"] is None]
    # The study expects one root turn; preserve the limitation instead of merging multiple root turns.
    root_confirmed = len(ledger_roots) == len(by_thread[root]) == 1
    if not root_confirmed:
        rows = []
        aliases.clear()
    threads_without_turn = (descendants - {key[0] for key in aliases}) - {root}
    unseen_observations = sum(key[0] in descendants and key not in aliases for key in turns)
    return {"evidence": "observed_events_only", "worker_visibility": "unknown", "accounting": "unknown",
            "unresolved_child_threads": len(unresolved | unlinked | threads_without_turn),
            "unattributed_or_unobserved_turns": unseen_observations,
            "run_status": ledger_roots[0]["status"] if root_confirmed else "unknown", "turns": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="local Codex app-server notification JSONL")
    parser.add_argument("--root-thread", required=True, help="root ID from the fresh thread/start result (not exported)")
    args = parser.parse_args(argv)
    try:
        data = compare.read_file(args.capture)
        report = extract((compare.decode(line) for line in data.splitlines() if line.strip()), args.root_thread)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print("Could not convert capture: missing, oversized, malformed, or contradictory native evidence.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
