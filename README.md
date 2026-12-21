# Composer Ralph

**What if you kept pressing Tab + Enter on Composer Predictions?**

A small, experimental Codex plugin and app-server client inspired by [Thariq's post](https://x.com/trq212/status/2134177745525711082) and Geoffrey Huntley's [Ralph loop](https://ghuntley.com/ralph/). Ordinary Ralph repeats the same prompt. Composer Ralph predicts the next one.

```text
original goal → agent turn → Stop receipt (optional) → turn/completed
                  ↑                                    │
                  └── accepted next prompt ← prediction fork
                        (bounded, opt-in)
```

## Run

Requires Python 3.10+, authenticated Codex CLI with experimental prediction-fork support, and a trusted disposable project. No third-party Python dependencies.

```sh
python3 ralph.py "Review this toy project for missing tests" --cwd /path/to/toy-project
# Explicitly enable auto-submission of up to three predictions:
python3 ralph.py "Review this toy project for missing tests" --cwd /path/to/toy-project --auto
# For a disposable coding fixture, opt in to workspace writes:
python3 ralph.py "Fix the failing test" --cwd /path/to/toy-project --auto --workspace-write --max-followups 3
```

Preview is the default. The original goal is retained, and null, a repeated prediction, budget, malformed output, approval request, unsuccessful turn or timeout stops the loop. Ctrl-C stops the driver. Follow-ups may consume model quota. The parent thread is persisted and each prediction fork is ephemeral; the driver never attaches to your currently active Desktop thread. A null prediction is not evidence that tests passed.

## Plugin + Stop hook

The plugin manifest and `hooks/hooks.json` use the documented Codex plugin layout. Add the extracted directory to your [local plugin marketplace](https://learn.chatgpt.com/docs/skills-and-plugins), enable it and **review** the hook in Settings > Hooks. Invoke the bundled composer-ralph skill or run the driver above. To require the installed hook as an additional gate, add:

```sh
python3 ralph.py "Review the toy project" --cwd /path/to/toy-project --require-stop-hook --auto
```

The Stop hook records an exact session/turn receipt in a temporary run directory handed to the spawned server. It's inert in ordinary sessions and never blocks an active turn, submits a prediction or interprets its text as a shell command. The driver waits for the parent turn to finish, then uses the native experimental prediction-fork mechanism. In the hook-gated mode, a missing or mismatched receipt halts. It never reads or writes a Desktop composer draft.

## How prediction works

The experimental app-server `thread/fork` uses `experimentalPredictionMode: true`, `ephemeral: true`, `excludeTurns: true`, and `experimentalDisablePredictionMcp: true` (the latter is only effective for supported inherited windows). The fork inherits the parent model and context. A constrained suggestion-or-null request runs on the fork; the driver submits the suggestion back to the parent, then unsubscribes from the fork. This uses the prediction **primitive**, not the proprietary desktop prediction prompt or exact ghost text. The current documented Desktop feature only inserts an editable draft on Tab. There is no documented hook that supplies or accepts the native composer suggestion.

## Safety boundaries

Use an isolated project and a Codex configuration with trusted or disabled external tools, especially with `--auto`. Approval policy never does not grant elevated access; the read-only/workspace-write shell sandbox is requested explicitly. Plugin/MCP tools may have distinct permission boundaries; the prediction prompt and scope reminder are guidance, not security boundaries. Do not point this at production, use it to automate external messages or irreversible actions, or assume a prediction represents actual user authorization. A human must judge completion. The hook is optional because actual desktop plugin loading needs user review.

## Verification

```sh
python3 -m unittest discover -s tests -v
```

12 passing offline subprocess tests simulate the app-server wire path (including out-of-order and unrelated notifications), actual Stop-hook invocations, null/repeat/budget, decline, mismatched receipt, approval request, failed turn, malformed response and nonisolated fork. The local Codex 0.172.0-alpha.2 generated schema confirms the experimental fields. A real app-server initialization succeeded; its dedicated prediction request returned "not implemented yet". An attempted real thread start in the cloud was blocked by the sandbox helper's socket-directory ownership/mode requirement. **No live prediction, native desktop auto-submit, or installed plugin-to-runtime integration has been demonstrated.** Confirm these in a disposable local session before public performance claims.

References: [Composer Predictions](https://learn.chatgpt.com/docs/features/composer-predictions), [Codex App Server](https://learn.chatgpt.com/docs/app-server), [Hooks](https://learn.chatgpt.com/docs/hooks), [Ralph](https://ghuntley.com/ralph/).
