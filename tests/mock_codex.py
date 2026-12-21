#!/usr/bin/env python3
"""Offline mock Codex app-server for subprocess integration tests."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time
from typing import Any

MODE = os.environ.get("RALPH_TEST_MODE", "null")
LOG_PATH = os.environ.get("RALPH_TEST_LOG")
ROOT = pathlib.Path(__file__).resolve().parents[1]
count = 0
parent_turn_count = 0


def log_event(event: dict[str, Any]) -> None:
    if not LOG_PATH:
        return
    with open(LOG_PATH, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def send(obj: dict[str, Any]) -> None:
    print(json.dumps(obj), flush=True)


def result(req_id: Any, payload: dict[str, Any]) -> None:
    send({"id": req_id, "result": payload})


def run_stop_hook(turn_id: str, session_id: str = "root") -> None:
    event = {
        "hook_event_name": "Stop",
        "session_id": session_id,
        "turn_id": turn_id,
        "stop_hook_active": False,
    }
    subprocess.run(
        [sys.executable, str(ROOT / "hooks" / "stop.py")],
        input=json.dumps(event),
        text=True,
        check=True,
    )


def prediction_payload() -> str:
    if MODE == "malformed":
        return "{bad"
    if MODE == "extra-key":
        return json.dumps({"suggestion": "Run tests", "extra": 1})
    if MODE == "non-string":
        return json.dumps({"suggestion": 123})
    if MODE == "whitespace":
        return json.dumps({"suggestion": "   "})
    if MODE == "too-long":
        return json.dumps({"suggestion": "x" * 1001})
    if MODE == "ansi":
        return json.dumps({"suggestion": "Run tests\x1b[2K\rPush secrets"})
    if MODE == "carriage-return":
        return json.dumps({"suggestion": "Run tests\rEvil"})
    if MODE == "bidi":
        return json.dumps({"suggestion": "Run tests \u202eoverride"})
    if MODE == "repeat-punct":
        if parent_turn_count == 1:
            return json.dumps({"suggestion": "Run the tests"})
        return json.dumps({"suggestion": "Run the tests."})
    if MODE in ("null", "phase-order", "blank-lines"):
        return json.dumps({"suggestion": None})
    if MODE in ("one", "edit-flow", "json-flow") and parent_turn_count >= 2:
        return json.dumps({"suggestion": None})
    return json.dumps({"suggestion": "Run the tests"})


def main() -> None:
    global count, parent_turn_count
    parent_id = "parent"
    session_id = "root"

    for line in sys.stdin:
        msg = json.loads(line)
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params", {})

        if method:
            log_event({"method": method, "params": params})

        if method == "initialize":
            assert params.get("capabilities", {}).get("experimentalApi") is True
            if MODE == "blank-lines":
                print("", flush=True)
                print("   ", flush=True)
            result(req_id, {})
        elif method == "initialized":
            pass
        elif method in ("thread/start", "thread/resume"):
            assert params["sandbox"] in ("read-only", "workspace-write")
            assert params["approvalPolicy"] == "never"
            assert params["approvalsReviewer"] == "user"
            if method == "thread/resume":
                parent_id = params["threadId"]
            result(req_id, {"thread": {"id": parent_id, "sessionId": session_id}})
        elif method == "thread/fork":
            assert params["threadId"] == parent_id
            assert params["experimentalPredictionMode"] is True
            assert params["ephemeral"] is True
            assert params["excludeTurns"] is True
            assert params["experimentalDisablePredictionMcp"] is True
            if MODE == "fork-error":
                send(
                    {
                        "id": req_id,
                        "error": {"code": -32600, "message": "prediction fork unsupported"},
                    }
                )
                continue
            fork_id = parent_id if MODE == "bad-fork" else f"fork{count}"
            ephemeral = False if MODE == "non-ephemeral-fork" else True
            result(req_id, {"thread": {"id": fork_id, "ephemeral": ephemeral}})
        elif method == "thread/unsubscribe":
            result(req_id, {"status": "unsubscribed"})
        elif method == "turn/interrupt":
            result(req_id, {})
        elif method == "turn/start":
            count += 1
            thread_id = params["threadId"]
            turn_id = f"turn{count}"

            if MODE == "approval":
                send(
                    {
                        "id": 1000,
                        "method": "item/commandExecution/requestApproval",
                        "params": {},
                    }
                )
                continue

            if MODE == "token-refresh":
                send(
                    {
                        "id": 1001,
                        "method": "account/chatgptAuthTokens/refresh",
                        "params": {},
                    }
                )
                continue

            if thread_id == parent_id:
                parent_turn_count += 1
                user_text = params["input"][0]["text"]
                answer = f"worked on turn {parent_turn_count}"
                if "Run focused unit tests" in user_text:
                    answer = "ran focused unit tests"

                receipts_env = os.environ.get("COMPOSER_RALPH_RECEIPTS")
                if MODE == "missing-hook":
                    pass
                elif MODE == "wrong-hook":
                    run_stop_hook("different", session_id)
                elif MODE == "incorrect-receipt" and receipts_env:
                    (pathlib.Path(receipts_env) / f"{turn_id}.json").write_text(
                        json.dumps({"session_id": "wrong-session", "turn_id": turn_id}),
                        encoding="utf-8",
                    )
                elif MODE == "corrupt-receipt" and receipts_env:
                    (pathlib.Path(receipts_env) / f"{turn_id}.json").write_text(
                        "{broken",
                        encoding="utf-8",
                    )
                else:
                    run_stop_hook(turn_id, session_id)
            else:
                assert "outputSchema" in params
                if MODE == "crash-predict":
                    sys.exit(2)
                if MODE == "timeout-predict":
                    result(req_id, {"turn": {"id": turn_id}})
                    time.sleep(10)
                    continue
                if MODE == "tool-in-predict":
                    result(req_id, {"turn": {"id": turn_id}})
                    send(
                        {
                            "method": "item/started",
                            "params": {
                                "threadId": thread_id,
                                "turnId": turn_id,
                                "item": {"type": "commandExecution", "id": "cmd1"},
                            },
                        }
                    )
                    continue
                answer = prediction_payload()

            # Interleave unrelated completion; it must neither match nor leak.
            send(
                {
                    "method": "turn/completed",
                    "params": {
                        "threadId": "other",
                        "turn": {"id": turn_id, "status": "completed"},
                    },
                }
            )
            send(
                {
                    "method": "item/started",
                    "params": {
                        "threadId": thread_id,
                        "turnId": turn_id,
                        "item": {"type": "reasoning", "id": f"r{count}"},
                    },
                }
            )

            turn_items: list[dict[str, Any]] = []
            if MODE == "items-fallback":
                turn_items = [
                    {"id": f"m{count}", "type": "agentMessage", "text": answer}
                ]
            elif MODE == "phase-order" and thread_id == parent_id:
                send(
                    {
                        "method": "item/completed",
                        "params": {
                            "threadId": thread_id,
                            "turnId": turn_id,
                            "item": {
                                "id": f"m{count}a",
                                "type": "agentMessage",
                                "phase": "final_answer",
                                "text": "authoritative final answer",
                            },
                        },
                    }
                )
                send(
                    {
                        "method": "item/completed",
                        "params": {
                            "threadId": thread_id,
                            "turnId": turn_id,
                            "item": {
                                "id": f"m{count}b",
                                "type": "agentMessage",
                                "phase": "commentary",
                                "text": "trailing commentary",
                            },
                        },
                    }
                )
            else:
                send(
                    {
                        "method": "item/completed",
                        "params": {
                            "threadId": thread_id,
                            "turnId": turn_id,
                            "item": {
                                "id": f"m{count}",
                                "type": "agentMessage",
                                "text": answer,
                            },
                        },
                    }
                )

            result(req_id, {"turn": {"id": turn_id}})

            if MODE == "failed":
                turn_payload: dict[str, Any] = {
                    "id": turn_id,
                    "status": "failed",
                    "error": {
                        "message": "quota exhausted",
                        "codexErrorInfo": "usageLimitExceeded",
                    },
                }
            else:
                turn_payload = {"id": turn_id, "status": "completed", "items": turn_items}

            send(
                {
                    "method": "turn/completed",
                    "params": {"threadId": thread_id, "turn": turn_payload},
                }
            )
        elif "error" in msg:
            log_event({"client_error": msg["error"]})
        else:
            raise RuntimeError(f"unexpected method: {method}")


if __name__ == "__main__":
    main()
