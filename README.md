# Composer Ralph

**What if you kept pressing Tab + Enter on Composer Predictions?**

A small, experimental Codex plugin and app-server client inspired by [Thariq's post](https://x.com/trq212/status/2134177745525711082) and Geoffrey Huntley's [Ralph loop](https://ghuntley.com/ralph/). Ordinary Ralph repeats the same prompt. Composer Ralph predicts the next one.

```text
original goal → agent turn → Stop receipt (optional) → turn/completed
                  ↑                                    │
                  └── accepted/edited next prompt ← prediction fork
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
# Resume an existing parent thread, emit progress on stderr, or get a JSON summary:
python3 ralph.py "Continue fixing the failing test" --cwd /path/to/toy-project --resume <thread-id> --verbose --json
```

Preview is the default (`[y/N/e(dit)]`, letting you accept, decline, or edit a predicted prompt before submission). The original goal is retained, and null, a repeated prediction, budget, malformed or control-character-bearing output, disallowed tool use on a prediction fork, approval request, unsuccessful turn, or timeout stops the loop. `Ctrl-C` stops the driver cleanly (exit code `130`). Follow-ups may consume model quota. The parent thread is persisted and each prediction fork is ephemeral; the driver never attaches to your currently active Desktop thread. A null prediction is not evidence that tests passed.

### Flags

| Flag | Default | Description |
| --- | --- | --- |
| `--cwd PATH` | current directory | Workspace directory for the thread |
| `--max-followups N` | `3` (`0`–`10`) | Maximum predicted follow-up turns after the initial turn |
| `--auto` | off | Submit predictions without interactive confirmation |
| `--workspace-write` | off (read-only) | Opt in to workspace-write sandbox (network disabled) |
| `--require-stop-hook` | off | Require a matching Stop-hook receipt after every parent turn |
| `--timeout SECS` | `180` (`5`–`600`) | Per-RPC / per-turn timeout in seconds |
| `--model MODEL` | inherited | Model override for the parent thread |
| `--resume THREAD_ID` | none | Resume an existing parent thread instead of starting a new one |
| `--prediction-effort LEVEL` | `low` | Reasoning effort override for prediction turns (`inherit`, `none`, `minimal`, `low`, `medium`, `high`) |
| `--codex CMD` | `codex` | Path or command name for the Codex CLI binary |
| `--verbose` | off | Emit turn and item progress diagnostics to stderr |
| `--json` | off | Print a structured JSON run summary to stdout |

## Plugin + Stop hook

The plugin manifest and `hooks/hooks.json` use the documented Codex plugin layout. Add the extracted directory to your [local plugin marketplace](https://learn.chatgpt.com/docs/skills-and-plugins), enable it, and **review** the hook in Settings > Hooks. Invoke the bundled `composer-ralph` skill or run the driver above. To require the installed hook as an additional gate, add:

```sh
python3 ralph.py "Review the toy project" --cwd /path/to/toy-project --require-stop-hook --auto
```

The Stop hook records an exact session/turn receipt atomically (`tmp` + `os.link`) in a private `0700` run directory handed to the spawned server (placed outside both `--cwd` and `$TMPDIR` when possible so a `workspace-write` sandbox cannot modify it). It is inert in ordinary sessions and never blocks an active turn, submits a prediction, or interprets its text as a shell command. Note that `hooks/hooks.json` invokes `python3`, so the bundled hook command targets POSIX environments (macOS/Linux) with `python3` on `PATH`. The Stop receipt is an operational liveness/installation gate, not a standalone security boundary.

## How prediction works

The experimental app-server `thread/fork` uses `experimentalPredictionMode: true`, `ephemeral: true`, `excludeTurns: true`, and `experimentalDisablePredictionMcp: true` (the latter is only effective for supported inherited windows). The fork inherits the parent model and context, and enables `reasoning_effort_override` so prediction turns default to `--prediction-effort low` with `summary: "none"`. A constrained suggestion-or-null request runs on the fork (with a read-only sandbox policy when `--workspace-write` is enabled, and fail-closed abortion if any tool/command/file/MCP item starts or completes on the fork); the driver submits the accepted suggestion back to the parent, then unsubscribes from the fork on a best-effort basis.

This uses the prediction **primitive**, not the proprietary desktop prediction prompt or exact ghost text. Once Codex's `thread/prediction/request` server endpoint is implemented, it can be layered in as an alternative backend. The current documented Desktop feature only inserts an editable draft on Tab; there is no documented hook that supplies or accepts the native composer suggestion.

## Safety boundaries

Use an isolated project and a Codex configuration with trusted or disabled external tools, especially with `--auto`. The driver explicitly requests `approvalPolicy: "never"`, `approvalsReviewer: "user"` (preventing `auto_review` subagent escalations), and an explicit per-turn `sandboxPolicy` with `networkAccess: false`. Server-initiated approval/input requests are rejected immediately and stop the loop. Predictions containing ANSI escape sequences, carriage returns, or bidi/control characters are rejected before terminal display or submission. Plugin/MCP tools may still have distinct permission boundaries; the prediction prompt and scope reminder are defense-in-depth guidance, not security boundaries. Do not point this at production, use it to automate external messages or irreversible actions, or assume a prediction represents actual user authorization. A human must judge completion.

## Verification

```sh
python3 -m unittest discover -s tests -v
```

Automated offline subprocess and unit tests verify the app-server wire path (including out-of-order notifications, unrelated thread filtering, `final_answer` phase preference, `turn.items` fallback, failed turn diagnostics, timeout/crash cleanup, disallowed prediction tool detection, ANSI/control-character rejection, interactive accept/edit/decline/EOF, `--resume`, `--workspace-write`, `--model`, `--prediction-effort`, `--json`, and `--verbose`) as well as atomic Stop-hook receipt writing and validation. The app-server protocol fields are cross-checked against the generated JSON Schema from `codex-cli 0.179.0`. **No live prediction, native desktop auto-submit, or installed plugin-to-runtime integration has been demonstrated.** Confirm these in a disposable local session before relying on live behavior.

References: [Composer Predictions](https://learn.chatgpt.com/docs/features/composer-predictions), [Codex App Server](https://learn.chatgpt.com/docs/app-server), [Hooks](https://learn.chatgpt.com/docs/hooks), [Ralph](https://ghuntley.com/ralph/).
