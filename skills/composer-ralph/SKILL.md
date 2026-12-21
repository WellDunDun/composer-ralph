---
name: composer-ralph
description: Run a bounded Codex loop driven by predicted next user prompts in a separate app-server thread. Use only when the user explicitly requests Composer Ralph.
---

Use the bundled `ralph.py` located at the plugin root (`../../ralph.py` relative to this `SKILL.md` file). It starts a new named-in-output parent thread (or resumes one explicitly passed via `--resume`) and derives follow-ups from experimental ephemeral prediction forks, not the active Desktop composer.

Rules:
- Keep the original task fixed.
- Default to read-only and preview every prediction (`[y/N/e(dit)]`).
- Pass `--auto` or `--workspace-write` only when the user explicitly requests them for this run.
- Run on a disposable or trusted workspace with no consequential external tools enabled.
- Do not change approvals or sandbox settings, install hooks silently, or attach to an active conversation.

Example:
```sh
python3 /path/to/composer-ralph/ralph.py "Review this fixture and suggest the next missing test" --cwd /path/to/fixture --max-followups 3
```

Optional flags:
- `--require-stop-hook`: require a matching Stop receipt after every parent turn (when the bundled Stop hook is installed and reviewed).
- `--resume <thread-id>`: continue an existing parent thread for additional bounded follow-ups.
- `--prediction-effort <inherit|none|minimal|low|medium|high>`: reasoning effort override for prediction forks (defaults to `low`).
- `--verbose`: emit turn/item progress to stderr.
- `--json`: emit a structured JSON summary on stdout. Normal completion includes `parent_thread_id`, `session_id`, `stop_reason`, `turns`, `accepted_predictions`, and `error` (`null`); early errors and `Ctrl-C` interrupts emit only `stop_reason` and `error`.

Report the parent thread ID, accepted predictions, and why the loop stopped. Do not claim the native Desktop composer itself was operated.
