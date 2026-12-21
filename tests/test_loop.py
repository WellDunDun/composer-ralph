"""Unit and subprocess integration tests for Composer Ralph and its Stop hook."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ralph


class TestLoop(unittest.TestCase):
    def run_case(
        self,
        mode: str,
        *args: str,
        stdin: str | None = None,
        timeout: int = 5,
        extra_env: dict[str, str] | None = None,
        log_path: pathlib.Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "RALPH_TEST_MODE": mode}
        if log_path is not None:
            env["RALPH_TEST_LOG"] = str(log_path)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [
                sys.executable,
                str(ROOT / "ralph.py"),
                "Implement fixture",
                "--codex",
                str(ROOT / "tests" / "mock_codex.py"),
                "--timeout",
                str(timeout),
                *args,
            ],
            env=env,
            text=True,
            input=stdin,
            capture_output=True,
            timeout=20,
        )

    def check(
        self,
        mode: str,
        reason: str,
        *args: str,
        code: int = 0,
        stdin: str | None = None,
        log_path: pathlib.Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        proc = self.run_case(mode, *args, stdin=stdin, log_path=log_path)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        self.assertIn(reason, proc.stdout + proc.stderr)
        return proc

    def read_log(self, log_path: pathlib.Path) -> list[dict[str, Any]]:
        if not log_path.exists():
            return []
        return [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_null(self) -> None:
        self.check("null", "predictor returned null", "--auto", "--require-stop-hook")

    def test_native_fork_repeated(self) -> None:
        self.check("repeat", "repeated prediction", "--auto", "--require-stop-hook")

    def test_repeat_ignores_trailing_punctuation(self) -> None:
        self.check("repeat-punct", "repeated prediction", "--auto", "--require-stop-hook")

    def test_one_followup_and_unsubscribe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "rpc.jsonl"
            proc = self.check(
                "one",
                "predictor returned null",
                "--auto",
                "--require-stop-hook",
                log_path=log,
            )
            self.assertIn("[2] Agent:", proc.stdout)
            self.assertNotIn("[3] Agent:", proc.stdout)
            events = self.read_log(log)
            unsubs = [e for e in events if e.get("method") == "thread/unsubscribe"]
            self.assertEqual(len(unsubs), 2)
            self.assertTrue(all(e["params"]["threadId"].startswith("fork") for e in unsubs))

    def test_budget_still_verifies_stop_hook(self) -> None:
        self.check("repeat", "budget reached", "--auto", "--max-followups", "1")
        self.check(
            "missing-hook",
            "missing Stop-hook receipt",
            "--auto",
            "--max-followups",
            "0",
            "--require-stop-hook",
            code=1,
        )

    def test_interactive_approve(self) -> None:
        proc = self.check("one", "predictor returned null", stdin="y\n")
        self.assertIn("[2] Agent:", proc.stdout)

    def test_interactive_edit(self) -> None:
        proc = self.check(
            "edit-flow",
            "predictor returned null",
            stdin="e\nRun focused unit tests\n",
        )
        self.assertIn("ran focused unit tests", proc.stdout)

    def test_decline_and_eof(self) -> None:
        self.check("repeat", "not approved", stdin="n\n")
        self.check("repeat", "not approved", stdin="")

    def test_missing_wrong_incorrect_and_corrupt_hook_receipts(self) -> None:
        self.check(
            "missing-hook",
            "missing Stop-hook receipt",
            "--auto",
            "--require-stop-hook",
            code=1,
        )
        self.check(
            "wrong-hook",
            "missing Stop-hook receipt",
            "--auto",
            "--require-stop-hook",
            code=1,
        )
        self.check(
            "incorrect-receipt",
            "incorrect Stop-hook receipt",
            "--auto",
            "--require-stop-hook",
            code=1,
        )
        self.check(
            "corrupt-receipt",
            "incorrect Stop-hook receipt (invalid JSON)",
            "--auto",
            "--require-stop-hook",
            code=1,
        )

    def test_approval_and_server_request_methods(self) -> None:
        self.check(
            "approval",
            "item/commandExecution/requestApproval",
            "--auto",
            code=1,
        )
        self.check(
            "token-refresh",
            "account/chatgptAuthTokens/refresh",
            "--auto",
            code=1,
        )

    def test_failed_turn_preserves_error_details(self) -> None:
        proc = self.check("failed", "did not complete", "--auto", code=1)
        self.assertIn("usageLimitExceeded", proc.stderr)
        self.assertIn("quota exhausted", proc.stderr)

    def test_fork_rpc_error(self) -> None:
        self.check("fork-error", "thread/fork: prediction fork unsupported", "--auto", code=1)

    def test_invalid_prediction_variants(self) -> None:
        for mode in ("malformed", "extra-key", "non-string", "whitespace", "too-long"):
            with self.subTest(mode=mode):
                self.check(mode, "STOP:", "--auto", code=1)
        for mode in ("ansi", "carriage-return", "bidi"):
            with self.subTest(mode=mode):
                self.check(mode, "invalid prediction text:", "--auto", code=1)

    def test_invalid_forks(self) -> None:
        self.check("bad-fork", "fork not isolated", "--auto", code=1)
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "rpc.jsonl"
            self.check(
                "non-ephemeral-fork",
                "fork not isolated",
                "--auto",
                code=1,
                log_path=log,
            )
            events = self.read_log(log)
            self.assertTrue(any(e.get("method") == "thread/unsubscribe" for e in events))

    def test_prediction_disallowed_tool_aborts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "rpc.jsonl"
            self.check(
                "tool-in-predict",
                "disallowed tool item: commandExecution",
                "--auto",
                code=1,
                log_path=log,
            )
            events = self.read_log(log)
            self.assertTrue(any(e.get("method") == "turn/interrupt" for e in events))

    def test_crash_mid_prediction_has_no_broken_pipe_traceback(self) -> None:
        proc = self.check("crash-predict", "app-server closed", "--auto", code=1)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertNotIn("BrokenPipeError", proc.stderr)

    def test_timeout_mid_prediction_does_not_hang(self) -> None:
        started = time.monotonic()
        proc = self.run_case("timeout-predict", "--auto", timeout=5)
        elapsed = time.monotonic() - started
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("app-server timed out", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertLess(elapsed, 8.0, f"cleanup hung after timeout ({elapsed:.2f}s)")

    def test_workspace_write_model_and_prediction_effort(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "rpc.jsonl"
            self.check(
                "null",
                "predictor returned null",
                "--auto",
                "--workspace-write",
                "--model",
                "gpt-test",
                "--prediction-effort",
                "minimal",
                log_path=log,
            )
            events = self.read_log(log)
            start = next(e for e in events if e.get("method") == "thread/start")
            self.assertEqual(start["params"]["sandbox"], "workspace-write")
            self.assertEqual(start["params"]["model"], "gpt-test")
            self.assertEqual(start["params"]["approvalsReviewer"], "user")

            turns = [e["params"] for e in events if e.get("method") == "turn/start"]
            self.assertEqual(len(turns), 2)
            self.assertEqual(turns[0]["sandboxPolicy"]["type"], "workspaceWrite")
            self.assertFalse(turns[0]["sandboxPolicy"]["networkAccess"])
            self.assertEqual(turns[1]["sandboxPolicy"], {"type": "readOnly", "networkAccess": False})
            self.assertEqual(turns[1]["effort"], "minimal")
            self.assertEqual(turns[1]["summary"], "none")

    def test_prediction_effort_inherit_omits_effort(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "rpc.jsonl"
            self.check(
                "null",
                "predictor returned null",
                "--auto",
                "--prediction-effort",
                "inherit",
                log_path=log,
            )
            events = self.read_log(log)
            turns = [e["params"] for e in events if e.get("method") == "turn/start"]
            self.assertNotIn("effort", turns[1])
            self.assertEqual(turns[1]["summary"], "none")

    def test_resume_thread(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "rpc.jsonl"
            proc = self.check(
                "null",
                "Parent thread: existing-123",
                "--auto",
                "--resume",
                "existing-123",
                log_path=log,
            )
            self.assertIn("predictor returned null", proc.stdout)
            events = self.read_log(log)
            resume = next(e for e in events if e.get("method") == "thread/resume")
            self.assertEqual(resume["params"]["threadId"], "existing-123")
            self.assertTrue(resume["params"]["excludeTurns"])
            self.assertFalse(any(e.get("method") == "thread/start" for e in events))

    def test_items_fallback_and_phase_preference_and_blank_lines(self) -> None:
        proc = self.check("items-fallback", "worked on turn 1", "--auto")
        self.assertIn("repeated prediction", proc.stdout)
        proc2 = self.check("phase-order", "authoritative final answer", "--auto")
        self.assertIn("predictor returned null", proc2.stdout)
        self.assertNotIn("trailing commentary", proc2.stdout)
        self.check("blank-lines", "predictor returned null", "--auto")

    def test_json_output_and_verbose(self) -> None:
        proc = self.run_case("json-flow", "--auto", "--json", "--verbose")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["parent_thread_id"], "parent")
        self.assertEqual(payload["session_id"], "root")
        self.assertEqual(payload["stop_reason"], "null")
        self.assertEqual(payload["accepted_predictions"], ["Run the tests"])
        self.assertEqual(len(payload["turns"]), 2)
        self.assertIsNone(payload["error"])
        self.assertIn("[ralph]", proc.stderr)

    def test_missing_codex_binary_clean_error(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "ralph.py"),
                "Implement fixture",
                "--codex",
                "/nonexistent/codex-binary-composer-ralph",
                "--timeout",
                "5",
            ],
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("STOP:", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_cli_validation(self) -> None:
        for bad_args in (
            ["   "],
            ["Goal", "--max-followups", "11"],
            ["Goal", "--timeout", "2"],
            ["Goal", "--cwd", "/nonexistent/path/for/composer-ralph"],
            ["Goal", "--resume", "   "],
        ):
            with self.subTest(bad_args=bad_args):
                proc = subprocess.run(
                    [sys.executable, str(ROOT / "ralph.py"), *bad_args],
                    text=True,
                    capture_output=True,
                    timeout=10,
                )
                self.assertEqual(proc.returncode, 2)


class TestStopHook(unittest.TestCase):
    def run_hook(
        self,
        payload: str,
        receipts_dir: pathlib.Path | None,
    ) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if k != "COMPOSER_RALPH_RECEIPTS"}
        if receipts_dir is not None:
            env["COMPOSER_RALPH_RECEIPTS"] = str(receipts_dir)
        return subprocess.run(
            [sys.executable, str(ROOT / "hooks" / "stop.py")],
            input=payload,
            text=True,
            env=env,
            capture_output=True,
            timeout=10,
        )

    def test_hook_inert(self) -> None:
        proc = self.run_hook("not JSON", None)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_hook_valid_and_duplicate_immutable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipts = pathlib.Path(tmp)
            (receipts / "arm.json").write_text(
                json.dumps({"session_id": "sess-1"}),
                encoding="utf-8",
            )
            event = {
                "hook_event_name": "Stop",
                "session_id": "sess-1",
                "turn_id": "turn_1-abc",
                "stop_hook_active": False,
            }
            proc = self.run_hook(json.dumps(event), receipts)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, "")
            receipt_file = receipts / "turn_1-abc.json"
            self.assertEqual(
                json.loads(receipt_file.read_text(encoding="utf-8")),
                {"session_id": "sess-1", "turn_id": "turn_1-abc"},
            )
            # Duplicate event must not overwrite or leave temp files behind.
            receipt_file.write_text('{"sentinel":true}', encoding="utf-8")
            proc2 = self.run_hook(json.dumps(event), receipts)
            self.assertEqual(proc2.returncode, 0)
            self.assertEqual(receipt_file.read_text(encoding="utf-8"), '{"sentinel":true}')
            leftovers = [p.name for p in receipts.iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])

    def test_hook_rejects_bad_events_and_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipts = pathlib.Path(tmp)
            (receipts / "arm.json").write_text(
                json.dumps({"session_id": "sess-1"}),
                encoding="utf-8",
            )
            bad_payloads = [
                "[]",
                json.dumps(
                    {
                        "hook_event_name": "Stop",
                        "session_id": "sess-1",
                        "turn_id": "../escape",
                        "stop_hook_active": False,
                    }
                ),
                json.dumps(
                    {
                        "hook_event_name": "Stop",
                        "session_id": "sess-1",
                        "turn_id": "t1",
                        "stop_hook_active": True,
                    }
                ),
                json.dumps(
                    {
                        "hook_event_name": "Stop",
                        "session_id": "wrong-sess",
                        "turn_id": "t2",
                        "stop_hook_active": False,
                    }
                ),
                json.dumps(
                    {
                        "hook_event_name": "SessionStart",
                        "session_id": "sess-1",
                        "turn_id": "t3",
                        "stop_hook_active": False,
                    }
                ),
            ]
            for payload in bad_payloads:
                proc = self.run_hook(payload, receipts)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")
            self.assertEqual(sorted(p.name for p in receipts.iterdir()), ["arm.json"])


class TestHelpers(unittest.TestCase):
    def test_receipts_dir_prefers_outside_tmpdir_and_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as sandbox_root:
            root = pathlib.Path(sandbox_root).resolve()
            cwd = root / "workspace"
            fake_tmp = root / "tmp"
            fake_cache = root / "xdg-cache"
            cwd.mkdir()
            fake_tmp.mkdir()
            fake_cache.mkdir()
            with (
                mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(fake_cache)}),
                mock.patch.object(tempfile, "gettempdir", return_value=str(fake_tmp)),
            ):
                with ralph.create_receipts_dir(cwd) as receipts:
                    self.assertTrue(receipts.is_dir())
                    resolved = receipts.resolve()
                    self.assertTrue(
                        ralph._is_relative_to(resolved, (fake_cache / "composer-ralph").resolve())
                    )
                    self.assertFalse(ralph._is_relative_to(resolved, cwd))
                    self.assertFalse(ralph._is_relative_to(resolved, fake_tmp))
                self.assertFalse(receipts.exists())

    def test_receipts_dir_fallback_and_no_retry_after_yield(self) -> None:
        with tempfile.TemporaryDirectory() as sandbox_root:
            root = pathlib.Path(sandbox_root).resolve()
            cwd = root / "workspace"
            cwd.mkdir()
            blocker = root / "not-a-dir"
            blocker.write_text("file", encoding="utf-8")
            with (
                mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(blocker)}),
                mock.patch.object(pathlib.Path, "home", return_value=blocker),
            ):
                with ralph.create_receipts_dir(cwd) as receipts:
                    self.assertTrue(receipts.is_dir())
                    self.assertTrue(
                        ralph._is_relative_to(
                            receipts.resolve(),
                            pathlib.Path(tempfile.gettempdir()).resolve(),
                        )
                    )
                self.assertFalse(receipts.exists())

            # An OSError raised inside the `with` body must propagate directly without retrying.
            fake_cache = root / "cache"
            fake_tmp = root / "tmp"
            fake_cache.mkdir()
            fake_tmp.mkdir()
            with (
                mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(fake_cache)}),
                mock.patch.object(tempfile, "gettempdir", return_value=str(fake_tmp)),
            ):
                created: pathlib.Path | None = None
                with self.assertRaisesRegex(OSError, "boom"):
                    with ralph.create_receipts_dir(cwd) as receipts:
                        created = receipts
                        raise OSError("boom")
                assert created is not None
                self.assertFalse(created.exists())

    def test_norm_and_validation(self) -> None:
        self.assertEqual(ralph.norm("Run the tests"), ralph.norm("  run   THE tests. "))
        self.assertEqual(ralph.validate_prediction_text("  Keep going\nnext step  "), "Keep going\nnext step")
        with self.assertRaises(ralph.ProtocolError):
            ralph.validate_prediction_text("ok\x1b[31mred")
        with self.assertRaises(ralph.ProtocolError):
            ralph.validate_prediction_text("ok\rspoof")

    @unittest.skipUnless(os.name == "posix", "POSIX inherited pipe shutdown test")
    def test_rpc_close_does_not_block_on_inherited_stdout_descendant(self) -> None:
        # Spawn a server that starts a detached sleeping descendant inheriting stdout,
        # then verify RPC.close() returns promptly without waiting for the descendant.
        wrapper = (
            "import json, subprocess, sys, time\n"
            "child = subprocess.Popen(\n"
            "    [sys.executable, '-c', 'import time; time.sleep(4)'],\n"
            "    stdout=sys.stdout,\n"
            "    stderr=subprocess.DEVNULL,\n"
            "    start_new_session=True,\n"
            ")\n"
            "print(json.dumps({'id': 1, 'result': {'child_pid': child.pid}}), flush=True)\n"
            "for _ in sys.stdin:\n"
            "    pass\n"
        )
        rpc = ralph.RPC([sys.executable, "-c", wrapper], dict(os.environ), timeout=5)
        child_pid: int | None = None
        try:
            res = rpc.call("initialize", {})
            child_pid = res["child_pid"]
            started = time.monotonic()
            rpc.close()
            elapsed = time.monotonic() - started
            self.assertLess(elapsed, 1.5, f"RPC.close() blocked on inherited stdout ({elapsed:.2f}s)")
            self.assertFalse(rpc._reader.is_alive())
        finally:
            rpc.close()
            if child_pid is not None:
                try:
                    os.kill(child_pid, 9)
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main()
