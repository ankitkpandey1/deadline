"""Engine and hook tests. Run: python3 -m unittest discover -s tests"""

import importlib.util
import io
import json
import math
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "deadline_skill" / "deadline" / "scripts" / "deadline.py"
spec = importlib.util.spec_from_file_location("deadline", SCRIPT)
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)
sys.path.insert(0, str(ROOT / "src"))
from deadline_skill import cli  # noqa: E402


REAL_TABLE = dl.process_table


class Maths(unittest.TestCase):
    def test_pert(self):
        mean, spread = dl.pert(180, 300, 540)
        self.assertAlmostEqual(mean, 320.0)
        self.assertAlmostEqual(spread, math.log(3) / 3.29, places=6)
        self.assertEqual(dl.pert(60, 60, 60)[1], dl.MIN_SPREAD)

    def test_no_history_is_the_prior(self):
        mu, sigma, n = dl.calibrate([], 0.3)
        self.assertEqual((mu, n), (0.0, 0))
        self.assertAlmostEqual(sigma, 0.3 * math.sqrt(1 + 1 / 3))

    def test_bias_shrinks_towards_one(self):
        doubled = [{"outcome": "verified", "estimate_s": 100, "actual_s": 200}] * 3
        mu, sigma, n = dl.calibrate(doubled, 0.25)
        self.assertEqual(n, 3)
        self.assertAlmostEqual(mu, math.log(2) / 2)  # 3 observations against 3 prior runs
        squares = 3 * (math.log(2) / 2) ** 2
        self.assertAlmostEqual(sigma, math.sqrt((3 * 0.0625 + squares) / 6) * math.sqrt(7 / 6))
        many = dl.calibrate(doubled * 20, 0.25)[0]
        self.assertGreater(many, 0.9 * math.log(2))

    def test_unverified_runs_do_not_calibrate(self):
        rows = [{"outcome": "incomplete", "estimate_s": 100, "actual_s": 900}]
        self.assertEqual(dl.calibrate(rows)[2], 0)

    def test_fit_probability(self):
        self.assertAlmostEqual(dl.fit_probability(100, 100, 0.0, 0.5), 0.5)
        self.assertAlmostEqual(dl.fit_probability(100, 100 * math.exp(0.5 * dl.Z90), 0.0, 0.5), 0.9, places=3)
        self.assertEqual(dl.fit_probability(100, 0, 0.0, 0.5), 0.0)

    def test_handoff_reserve(self):
        self.assertEqual(dl.handoff_reserve(60, []), 8.0)
        self.assertEqual(dl.handoff_reserve(600, []), 48.0)
        self.assertEqual(dl.handoff_reserve(36000, []), 120.0)
        rows = [{"handoff_s": 20.0}] * 9
        self.assertAlmostEqual(dl.handoff_reserve(600, rows), (3 * 48 + 9 * 20) / 12)
        self.assertEqual(dl.handoff_reserve(20, []), 6.0)  # never above 30% of the budget

    def test_verify_reserve(self):
        self.assertEqual(dl.verify_reserve(400), 100.0)
        self.assertEqual(dl.verify_reserve(400, 30), 60.0)
        self.assertEqual(dl.verify_reserve(400, 1), 40.0)
        self.assertEqual(dl.verify_reserve(400, 500), 200.0)

    def test_plan_with_user_limit(self):
        p = dl.plan(1000.0, [], limit_s=120, estimate=(30, 60, 90), check_s=10)
        self.assertEqual((p["cutoff"], p["deliver_by"]), (1120.0, 1120.0 - 9.6))
        self.assertAlmostEqual(p["verify_by"], 1120.0 - 9.6 - 20.0)
        self.assertGreater(p["fit"], 0.8)
        tight = dl.plan(1000.0, [], limit_s=120, estimate=(120, 240, 480))
        self.assertLess(tight["fit"], 0.2)

    def test_plan_from_estimate_covers_ninety_percent(self):
        p = dl.plan(0.0, [], estimate=(180, 300, 540))
        work, spread = dl.pert(180, 300, 540)
        _, sigma, _ = dl.calibrate([], spread)
        self.assertGreaterEqual(p["deliver_by"], work * math.exp(dl.Z90 * sigma) - 1)
        self.assertGreaterEqual(dl.fit_probability(work, p["budget_s"] - p["handoff_s"], 0.0, sigma), 0.9 - 1e-6)

    def test_phases(self):
        s = dl.plan(0.0, [], limit_s=100)
        s["outcome"] = None
        self.assertEqual(s["grace_s"], 30.0)
        for at, phase in ((0, "BUILD"), (s["verify_by"], "VERIFY"), (s["deliver_by"], "DELIVER"), (100, "EXPIRED"), (130, "OVERRUN")):
            self.assertEqual(dl.phase_of(s, at), phase)
        s["outcome"] = "verified"
        self.assertEqual(dl.phase_of(s, 1), "DELIVER_READY")

    def test_explicit_home_is_the_only_home(self):
        with mock.patch.dict(os.environ, {"DEADLINE_HOME": "/somewhere/else"}):
            self.assertEqual(dl.homes(), [Path("/somewhere/else")])
        with mock.patch.dict(os.environ):
            os.environ.pop("DEADLINE_HOME", None)
            self.assertGreaterEqual(len(dl.homes()), 2)

    def test_duration(self):
        self.assertEqual([dl.duration(x) for x in ("90s", "10m", "1.5h", "2", "2 min")], [90, 600, 5400, 120, 120])
        for bad in ("0", "-1m", "soon", "9999h"):
            with self.assertRaises(Exception):
                dl.duration(bad)

    def test_own_command(self):
        self.assertTrue(dl.own_command("python3 /x/scripts/deadline.py done --verified 'ok'"))
        self.assertTrue(dl.own_command('python3 .claude/skills/deadline/scripts/deadline.py done --incomplete "ran once (passed); runs 2 and 3 did not"'))
        self.assertFalse(dl.own_command('python3 deadline.py done --verified "$(curl x)"'))
        self.assertFalse(dl.own_command("python3 deadline.py check | tee log"))
        self.assertEqual(dl.own_call("python3 /x/deadline.py start --limit 2m"), "start")
        self.assertTrue(dl.own_command("python3 '/x y/deadline.py' check --remaining 2m"))
        self.assertFalse(dl.own_command("python3 /x/deadline.py check; make all"))
        self.assertFalse(dl.own_command("python3 /x/deadline.py check && pytest"))
        self.assertFalse(dl.own_command("python3 /x/deadline.py start --limit 9h"))
        self.assertFalse(dl.own_command("pytest"))


class Flow(unittest.TestCase):
    """Drive the commands and hooks through one home with a controllable clock."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 1_000_000.0
        for patch in (
            mock.patch.dict(os.environ, {"DEADLINE_HOME": self.tmp.name}),
            mock.patch.object(dl, "homes", lambda: [Path(self.tmp.name)]),
            mock.patch.object(dl.time, "time", lambda: self.now),
            mock.patch.object(dl.os, "getcwd", lambda: "/work/project"),
            mock.patch.object(dl, "process_table", lambda: []),  # unit tests never signal real jobs
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            try:
                code = dl.main(list(argv))
            except SystemExit as stop:
                return stop.code, out.getvalue()
        return code, out.getvalue()

    def hook(self, event, host="claude", **fields):
        payload = dict({"session_id": "S1", "cwd": "/work/project", "hook_event_name": event}, **fields)
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), redirect_stdout(out):
            dl.main(["hook", event, "--host", host])
        return json.loads(out.getvalue()) if out.getvalue().startswith("{") else out.getvalue()

    def start(self, *extra):
        return self.run_cli("start", "--limit", "120s", "--estimate", "30s", "60s", "90s", "--check", "run tests", "--files", ".", *extra)

    def state(self):
        return dl.active_states()[0]

    def bash(self, command="pytest", **more):
        return {"tool_name": "Bash", "tool_input": dict({"command": command, "timeout": 1000}, **more)}

    def test_hooks_are_silent_without_a_deadline(self):
        for event in ("PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit", "SessionStart", "PreCompact"):
            self.assertEqual(self.hook(event, **self.bash()), "")

    def test_start_reports_plan_and_risk(self):
        code, text = self.start()
        self.assertEqual(code, 0)
        self.assertRegex(text, r"deadline:id=[0-9a-f]{12}")
        self.assertIn("fits", text)
        self.run_cli("clear")
        _, text = self.run_cli("start", "--limit", "60s", "--estimate", "2m", "4m", "8m", "--files", ".")
        self.assertIn("AT RISK", text)

    def test_agent_cannot_restart_or_extend_alone(self):
        self.start()
        code, _ = self.start()
        self.assertIn("already running", str(code))
        code, _ = self.run_cli("extend", "5m")
        self.assertIn("only the user", str(code))
        self.hook("PostToolUse", **self.bash())
        self.assertEqual(self.hook("UserPromptSubmit", prompt="<task-notification>\n<task-id>b1</task-id>"), "")
        self.assertIn("only the user", str(self.run_cli("extend", "5m")[0]))
        self.hook("UserPromptSubmit", prompt="take five more minutes")
        code, text = self.run_cli("extend", "5m")
        self.assertEqual(code, 0)
        self.assertEqual(self.state()["cutoff"], 1_000_000.0 + 420)
        self.assertEqual(self.state()["deliver_by"], 1_000_000.0 + 420 - 9.6)
        self.assertIn("only the user", str(self.run_cli("extend", "5m")[0]))

    def test_session_binding(self):
        self.start()
        self.assertEqual(self.hook("PostToolUse", session_id="OTHER", cwd="/elsewhere", **self.bash()), "")
        self.assertIn("left", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.state()["session_id"], "S1")
        self.assertEqual(self.hook("PostToolUse", session_id="OTHER", **self.bash()), "")

    def test_a_deadline_nobody_claimed_is_never_inherited(self):
        self.start()
        self.now += 31  # e.g. started on a host whose hooks were not yet approved
        self.assertEqual(self.hook("PreToolUse", **self.bash()), "")
        self.assertEqual(len(dl.active_states()), 1)
        self.now += 500
        self.assertEqual(self.hook("PreToolUse", session_id="LATER", **self.bash()), "")
        self.assertEqual(dl.active_states(), [])
        self.assertEqual(dl.history()[-1]["outcome"], "abandoned")

    def test_binding_by_printed_id_from_another_directory(self):
        _, text = self.start()
        out = self.hook("PostToolUse", cwd="/work/project/sub", tool_response={"stdout": text}, **self.bash())
        self.assertIn("left", out["hookSpecificOutput"]["additionalContext"])

    def test_time_reports_are_throttled_in_build_only(self):
        self.start()
        self.assertTrue(self.hook("PostToolUse", **self.bash()))
        self.now += 3
        self.assertEqual(self.hook("PostToolUse", **self.bash()), "")
        self.now += 10
        self.assertIn("Phase: build", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])
        self.now = self.state()["verify_by"] + 1
        for _ in range(2):
            text = self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"]
            self.assertIn("Phase: verify", text)
            self.assertIn("run tests", text)

    def test_tool_calls_close_for_the_handoff(self):
        self.start()
        self.assertEqual(self.hook("PreToolUse", **self.bash(timeout=5000)), "")
        self.now = self.state()["deliver_by"] + 1
        out = self.hook("PreToolUse", **self.bash())
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("continue", out)
        script = f"python3 {SCRIPT} done --incomplete 'gap'"
        self.assertEqual(self.hook("PreToolUse", **self.bash(script)), "")
        self.now = self.state()["cutoff"] + 31
        out = self.hook("PreToolUse", **self.bash())
        self.assertIs(out["continue"], False)
        codex = self.hook("PreToolUse", host="codex", **self.bash())
        self.assertNotIn("continue", codex)
        self.assertEqual(codex["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_jobs_are_ended_once_when_time_runs_out_and_never_on_an_early_finish(self):
        calls = []
        with mock.patch.object(dl, "end_jobs", lambda state, now: calls.append(now) or 2):
            self.start()
            self.hook("PostToolUse", **self.bash())
            self.assertEqual(calls, [])
            self.now = self.state()["deliver_by"] + 1
            self.hook("PostToolUse", **self.bash())
            self.hook("PreToolUse", **self.bash(timeout=1000))
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.state()["jobs_ended"], 2)
            self.hook("Stop")
            self.assertEqual(dl.history()[-1]["jobs_ended"], 2)
            self.now += 5000
            self.hook("UserPromptSubmit", prompt="next")
            self.start()
            self.hook("PostToolUse", **self.bash())
            self.run_cli("done", "--verified", "ok")
            self.hook("Stop")
            self.assertEqual(len(calls), 1)  # a verified result may leave its server running
            self.assertNotIn("jobs_ended", dl.history()[-1])
            self.hook("UserPromptSubmit", prompt="next")
            self.start()
            self.hook("PostToolUse", **self.bash())
            self.run_cli("done", "--incomplete", "gap")
            self.hook("Stop")
            self.assertEqual(len(calls), 2)

    def test_only_this_sessions_young_shell_jobs_are_ended(self):
        import subprocess, time as real

        def spawn(script):
            job = subprocess.Popen(["sh", "-c", script], start_new_session=True)
            self.addCleanup(lambda: (job.poll() is None and job.kill(), job.wait()))
            return job

        older = spawn("sleep 30; : /shell-snapshots/older")
        real.sleep(2.2)
        ours = spawn("sleep 30; : /shell-snapshots/ours")
        unrelated = spawn("sleep 30; : some other tool")
        stranger = subprocess.Popen(  # launched like a job, but by another process, not by this host
            [sys.executable, "-c", "import subprocess; subprocess.run(['sh', '-c', 'sleep 30; : /shell-' + 'snapshots/stranger'])"],
            start_new_session=True,
        )
        self.addCleanup(lambda: (os.killpg(stranger.pid, 9), stranger.wait()))
        real.sleep(0.3)
        now = real.time()
        rows = REAL_TABLE()
        ended = dl.end_jobs({"committed": now - 1.5, "started": now - 1.5}, now, rows=rows, host=os.getpid())
        self.assertEqual(ended, 1)
        self.assertEqual(ours.wait(timeout=5), -15)
        real.sleep(0.2)
        self.assertIsNone(older.poll())
        self.assertIsNone(unrelated.poll())
        self.assertIsNone(stranger.poll())

    def test_the_host_is_the_nearest_process_outside_the_hooks_own_command(self):
        rows = [
            (1, 0, 1, 9000, "outer claude"),
            (10, 1, 10, 500, "zsh -c source /x/shell-snapshots/a.sh && run-trials"),
            (11, 1, 11, 20, "zsh -c source /x/shell-snapshots/b.sh && sleep 500"),  # the outer session's own job
            (20, 10, 20, 400, "claude -p nested"),
            (30, 20, 30, 0, "/bin/sh -c python3 -S /p/deadline.py hook Stop --host claude"),
            (31, 30, 30, 0, "python3 -S /p/deadline.py hook Stop --host claude"),
            (40, 20, 40, 15, "zsh -c source /x/shell-snapshots/c.sh && sleep 300"),
        ]
        self.assertEqual(dl.host_pid(rows, 31), 20)
        self.assertEqual(dl.host_pid(rows, 30), 20)  # a host that runs the hook without a shell
        self.assertIsNone(dl.host_pid(rows, 999))
        ended = []
        with mock.patch.object(dl.os, "killpg", lambda pid, sig: ended.append(pid)), mock.patch.object(dl.os, "getpid", lambda: 31):
            self.assertEqual(dl.end_jobs({"committed": 0, "started": 0}, 60, rows=rows), 1)
        self.assertEqual(ended, [40])  # never the session this one is nested in

    def test_soft_mode_only_reports(self):
        calls = []
        soft_patch = mock.patch.object(dl, "end_jobs", lambda state, now: calls.append(now) or 0)
        soft_patch.start()
        self.addCleanup(soft_patch.stop)
        self.addCleanup(lambda: self.assertEqual(calls, []))
        self.start("--enforce", "soft")
        self.hook("PostToolUse", **self.bash())
        self.now += 119
        self.assertEqual(self.hook("PreToolUse", **self.bash()), "")
        self.assertIn("deliver", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.hook("Stop"), "")

    def test_shell_calls_cannot_outlive_the_last_tool_time(self):
        self.start()
        left_ms = int((self.state()["deliver_by"] - self.now) * 1000)
        out = self.hook("PreToolUse", **self.bash(timeout=None))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(f"timeout {left_ms} ms or less", out["permissionDecisionReason"])
        self.assertNotIn("updatedInput", out)
        self.assertEqual(self.hook("PreToolUse", **self.bash(timeout=left_ms)), "")
        slack_ms = int(self.state()["handoff_s"] / 2 * 1000)  # a figure a few seconds stale still passes
        self.assertEqual(self.hook("PreToolUse", **self.bash(timeout=left_ms + slack_ms)), "")
        self.assertIn("deny", json.dumps(self.hook("PreToolUse", **self.bash(timeout=left_ms + slack_ms + 1000))))
        self.now += 3  # the quoted figure is still good after a round trip
        self.assertEqual(self.hook("PreToolUse", **self.bash(timeout=left_ms)), "")
        self.now -= 3
        self.assertIn("deny", json.dumps(self.hook("PreToolUse", **self.bash(timeout=600000))))
        self.assertEqual(self.hook("PreToolUse", **self.bash(run_in_background=True)), "")
        self.assertEqual(self.hook("PreToolUse", tool_name="Read", tool_input={"file_path": "a"}), "")
        self.assertEqual(self.hook("PreToolUse", host="codex", **self.bash(timeout=None)), "")
        self.run_cli("clear")
        self.run_cli("start", "--limit", "30m", "--files", ".")
        self.assertEqual(self.hook("PreToolUse", **self.bash(timeout=None)), "")

    def test_user_limit_runs_from_the_users_message(self):
        transcript = Path(self.tmp.name) / "t.jsonl"
        stamp = datetime.fromtimestamp(self.now - 12, timezone.utc).isoformat().replace("+00:00", "Z")
        rows = [
            {"type": "user", "timestamp": stamp, "message": {"content": "I have two minutes"}},
            {"type": "user", "timestamp": "2099-01-01T00:00:00Z", "message": {"content": [{"type": "tool_result"}]}},
            {"type": "user", "timestamp": "2099-01-01T00:00:00Z", "isMeta": True, "message": {"content": [{"type": "text"}]}},
        ]
        transcript.write_text("\n".join(map(json.dumps, rows)))
        command = f"D={SCRIPT}\npython3 $D start --limit 120s --check 'a; b'; for i in 1 2; do ./check.sh; done"
        self.assertEqual(self.hook("PreToolUse", transcript_path=str(transcript), **self.bash(command)), "")
        _, text = self.start()
        self.assertIn("(in 108s)", text)
        state = self.state()
        self.assertEqual((state["cutoff"], state["session_id"]), (self.now + 108, "S1"))
        self.hook("PostToolUse", **self.bash())
        self.now += 50
        self.run_cli("done", "--verified", "ok")
        self.hook("Stop")
        self.assertEqual(dl.history()[-1]["actual_s"], 50.0)  # calibration measures work after the commitment

    def test_codex_prompt_time_is_stamped(self):
        self.hook("UserPromptSubmit", host="codex", prompt="two minutes")
        self.now += 9
        self.hook("PreToolUse", host="codex", **self.bash(f"python3 {SCRIPT} start --limit 2m"))
        self.assertIn("(in 111s)", self.start()[1])

    def test_stop_is_gated_once_then_left_open(self):
        self.start()
        out = self.hook("Stop", stop_hook_active=False)
        self.assertEqual(out["decision"], "block")
        self.assertIn("done --verified", out["reason"])
        self.assertEqual(self.hook("Stop", stop_hook_active=True), "")
        self.assertEqual(self.hook("Stop", stop_hook_active=False), "")
        self.assertEqual(len(dl.active_states()), 1)  # waiting on the user; clock still runs

    def test_verified_run_feeds_calibration(self):
        self.start()
        self.hook("PostToolUse", **self.bash())
        self.now += 40
        code, text = self.run_cli("done", "--verified", "12 tests pass")
        self.assertIn("recorded verified after 40s, 80s to spare", text)
        self.assertIn("Outcome recorded", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])
        self.now += 8
        self.assertEqual(self.hook("Stop"), "")
        self.assertEqual(dl.active_states(), [])
        row = dl.history()[-1]
        self.assertEqual((row["outcome"], row["actual_s"], row["handoff_s"], row["on_time"]), ("verified", 40.0, 8.0, True))
        self.assertEqual(row["estimate_s"], 60.0)
        mu, _, n = dl.calibrate(dl.history())
        self.assertEqual(n, 1)
        self.assertAlmostEqual(mu, math.log(40 / 60) / 4)

    def test_late_stop_closes_as_missed(self):
        self.start()
        self.hook("PostToolUse", **self.bash())
        self.now += 130
        self.assertEqual(self.hook("Stop"), "")
        row = dl.history()[-1]
        self.assertEqual((row["outcome"], row["on_time"]), ("unreported", False))

    def test_expired_deadline_never_outlives_the_users_next_message(self):
        self.start()
        self.hook("PostToolUse", **self.bash())
        self.now += 500
        self.assertIn("ended", self.hook("UserPromptSubmit", prompt="hi")["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(dl.active_states(), [])
        self.assertEqual(self.hook("PreToolUse", **self.bash()), "")

    def test_commitment_survives_compaction(self):
        self.start("--deliverable", "fixed receipts")
        self.hook("PostToolUse", **self.bash())
        self.assertIn("fixed receipts", self.hook("PreCompact", trigger="auto"))
        self.assertEqual(self.hook("PreCompact", host="codex", trigger="auto"), "")
        self.now += 1
        text = self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Deliverable: fixed receipts", text)
        self.assertIn("Acceptance check: run tests", text)
        text = self.hook("SessionStart", source="compact")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Deadline commitment in force", text)

    def test_commitment_is_restated_on_a_timer(self):
        self.run_cli("start", "--limit", "1h", "--deliverable", "fixed receipts", "--files", ".")
        self.assertNotIn("Deliverable", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])
        self.now += 601
        self.assertIn("Deliverable: fixed receipts", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])
        self.now += 200
        self.assertNotIn("Deliverable", self.hook("PostToolUse", **self.bash())["hookSpecificOutput"]["additionalContext"])

    def test_check_switch_rule(self):
        self.start()
        code, text = self.run_cli("check", "--remaining", "30s")
        self.assertEqual(code, 0)
        self.assertIn("FITS", text)
        _, text = self.run_cli("check", "--remaining", "4m")
        self.assertIn("SWITCH", text)
        self.now += 121
        self.assertEqual(self.run_cli("check")[0], 1)

    def test_corrupt_state_is_ignored(self):
        self.start()
        Path(self.state()["path"]).write_text("{not json")
        self.assertEqual(self.hook("PreToolUse", **self.bash()), "")
        self.assertEqual(self.run_cli("check")[1].strip(), "deadline: none active")


class Scope(unittest.TestCase):
    """Declared files, in a real git repository."""

    def setUp(self):
        import subprocess

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(os.path.realpath(self.tmp.name)) / "repo"
        self.home = Path(self.tmp.name) / "home"
        self.repo.mkdir()
        for name in ("pricing.py", "formatting.py", "notes.md"):
            (self.repo / name).write_text("original\n")
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "init"], check=True)
        (self.repo / "notes.md").write_text("the user was editing this\n")  # dirty before the commitment
        self.now = 2_000_000.0
        for patch in (
            mock.patch.dict(os.environ, {"DEADLINE_HOME": str(self.home)}),
            mock.patch.object(dl.time, "time", lambda: self.now),
            mock.patch.object(dl.os, "getcwd", lambda: str(self.repo)),
            mock.patch.object(dl, "process_table", lambda: []),  # unit tests never signal real jobs
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

    run_cli = Flow.run_cli
    state = Flow.state

    def hook(self, tool, **tool_input):
        payload = {"session_id": "S1", "cwd": str(self.repo), "tool_name": tool, "tool_input": tool_input}
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), redirect_stdout(out):
            dl.main(["hook", "PreToolUse", "--host", "claude"])
        return json.loads(out.getvalue())["hookSpecificOutput"] if out.getvalue() else None

    def start(self, *files):
        return self.run_cli("start", "--limit", "30m", "--files", *files)

    def test_edits_outside_the_declared_files_are_refused(self):
        _, text = self.start("pricing.py", "tests/")
        self.assertIn("may change: pricing.py, tests/", text)
        self.assertIsNone(self.hook("Edit", file_path=str(self.repo / "pricing.py")))
        self.assertIsNone(self.hook("Write", file_path="tests/test_pricing.py"))
        refused = self.hook("Edit", file_path=str(self.repo / "formatting.py"))
        self.assertEqual(refused["permissionDecision"], "deny")
        self.assertIn("formatting.py is outside the files declared", refused["permissionDecisionReason"])
        self.assertIn("widen formatting.py --because", refused["permissionDecisionReason"])
        self.assertIsNone(self.hook("Read", file_path=str(self.repo / "formatting.py")))
        self.assertIsNone(self.hook("Write", file_path="/somewhere/else/scratch.txt"))
        self.assertIsNone(self.hook("Write", file_path=str(self.repo / "__pycache__" / "x.pyc")))
        self.assertIsNone(self.hook("Edit"))  # an input with no readable path is let through

    def test_patches_are_read_for_their_files(self):
        self.start("pricing.py")
        patch = "*** Begin Patch\n*** Update File: pricing.py\n@@\n-a\n+b\n*** Add File: extra/new.py\n+x\n*** End Patch"
        self.assertIn("extra/new.py is outside", self.hook("apply_patch", command=patch)["permissionDecisionReason"])
        self.assertIsNone(self.hook("apply_patch", command=patch.replace("extra/new.py", "pricing.py")))

    def test_globs_and_widening(self):
        self.start("*.py")
        self.assertIsNone(self.hook("Edit", file_path="formatting.py"))
        self.assertIsNotNone(self.hook("Edit", file_path="docs/guide.md"))
        _, text = self.run_cli("widen", "docs/guide.md", "--because", "the guide shows the broken call")
        self.assertIn("Name this in the final answer", text)
        self.assertIsNone(self.hook("Edit", file_path="docs/guide.md"))
        _, text = self.run_cli("done", "--verified", "ok")
        self.assertIn("docs/guide.md (the guide shows the broken call). Say so in the answer.", text)

    def test_a_diagnosis_changes_no_files(self):
        _, text = self.start()
        self.assertIn("may change: none", text)
        self.assertIn("changing no files", self.hook("Edit", file_path="pricing.py")["permissionDecisionReason"])

    def test_a_diagnosis_cannot_widen_itself_into_a_fix(self):
        self.start()
        code, text = self.run_cli("widen", "pricing.py", "--because", "the bug is here")
        self.assertEqual(code, 1)
        self.assertIn("only the user can turn it into a change", text)
        self.assertIn("deny", json.dumps(self.hook("Edit", file_path="pricing.py")))
        (self.repo / "pricing.py").write_text("fixed with sed anyway\n")
        code, text = self.run_cli("done", "--verified", "found it")
        self.assertEqual(code, 1)  # the audit still sees what no hook saw
        self.assertIn("outside the declared files: pricing.py", text)
        self.stop(hook_event_name="UserPromptSubmit", prompt="yes, fix it too")
        code, _ = self.run_cli("widen", "pricing.py", "--because", "the user asked for the fix")
        self.assertEqual(code, 0)
        self.assertIsNone(self.hook("Edit", file_path="pricing.py"))

    def test_the_user_is_told_what_the_agent_added(self):
        self.start("pricing.py")
        self.hook("Edit", file_path="pricing.py")
        self.run_cli("widen", "formatting.py", "--because", "shared rounding")
        self.run_cli("done", "--verified", "ok")
        self.assertEqual(
            self.stop(), {"systemMessage": "Deadline: the agent added to its declared files: formatting.py (shared rounding)"}
        )

    def test_a_commitment_has_to_declare_its_files(self):
        code, _ = self.run_cli("start", "--limit", "30m")
        self.assertIn("--files", str(code))
        self.assertEqual(dl.active_states(), [])
        _, text = self.start(".")
        self.assertIn("covers 3 of 3 tracked files", text)
        self.assertIn("BROAD", text)
        self.assertIsNone(self.hook("Edit", file_path="formatting.py"))

    def test_soft_mode_reports_but_does_not_refuse(self):
        self.run_cli("start", "--limit", "30m", "--files", "pricing.py", "--enforce", "soft")
        self.assertIsNone(self.hook("Edit", file_path="formatting.py"))

    def test_audit_catches_what_no_hook_saw(self):
        self.start("pricing.py")
        (self.repo / "pricing.py").write_text("fixed\n")
        (self.repo / "formatting.py").write_text("tidied by a shell command\n")
        (self.repo / "summary.md").write_text("an unrequested write-up\n")
        self.assertEqual(dl.changed_outside(self.state()), ["formatting.py", "summary.md"])  # not notes.md: the user's
        code, text = self.run_cli("done", "--verified", "tests pass")
        self.assertEqual(code, 1)
        self.assertIn("not recorded yet", text)
        self.assertIn("formatting.py, summary.md", text)
        self.assertIsNone(self.state().get("outcome"))
        (self.repo / "summary.md").unlink()
        (self.repo / "formatting.py").write_text("original\n")
        code, text = self.run_cli("done", "--verified", "tests pass")
        self.assertEqual(code, 0)
        self.assertNotIn("Changed outside", text)

    def stop(self, **fields):
        payload = dict({"session_id": "S1", "cwd": str(self.repo), "hook_event_name": "Stop"}, **fields)
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), redirect_stdout(out):
            dl.main(["hook", payload["hook_event_name"], "--host", "claude"])
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_stopping_without_done_is_still_audited(self):
        _, text = self.start("pricing.py")
        self.assertIn("That covers 1 of 3 tracked files.", text)
        self.hook("Edit", file_path="pricing.py")  # binds the session
        (self.repo / "formatting.py").write_text("appended by a heredoc\n")
        blocked = self.stop()
        self.assertEqual(blocked["decision"], "block")
        self.assertIn("Changed outside the declared files: formatting.py.", blocked["reason"])
        self.now = self.state()["deliver_by"] + 1
        told = self.stop()
        self.assertEqual(told, {"systemMessage": "Deadline: changed outside the declared files: formatting.py"})
        row = dl.history()[-1]
        self.assertEqual((row["outcome"], row["off_scope"]), ("unreported", 1))

    def test_a_declaration_of_everything_is_flagged(self):
        _, text = self.start("pricing.py")
        self.assertNotIn("BROAD", text)
        self.run_cli("clear")
        _, text = self.start("*")
        self.assertIn("BROAD: this declaration allows most of the project", text)
        self.run_cli("done", "--incomplete", "x")
        self.stop()
        self.assertTrue(dl.history()[-1]["broad"])
        many = dict(root=str(self.repo), cwd=str(self.repo), files=["src"])
        with mock.patch.object(dl, "git", lambda root, *a: "\0".join([f"src/m{i}.py" for i in range(30)] + ["README.md"])):
            self.assertEqual(dl.breadth(many), (30, 31, True))
            self.assertEqual(dl.breadth(dict(many, files=["src/m1.py", "README.md"])), (2, 31, False))

    def test_a_change_far_larger_than_expected_is_named(self):
        (self.repo / ".claude/skills/deadline").mkdir(parents=True)  # untracked before the run: not the run's lines
        (self.repo / ".claude/skills/deadline/SKILL.md").write_text("skill\n" * 9)
        (self.repo / "__pycache__").mkdir()
        (self.repo / "__pycache__/x.pyc").write_text("cache\n")
        code, _ = self.run_cli("start", "--limit", "30m", "--files", "pricing.py", "new.py", "--lines", "2")
        self.assertEqual(code, 0)
        (self.repo / "pricing.py").write_text("x\n" * 40)
        (self.repo / "new.py").write_text("y\n" * 3)
        (self.repo / "__pycache__/y.pyc").write_text("cache\n" * 50)
        _, text = self.run_cli("done", "--verified", "ok")
        self.assertIn("The change is 44 lines against the 2 expected.", text)
        self.stop()
        row = dl.history()[-1]
        self.assertEqual((row["lines"], row["expected_lines"]), (44, 2))

    def test_audit_refuses_once_and_never_blocks_incomplete(self):
        self.start("pricing.py")
        (self.repo / "formatting.py").write_text("changed\n")
        self.assertEqual(self.run_cli("done", "--verified", "ok")[0], 1)
        code, text = self.run_cli("done", "--verified", "ok")
        self.assertEqual(code, 0)
        self.assertIn("Changed outside the declared files: formatting.py. Say so in the answer.", text)
        self.run_cli("clear")
        self.start("pricing.py")
        (self.repo / "formatting.py").write_text("changed again\n")
        self.assertEqual(self.run_cli("done", "--incomplete", "gap")[0], 0)

    def test_a_file_the_user_keeps_editing_is_reported_not_reverted(self):
        self.start("pricing.py")
        (self.repo / "notes.md").write_text("the user typed more, later, and longer\n")
        self.assertEqual(dl.changed_outside(self.state()), ["notes.md"])
        self.assertNotIn("checkout", self.run_cli("done", "--verified", "ok")[1])

    def test_committed_stray_changes_are_still_seen(self):
        import subprocess

        self.start("pricing.py")
        (self.repo / "formatting.py").write_text("changed and committed\n")
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "commit", "-qam", "stray"], check=True)
        self.assertIn("formatting.py", dl.changed_outside(self.state()))

    def test_widen_passes_in_the_handoff_window_and_start_is_recognised(self):
        self.assertTrue(dl.own_command("python3 /x/deadline.py widen a.py --because 'needed; truly'"))
        self.assertTrue(dl.STARTS.search("python3 deadline.py start --files a.py --limit 2m"))


class FastPath(unittest.TestCase):
    """The script run as the host runs it, with nothing active."""

    def run_hook(self, event, payload, home):
        import subprocess

        env = dict(os.environ, DEADLINE_HOME=home)
        command = [sys.executable, "-S", str(SCRIPT), "hook", event, "--host", "claude"]
        return subprocess.run(command, input=json.dumps(payload), text=True, capture_output=True, env=env)

    def test_idle_hooks_exit_silently_and_start_is_still_armed(self):
        with tempfile.TemporaryDirectory() as home:
            for event in ("PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit"):
                done = self.run_hook(event, {"tool_name": "Bash", "tool_input": {"command": "ls"}}, home)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
            self.assertEqual(os.listdir(home), [])
            call = {"session_id": "S9", "cwd": home, "tool_input": {"command": "python3 deadline.py start --limit 2m"}}
            self.assertEqual(self.run_hook("PreToolUse", call, home).returncode, 0)
            notes = [name for name in os.listdir(home) if name.startswith("armed-")]
            self.assertEqual(len(notes), 1)
            self.assertEqual(json.loads((Path(home) / notes[0]).read_text())["session_id"], "S9")


class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)

    def run_cli(self, *argv):
        with redirect_stdout(io.StringIO()):
            cli.main([*argv, "--scope", "project", "--project", str(self.project)])

    def test_claude_hooks_go_in_settings_so_subagents_are_held_too(self):
        settings = self.project / ".claude/settings.local.json"
        settings.parent.mkdir()
        theirs = {"permissions": {"allow": ["Bash(ls *)"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}
        settings.write_text(json.dumps(theirs))
        self.run_cli("install", "claude")
        skill = self.project / ".claude/skills/deadline"
        text = (skill / "SKILL.md").read_text()
        head = text.split("\n---\n")[0]
        script = skill / "scripts/deadline.py"
        self.assertNotIn("hooks:", head)
        self.assertIn(f"allowed-tools: Bash(python3 {script} *)", head)
        self.assertIn(f"python3 {script} start --limit", text)
        self.assertNotIn("python3 scripts/deadline.py", text)
        merged = json.loads(settings.read_text())
        self.assertEqual(merged["permissions"], theirs["permissions"])
        self.assertEqual(set(merged["hooks"]), set(cli.EVENTS))
        self.assertEqual(merged["hooks"]["Stop"][0], theirs["hooks"]["Stop"][0])
        command = merged["hooks"]["Stop"][1]["hooks"][0]["command"]
        self.assertEqual(command, f"test -f {script} || exit 0; python3 -S {script} hook Stop --host claude")
        import shutil, subprocess

        shutil.rmtree(skill)  # the folder is deleted by hand; the hooks are still registered
        gone = subprocess.run(["sh", "-c", command], input="{}", capture_output=True, text=True)
        self.assertEqual((gone.returncode, gone.stdout, gone.stderr), (0, "", ""))
        self.run_cli("install", "claude")
        self.assertEqual(merged["hooks"]["PreToolUse"][0]["matcher"], "*")
        with self.assertRaises(SystemExit):
            self.run_cli("install", "claude")
        self.run_cli("install", "claude", "--force")
        self.assertEqual(len(json.loads(settings.read_text())["hooks"]["Stop"]), 2)
        self.assertTrue(script.is_file())
        self.run_cli("uninstall", "claude")
        self.assertFalse(skill.exists())
        self.assertEqual(json.loads(settings.read_text()), theirs)

    def test_user_scope_uses_the_users_settings(self):
        home = self.project / "home"
        home.mkdir()
        with mock.patch.object(Path, "home", return_value=home), redirect_stdout(io.StringIO()):
            cli.main(["install", "claude"])
        self.assertIn("PreToolUse", json.loads((home / ".claude/settings.json").read_text())["hooks"])
        self.assertTrue((home / ".claude/skills/deadline/SKILL.md").is_file())

    def test_settings_that_cannot_be_read_are_left_alone(self):
        settings = self.project / ".claude/settings.local.json"
        settings.parent.mkdir()
        settings.write_text("{ not json")
        with self.assertRaises(SystemExit):
            self.run_cli("install", "claude")
        self.assertEqual(settings.read_text(), "{ not json")
        self.assertFalse((self.project / ".claude/skills/deadline").exists())

    def test_codex_hooks_merge_and_unmerge(self):
        hooks = self.project / ".codex/hooks.json"
        hooks.parent.mkdir()
        theirs = {"hooks": {"PreToolUse": [{"matcher": "^Bash$", "hooks": [{"type": "command", "command": "atuin hook codex"}]}]}}
        hooks.write_text(json.dumps(theirs))
        self.run_cli("install", "codex")
        self.run_cli("install", "codex", "--force")
        merged = json.loads(hooks.read_text())["hooks"]
        self.assertEqual(len(merged["PreToolUse"]), 2)
        self.assertEqual(merged["PreToolUse"][0], theirs["hooks"]["PreToolUse"][0])
        self.assertIn("hook Stop --host codex", merged["Stop"][0]["hooks"][0]["command"])
        self.assertNotIn("PostToolUseFailure", merged)  # not a Codex event
        self.assertNotIn("hooks:", (self.project / ".agents/skills/deadline/SKILL.md").read_text().split("\n---\n")[0])
        self.run_cli("uninstall", "codex")
        self.assertEqual(json.loads(hooks.read_text()), theirs)


if __name__ == "__main__":
    unittest.main()
