#!/usr/bin/env python3
"""Record a Stop receipt; never inject a continuation from assistant output."""

from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import tempfile

TURN_ID_RE = re.compile(r"[a-zA-Z0-9_-]{1,128}")


def write_receipt_atomic_exclusive(
    directory: pathlib.Path,
    path: pathlib.Path,
    payload: dict[str, str],
) -> None:
    """Atomically write a receipt only if it does not already exist."""
    tmp_path: pathlib.Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=f".{path.stem}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = pathlib.Path(handle.name)
            json.dump(payload, handle)
            handle.flush()
        try:
            os.link(tmp_path, path)
        except FileExistsError:
            # Exclusive creation: duplicate Stop events cannot replace a receipt.
            return
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def main() -> None:
    root = os.environ.get("COMPOSER_RALPH_RECEIPTS")
    if not root:
        return
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            return
        directory = pathlib.Path(root)
        arm = json.loads((directory / "arm.json").read_text(encoding="utf-8"))
        if not isinstance(arm, dict):
            return
        expected_session = arm.get("session_id")
        if not isinstance(expected_session, str) or not expected_session:
            return
        if (
            event.get("hook_event_name") != "Stop"
            or event.get("session_id") != expected_session
            or event.get("stop_hook_active") is True
        ):
            return
        turn = event.get("turn_id", "")
        if not isinstance(turn, str) or not TURN_ID_RE.fullmatch(turn):
            return
        path = directory / f"{turn}.json"
        write_receipt_atomic_exclusive(
            directory,
            path,
            {"session_id": expected_session, "turn_id": turn},
        )
    except (OSError, ValueError, KeyError, TypeError):
        # Fail closed. The driver refuses to advance without a valid receipt.
        return


if __name__ == "__main__":
    main()
