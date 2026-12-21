---
name: composer-ralph
description: Run a bounded Codex loop driven by predicted next user prompts in a separate app-server thread. Use only when the user explicitly requests Composer Ralph.
---

Use the bundled `ralph.py` from this plugin's root. It starts a new named-in-output parent thread and derives follow-ups from experimental ephemeral prediction forks, not the active Desktop composer. Keep the original task fixed. Default to read-only and preview every prediction; pass `--auto` or `--workspace-write` only when explicitly requested for this run. Run on a disposable or trusted workspace with no consequential external tools enabled. Do not change approvals or sandbox settings, install hooks silently, or attach to an active conversation.

Example (from plugin root):
```sh
python3 ralph.py "Review this fixture and suggest the next missing test" --cwd /path/to/fixture --max-followups 3
```

If the bundled Stop hook is installed and reviewed, add `--require-stop-hook` to require a matching Stop receipt before every follow-up. Report the parent thread ID, accepted predictions, and why the loop stopped. Do not claim the native Desktop composer itself was operated.
