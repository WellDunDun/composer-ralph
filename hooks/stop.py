"""A Stop receipt, never a continuation from an untrusted assistant message."""
import json, os, pathlib, re, sys

def main():
    root = os.environ.get("COMPOSER_RALPH_RECEIPTS")
    if not root:
        return
    try:
        event = json.load(sys.stdin)
        directory = pathlib.Path(root)
        arm = json.loads((directory / "arm.json").read_text())
        if (event.get("hook_event_name") != "Stop"
            or event.get("session_id") != arm["session_id"]
            or event.get("stop_hook_active") is True):
            return
        turn = event.get("turn_id", "")
        if not isinstance(turn, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", turn):
            return
        path = directory / (turn + ".json")
        # Exclusive creation: duplicate events cannot replace a receipt.
        try:
            with path.open("x") as f:
                json.dump({"session_id":event["session_id"],"turn_id":turn}, f)
        except FileExistsError:
            pass
    except (OSError, ValueError, KeyError, TypeError):
        # Fail closed. The driver refuses to advance without a valid receipt.
        return

if __name__ == "__main__":
    main()
