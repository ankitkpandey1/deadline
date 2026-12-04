#!/usr/bin/env python3
"""Deadline: commit to a wall-clock cutoff, budget it, and let the host enforce it.

One file, standard library only, Python 3.9+. The agent runs the subcommands;
the agent host runs `hook EVENT` on its lifecycle events.

Model. A run's duration is A = E * exp(r) with r ~ Normal(mu, sigma^2), where E
is the three-point (PERT) estimate. mu and sigma are learned from finished runs
and shrink towards the stated estimate while history is short. Every threshold
the hooks act on is derived from that model and from measured handoff times.
"""

import os
import sys

PIPED = None  # the hook event, once read from stdin


def nothing_to_do():
    """Whether this is a hook call with no deadline to serve, decided before
    the slower imports: most hook calls in most sessions end here."""
    global PIPED
    if os.name != "posix" or len(sys.argv) < 3 or sys.argv[1] != "hook":
        return False
    if sys.argv[2] == "UserPromptSubmit" and "codex" in sys.argv:
        return False  # the prompt time is noted for a later start
    home = os.environ.get("DEADLINE_HOME")
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    for home in [home] if home else [os.path.join(state, "deadline"), "/tmp/deadline-%d" % os.getuid()]:
        try:
            if any(name.endswith(".json") for name in os.listdir(os.path.join(home, "active"))):
                return False
        except OSError:
            pass
    if sys.argv[2] != "PreToolUse" or sys.stdin.isatty():
        return True
    PIPED = sys.stdin.read()
    return "start" not in PIPED  # a start call is about to need the request time


if __name__ == "__main__" and nothing_to_do():
    raise SystemExit(0)

import json  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

# argparse, datetime, shlex, tempfile and uuid are imported where they are used:
# the hooks run around every tool call and must start fast.

Z80, Z90 = 0.8416, 1.2816  # standard normal quantiles
PRIOR_RUNS = 3  # pseudo-observations behind every prior
MIN_SPREAD = 0.25  # floor on sigma: stated ranges are overconfident
HISTORY_WINDOW = 50
TARGET_FIT = 0.80  # below this a fixed limit is reported as at risk
STARTS = re.compile(r"\bstart\s+--(limit|estimate|verify|deliverable|check|enforce|files)\b")
WRITERS = ("Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch")
RESIDUE = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".venv", ".git"}
CLAIM_SECONDS = 30  # how long a new deadline waits for its session to pick it up
RESTATE_SECONDS = 600  # the commitment is repeated this often, whatever the context kept
DEFAULT_SHELL_TIMEOUT_MS = 120000  # what a host applies when a shell call names none


# ---------------------------------------------------------------- maths


def normal_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def pert(low, likely, high):
    """Mean of the three-point estimate and the spread of its log."""
    mean = (low + 4.0 * likely + high) / 6.0
    spread = math.log(high / low) / (2 * 1.645) if high > low > 0 else 0.0
    return mean, max(spread, MIN_SPREAD)


def calibrate(rows, stated_spread=MIN_SPREAD):
    """Posterior bias and predictive spread of log(actual / estimate).

    Normal-normal shrinkage with PRIOR_RUNS pseudo-observations at zero bias
    and at the stated spread. Returns (mu, sigma_predictive, n).
    """
    logs = [
        max(-3.0, min(3.0, math.log(r["actual_s"] / r["estimate_s"])))
        for r in rows[-HISTORY_WINDOW:]
        if r.get("outcome") == "verified" and r.get("estimate_s") and r.get("actual_s", 0) > 0
    ]
    n = len(logs)
    weight = PRIOR_RUNS + n
    mu = sum(logs) / weight
    squares = sum((x - mu) ** 2 for x in logs)
    sigma = math.sqrt((PRIOR_RUNS * stated_spread**2 + squares) / weight)
    return mu, sigma * math.sqrt(1.0 + 1.0 / weight), n


def fit_probability(work_s, available_s, mu, sigma):
    """P(calibrated work finishes inside the available time)."""
    if available_s <= 0:
        return 0.0
    if work_s <= 0:
        return 1.0
    return normal_cdf((math.log(available_s / work_s) - mu) / sigma)


def quantile_time(work_s, mu, sigma, z):
    return work_s * math.exp(mu + z * sigma)


def percentile(values, q):
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def handoff_reserve(budget_s, rows):
    """Time kept for the final answer: measured P90, shrunk towards a prior."""
    prior = min(max(0.08 * budget_s, 8.0), 120.0)
    seen = [r["handoff_s"] for r in rows[-HISTORY_WINDOW:] if r.get("handoff_s", 0) > 0]
    if seen:
        measured = percentile(seen, 0.90)
        prior = (PRIOR_RUNS * prior + len(seen) * measured) / (PRIOR_RUNS + len(seen))
    return min(max(prior, 5.0), 0.30 * budget_s)


def verify_reserve(work_window_s, check_s=None):
    """Time kept for the acceptance check: one run, one fix, one rerun."""
    wanted = 0.25 * work_window_s if check_s is None else 2.0 * check_s
    return min(max(wanted, 0.10 * work_window_s), 0.50 * work_window_s)


def plan(now, rows, limit_s=None, estimate=None, check_s=None, asked=None):
    """Turn a user limit or a three-point estimate into cutoff and thresholds.

    A user limit runs from `asked`, the moment the user sent the request.
    """
    work, spread = pert(*estimate) if estimate else (None, MIN_SPREAD)
    mu, sigma, runs = calibrate(rows, spread)
    if limit_s is None:
        needed = quantile_time(work, mu, sigma, Z90)
        budget = needed + handoff_reserve(needed / 0.9, rows)
        budget = math.ceil(budget)
        asked = now
    else:
        budget = float(limit_s)
        asked = now if asked is None else asked
    spent = now - asked
    handoff = handoff_reserve(budget, rows)
    verify = verify_reserve(budget - handoff, check_s)
    fit = fit_probability(work, budget - handoff - spent, mu, sigma) if work else None
    return {
        "started": asked,
        "committed": now,
        "budget_s": budget,
        "cutoff": asked + budget,
        "handoff_s": handoff,
        "verify_s": verify,
        "deliver_by": asked + budget - handoff,
        "verify_by": asked + budget - handoff - verify,
        "grace_s": max(30.0, 0.10 * budget),
        "estimate_s": work,
        "mu": mu,
        "sigma": sigma,
        "runs": runs,
        "fit": fit,
        "source": "estimate" if limit_s is None else "user",
    }


def phase_of(state, now):
    if now >= state["cutoff"] + state["grace_s"]:
        return "OVERRUN"
    if now >= state["cutoff"]:
        return "EXPIRED"
    if now >= state["deliver_by"]:
        return "DELIVER"
    if state.get("outcome") or now >= state["verify_by"]:
        return "VERIFY" if not state.get("outcome") else "DELIVER_READY"
    return "BUILD"


# ---------------------------------------------------------------- storage


def homes():
    """State directories, most preferred first. Readers scan all of them,
    because a sandboxed shell and an unsandboxed hook can see different ones.
    DEADLINE_HOME replaces the list, which keeps trials out of real history."""
    if os.environ.get("DEADLINE_HOME"):
        return [Path(os.environ["DEADLINE_HOME"])]  # an explicit home is the only home
    found = []
    found.append(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "deadline")
    uid = os.getuid() if hasattr(os, "getuid") else "user"
    if os.name == "posix":
        root = Path("/tmp")
    else:
        import tempfile

        root = Path(tempfile.gettempdir())
    found.append(root / f"deadline-{uid}")
    return found


def writable_home():
    for home in homes():
        try:
            (home / "active").mkdir(parents=True, exist_ok=True, mode=0o700)
            probe = home / f".probe-{os.getpid()}"
            probe.write_text("")
            probe.unlink()
            return home
        except OSError:
            continue
    raise SystemExit("deadline: no writable state directory; set DEADLINE_HOME")


def save(state):
    path = Path(state["path"])
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(state))
    os.replace(temporary, path)


def active_states():
    states = []
    for home in homes():
        try:
            files = list((home / "active").glob("*.json"))
        except OSError:
            continue
        for file in files:
            try:
                state = json.loads(file.read_text())
            except (OSError, ValueError):
                continue
            state["path"] = str(file)
            states.append(state)
    return sorted(states, key=lambda s: s["started"], reverse=True)


def history():
    rows = []
    for home in homes():
        try:
            lines = (home / "history.jsonl").read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return sorted(rows, key=lambda r: r.get("ended", 0))


def same_place(a, b):
    try:
        return os.path.realpath(a) == os.path.realpath(b)
    except OSError:
        return a == b


def for_shell():
    """The deadline the agent's own command refers to."""
    states = active_states()
    wanted = os.environ.get("DEADLINE_ID")
    if wanted:
        return next((s for s in states if s["id"] == wanted), None)
    here = os.getcwd()
    for state in states:
        if same_place(state["cwd"], here) or here.startswith(os.path.realpath(state["cwd"]) + os.sep):
            return state
    return states[0] if len(states) == 1 else None


def for_session(event, raw):
    """The deadline bound to this host session, claiming a fresh one if needed."""
    session = event.get("session_id") or ""
    states = active_states()
    if not states:
        return None
    for state in states:
        if session and state.get("session_id") == session:
            return state
    now = time.time()
    unclaimed = []
    for state in states:
        if state.get("session_id"):
            continue
        if now >= state["cutoff"]:  # started where no hook was listening; never inherit it
            close(state, state["cutoff"], "abandoned")
        else:
            unclaimed.append(state)
    named = set(re.findall(r"deadline:id=([0-9a-f]{12})", raw))
    chosen = next((s for s in unclaimed if s["id"] in named), None)
    if chosen is None and event.get("cwd"):
        fresh = [s for s in unclaimed if now - s.get("committed", s["started"]) <= CLAIM_SECONDS]
        chosen = next((s for s in fresh if same_place(s["cwd"], event["cwd"])), None)
    if chosen is not None and session:
        chosen["session_id"] = session
        save(chosen)
    return chosen


def close(state, now, outcome=None):
    """Record the run for calibration and retire its state."""
    outcome = outcome or state.get("outcome") or "unreported"
    reported = state.get("outcome_at")
    if "off_scope" not in state and outcome in ("unreported", "verified", "incomplete"):
        state["off_scope"] = changed_outside(state)  # the agent stopped without asking the clock
    row = {
        "ended": now,
        "outcome": outcome,
        "source": state["source"],
        "budget_s": state["budget_s"],
        "estimate_s": state.get("estimate_s"),
        "actual_s": round((reported or now) - state.get("committed", state["started"]), 1),
        "total_s": round(now - state["started"], 1),
        "on_time": now <= state["cutoff"],
        "declared": len(state["files"]) if state.get("files") is not None else None,
        "widened": len(state.get("widened", [])),
        "off_scope": len(state.get("off_scope", [])),
    }
    for key in ("broad", "lines", "expected_lines", "jobs_ended"):
        if state.get(key):
            row[key] = state[key]
    if reported and state.get("stopped"):
        row["handoff_s"] = round(now - max(reported, state.get("last_tool", reported)), 1)
    try:
        with open(Path(state["path"]).parent.parent / "history.jsonl", "a") as log:
            log.write(json.dumps(row) + "\n")
    except OSError:
        pass
    try:
        os.unlink(state["path"])
    except OSError:
        pass
    row["stray"] = state.get("off_scope", [])
    return row


# ---------------------------------------------------------------- scope


def git(root, *arguments):
    """Output of a short git call in the project, or None where git cannot answer."""
    import subprocess

    try:
        done = subprocess.run(["git", "-C", root, *arguments], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def fingerprint(root, relative):
    try:
        stat = os.stat(os.path.join(root, relative))
        return [stat.st_size, stat.st_mtime_ns]
    except OSError:
        return None


def dirty(root):
    """Files git reports as changed or new, relative to the project root."""
    listing = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if listing is None:
        return None
    paths, fields = [], listing.split("\0")
    index = 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":  # a rename or copy carries its source as the next field
            index += 1
    return paths


def snapshot(cwd):
    """What the working tree looked like at the commitment, so that only later
    changes are ever attributed to the run."""
    top = git(cwd, "rev-parse", "--show-toplevel")
    root = top.strip() if top else cwd
    before = dirty(root) if top else None
    head = git(root, "rev-parse", "HEAD") if top else None
    return {
        "root": root,
        "head": head.strip() if head else None,
        "before": {path: fingerprint(root, path) for path in before} if before is not None else None,
    }


def relative_to_root(state, path):
    """A path as the declaration would name it, or None when it lies outside the project."""
    root = os.path.realpath(state.get("root") or state["cwd"])
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(state["cwd"], path))
    if full != root and not full.startswith(root + os.sep):
        return None
    return os.path.relpath(full, root).replace(os.sep, "/")


def declared(state):
    return list(state.get("files") or []) + [entry["path"] for entry in state.get("widened", [])]


def in_scope(state, relative):
    """Whether a project-relative path is covered by the declaration."""
    import fnmatch

    parts = relative.split("/")
    if RESIDUE.intersection(parts) or relative.endswith(".pyc") or "skills/deadline/" in relative:
        return True
    for pattern in declared(state):
        pattern = pattern.replace(os.sep, "/")
        pattern = pattern[2:] if pattern.startswith("./") else pattern
        pattern = pattern.rstrip("/")
        if pattern in ("", "."):  # the project root: everything
            return True
        if relative == pattern or relative.startswith(pattern + "/") or fnmatch.fnmatch(relative, pattern):
            return True
    return False


def written_paths(event):
    """The files a tool call would write, as far as its input shows them."""
    tool_input = event.get("tool_input") or {}
    if event.get("tool_name") not in WRITERS or not isinstance(tool_input, dict):
        return []
    found = [tool_input.get(key) for key in ("file_path", "notebook_path", "path")]
    patch = tool_input.get("command") or tool_input.get("patch") or tool_input.get("input") or ""
    if isinstance(patch, str):
        found += re.findall(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$", patch, re.M)
        found += re.findall(r"^\*\*\* Move to: (.+?)\s*$", patch, re.M)
    return [path for path in found if isinstance(path, str) and path]


def outside_declaration(state, event):
    """Why a write falls outside the declared files, or None."""
    if state.get("files") is None:
        return None
    for path in written_paths(event):
        relative = relative_to_root(state, path)
        if relative is None or in_scope(state, relative):
            continue
        listed = ", ".join(declared(state)) or "none: the deliverable was declared as changing no files"
        script = f"python3 {Path(__file__).resolve()}"
        return (
            f"{relative} is outside the files declared for this deliverable ({listed}). It was not changed. "
            f'If a requested outcome depends on it, `{script} widen {relative} --because "WHICH OUTCOME NEEDS IT"` '
            "adds it. Otherwise it stays as it is and can be mentioned in the final answer."
        )
    return None


def changed_outside(state):
    """Files changed since the commitment that the declaration does not cover."""
    if state.get("files") is None or state.get("before") is None:
        return []
    root = state["root"]
    now_dirty = dirty(root)
    if now_dirty is None:
        return []
    candidates = set(now_dirty)
    if state.get("head"):
        committed = git(root, "diff", "--name-only", "-z", state["head"], "HEAD")
        candidates.update(path for path in (committed or "").split("\0") if path)
    found = []
    for path in sorted(candidates):
        if in_scope(state, path):
            continue
        if path in state["before"] and state["before"][path] == fingerprint(root, path):
            continue  # already changed before the commitment and untouched since
        found.append(path)
    return found


BROAD_ENTRIES = {"*", "**", "**/*", "*.*", ".", "./", "/"}


def breadth(state):
    """(covered, tracked, broad): how much of the project a declaration allows.

    A declaration is broad when it names everything outright, or when it covers
    most of a project too large for that to be the smallest defensible set.
    """
    listing = git(state.get("root") or state["cwd"], "ls-files", "-z") if state.get("root") else None
    tracked = [path for path in (listing or "").split("\0") if path]
    covered = sum(1 for path in tracked if in_scope(state, path))
    named_all = any(entry.strip() in BROAD_ENTRIES for entry in state.get("files") or [])
    return covered, len(tracked), named_all or (covered > 20 and covered > 0.5 * len(tracked))


def changed_lines(state):
    """Lines added or removed against the commit the run started from, or None outside git."""
    root, head = state.get("root"), state.get("head")
    if not root or not head:
        return None
    listing = git(root, "diff", "--numstat", head)
    if listing is None:
        return None
    total = 0
    for row in listing.splitlines():
        parts = row.split("\t")
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            total += int(parts[0]) + int(parts[1])
    for path in (git(root, "ls-files", "-o", "--exclude-standard", "-z") or "").split("\0"):
        if path and in_scope(state, path) and not RESIDUE.intersection(path.split("/")):
            try:
                with open(os.path.join(root, path), "rb") as handle:
                    total += sum(1 for _ in handle)
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- jobs

JOB_MARKER = "/shell-snapshots/"  # how Claude Code launches every shell command it runs


def elapsed_seconds(text):
    """ps etime, [[dd-]hh:]mm:ss, in seconds."""
    days, _, rest = text.rpartition("-")
    parts = [int(part) for part in rest.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return (int(days) if days else 0) * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2]


def process_table():
    import subprocess

    try:
        out = subprocess.run(
            ["ps", "-eo", "pid=,ppid=,pgid=,etime=,args="], capture_output=True, text=True, timeout=5
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) == 5:
            try:
                rows.append((int(parts[0]), int(parts[1]), int(parts[2]), elapsed_seconds(parts[3]), parts[4]))
            except ValueError:
                pass
    return rows


def host_pid(rows, me):
    """The process that launched this hook: the nearest ancestor that is not
    part of the hook's own command line (a host may wrap the hook in a shell)."""
    table = {pid: (ppid, args) for pid, ppid, _, _, args in rows}
    pid = table.get(me, (None, ""))[0]
    while pid in table and "deadline.py" in table[pid][1]:
        pid = table[pid][0]
    return pid if pid in table else None


def end_jobs(state, now, rows=None, host=None):
    """End shell jobs this session started since the commitment and left running.

    A call's timeout stops the wait, not always the command: the host can keep
    it as a background job, and its report would wake the agent after the
    cutoff. Only this host's own shell jobs are touched: direct children of the
    process that launched this hook, started the way the host starts commands,
    younger than the commitment. A session this one is nested in, and anything
    else in the folder, is left alone.
    """
    import signal

    rows = process_table() if rows is None else rows
    host = host or host_pid(rows, os.getpid())
    if not host:
        return 0
    age_limit = now - state.get("committed", state["started"])
    ended = 0
    for pid, ppid, pgid, age, args in rows:
        if ppid != host or pid == os.getpid() or JOB_MARKER not in args or "deadline.py" in args or age > age_limit:
            continue
        try:
            if pgid == pid:
                os.killpg(pgid, signal.SIGTERM)
            else:
                os.kill(pid, signal.SIGTERM)
            ended += 1
        except OSError:
            pass
    return ended


# ---------------------------------------------------------------- wording


def clock(moment):
    from datetime import datetime, timezone

    return datetime.fromtimestamp(moment, timezone.utc).strftime("%H:%M:%S") + " UTC"


def span(seconds):
    seconds = int(round(abs(seconds)))
    if seconds < 120:
        return f"{seconds}s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 120:
        return f"{minutes}m{rest:02d}s" if rest else f"{minutes}m"
    return f"{minutes // 60}h{minutes % 60:02d}m"


def duration(text):
    """'90s', '10m', '1.5h' or a bare number of minutes, as seconds."""
    import argparse

    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smh]?)\w*\s*", text.lower())
    if not match:
        raise argparse.ArgumentTypeError(f"not a duration: {text!r} (use 90s, 10m or 1.5h)")
    seconds = float(match.group(1)) * {"s": 1, "m": 60, "": 60, "h": 3600}[match.group(2)]
    if not 0 < seconds <= 7 * 86400:
        raise argparse.ArgumentTypeError("a duration must be positive and under a week")
    return seconds


def status_line(state, now):
    """One factual line: time left, phase, and what the plan says happens now."""
    left = state["cutoff"] - now
    phase = phase_of(state, now)
    head = f"[deadline] {span(left)} left; cutoff {clock(state['cutoff'])}."
    if phase == "BUILD":
        return (
            f"{head} Phase: build. The acceptance check is planned to start by "
            f"{clock(state['verify_by'])} (in {span(state['verify_by'] - now)}), on whatever works by then."
        )
    if phase == "VERIFY":
        check = f" ({state['check']})" if state.get("check") else ""
        return (
            f"{head} Phase: verify. Building time is used up; the acceptance check{check} is due now. "
            f"Tool calls end at {clock(state['deliver_by'])} (in {span(state['deliver_by'] - now)})."
        )
    if phase == "DELIVER_READY":
        return f"{head} Outcome recorded: {state['outcome']}. The final answer is the only step left."
    if phase == "DELIVER":
        return (
            f"{head} Phase: deliver. The remaining time is reserved for the final answer, so tool calls "
            "are closed. The answer is either the verified result or INCOMPLETE with the work done and the exact gap."
        )
    return (
        f"[deadline] Expired {span(-left)} ago (cutoff {clock(state['cutoff'])}). Tool calls are closed. "
        "The final answer is due immediately, labelled INCOMPLETE unless the acceptance check already passed."
    )


def commitment(state):
    parts = [f"Deadline commitment in force: deliver by {clock(state['cutoff'])}."]
    if state.get("deliverable"):
        parts.append(f"Deliverable: {state['deliverable']}.")
    if state.get("check"):
        parts.append(f"Acceptance check: {state['check']}.")
    return " ".join(parts)


def own_call(text):
    """The subcommand when a shell command does nothing but run this script, else None."""
    if Path(__file__).name not in text or "`" in text or "$(" in text:
        return None
    import shlex

    try:
        tokens = list(shlex.shlex(text, posix=True, punctuation_chars=True))
    except ValueError:
        return None
    if any(set(token) <= set("();<>|&") for token in tokens):
        return None
    for index, token in enumerate(tokens[:3]):
        if Path(token).name == Path(__file__).name and index + 1 < len(tokens):
            return tokens[index + 1]
    return None


def own_command(text):
    """Whether a shell command only reads or settles the deadline."""
    return own_call(text) in ("check", "status", "done", "widen", "extend", "clear", "stats")


def asked_at(event, now):
    """When the user sent the request this turn answers, if the host shows it."""
    from datetime import datetime

    newest = None
    try:
        with open(event.get("transcript_path") or "", "rb") as transcript:
            transcript.seek(0, os.SEEK_END)
            transcript.seek(max(0, transcript.tell() - 4_000_000))
            lines = transcript.read().decode("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        if '"user"' not in line:
            continue
        try:
            entry = json.loads(line)
            content = entry["message"]["content"]
            typed = isinstance(content, str) or any(part.get("type") == "text" for part in content)
            if entry.get("type") != "user" or entry.get("isMeta") or not typed:
                continue
            newest = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    stamp = read_note("asked", event.get("session_id"))
    if stamp and (newest is None or stamp["at"] > newest):
        newest = stamp["at"]
    return newest if newest is not None and 0 <= now - newest <= 900 else None


def note_path(kind, key):
    return f"{kind}-{re.sub(r'[^A-Za-z0-9_-]', '_', str(key))[-80:]}.json"


def write_note(kind, key, data):
    try:
        home = writable_home()
        for stale in home.glob("*-*.json"):
            if time.time() - stale.stat().st_mtime > 86400:
                stale.unlink()
        (home / note_path(kind, key)).write_text(json.dumps(data))
    except (OSError, SystemExit):
        pass


def read_note(kind, key):
    for home in homes():
        try:
            return json.loads((home / note_path(kind, key)).read_text())
        except (OSError, ValueError):
            continue
    return None


# ---------------------------------------------------------------- commands


def cmd_start(args):
    now = time.time()
    if args.files is None:
        raise SystemExit(
            "deadline: say which files this deliverable may change with --files PATH..., "
            "or --files with nothing after it for an answer that changes none."
        )
    for stale in active_states():  # runs whose session ended without a word
        if now > stale["cutoff"] + stale["grace_s"] + 3600:
            close(stale, stale["cutoff"], "abandoned")
    current = for_shell()
    if current and not current.get("user_spoke") and now < current["cutoff"]:
        raise SystemExit(
            f"deadline: a commitment is already running until {clock(current['cutoff'])}. "
            "Only the user can replace it; ask them, then use `extend` or `clear`."
        )
    if current:
        close(current, now, "replaced")
    if args.limit is None and args.estimate is None:
        raise SystemExit("deadline: give --limit (the user's time) or --estimate LOW LIKELY HIGH")
    if args.estimate and not args.estimate[0] <= args.estimate[1] <= args.estimate[2]:
        raise SystemExit("deadline: --estimate needs LOW <= LIKELY <= HIGH")
    armed = read_note("armed", os.path.realpath(os.getcwd())) or {}
    if now - armed.get("at", 0) > 60:
        armed = {}
    state = plan(now, history(), args.limit, args.estimate, args.verify, armed.get("asked"))
    import uuid

    state.update(
        id=uuid.uuid4().hex[:12],
        cwd=os.getcwd(),
        session_id=armed.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "",
        deliverable=args.deliverable,
        check=args.check,
        enforce=args.enforce,
        host=armed.get("host", ""),
        files=args.files,
        widened=[],
        expected_lines=args.lines,
    )
    if args.files is not None:
        state.update(snapshot(os.getcwd()))
        state["lines_before"] = changed_lines(state)
    state["path"] = str(writable_home() / "active" / f"{state['id']}.json")
    save(state)
    print(f"deadline:id={state['id']}")
    print(
        f"cutoff {clock(state['cutoff'])} (in {span(state['cutoff'] - now)}) | "
        f"start the acceptance check by {clock(state['verify_by'])} | "
        f"last tool call by {clock(state['deliver_by'])}"
    )
    basis = f"x{math.exp(state['mu']):.2f} from {state['runs']} past runs" if state["runs"] else "no history yet"
    if state["source"] == "estimate":
        print(f"budget covers 90% of calibrated outcomes ({basis}).")
    elif state["fit"] is not None:
        verdict = "fits" if state["fit"] >= TARGET_FIT else "AT RISK: tell the user now what may not fit"
        print(f"chance the estimate fits this limit: {state['fit']:.0%} ({basis}) - {verdict}.")
        if state["estimate_s"] and state["estimate_s"] > 0.6 * state["budget_s"]:
            print(
                "Tight: every call costs seconds. Do the rest in as few calls as you can, "
                "and record the outcome in the same command as the check."
            )
    if state["host"] != "codex" and state["deliver_by"] - now < DEFAULT_SHELL_TIMEOUT_MS / 1000 + 2:
        print(f"Shell calls need an explicit timeout that ends by {clock(state['deliver_by'])}; right now that is {int(state['deliver_by'] - now)} s away.")
    covered, tracked, broad = breadth(state)
    share = f" That covers {covered} of {tracked} tracked files." if tracked else ""
    print(f"files this deliverable may change: {', '.join(args.files) or 'none'}.{share} Other edits are refused.")
    if broad:
        state["broad"] = True
        save(state)
        print(
            "BROAD: this declaration allows most of the project, so it holds very little. Tell the user in your "
            "commitment why the request needs all of it, or `clear` and start again naming the files."
        )
    print("Now tell the user the deliverable, the acceptance check and this cutoff, then start.")
    return 0


def cmd_check(args):
    state = for_shell()
    if not state:
        print("deadline: none active")
        return 0
    now = time.time()
    print(status_line(state, now))
    if args.remaining is not None:
        available = state["deliver_by"] - now
        needed = quantile_time(args.remaining, state["mu"], state["sigma"], Z80)
        chance = fit_probability(args.remaining, available, state["mu"], state["sigma"])
        if needed <= available:
            print(f"FITS: needs about {span(needed)} of the {span(available)} before the last tool call ({chance:.0%}).")
        else:
            print(
                f"SWITCH: needs about {span(needed)} but {span(max(available, 0))} remain ({chance:.0%}). "
                "Take a narrower route now, or tell the user the tradeoff while they can still decide."
            )
    return int(now >= state["cutoff"])


def cmd_done(args):
    state = for_shell()
    if not state:
        print("deadline: none active")
        return 0
    now = time.time()
    stray = changed_outside(state)
    if stray and args.verified is not None and not state.get("audited") and now < state["deliver_by"]:
        state["audited"] = True
        save(state)
        print(
            f"deadline: not recorded yet. Changed since the commitment but outside the declared files: {', '.join(stray)}. "
            "If a requested outcome needs one, add it with `widen PATH --because ...`. If it is your own residue, "
            "undo your change to it. Leave anything you did not change. Then run done again."
        )
        return 1
    state["off_scope"] = stray
    state["outcome"] = "verified" if args.verified is not None else "incomplete"
    state["note"] = args.verified if args.verified is not None else args.incomplete
    state["outcome_at"] = now
    save(state)
    spare = state["cutoff"] - now
    margin = f"{span(spare)} to spare" if spare >= 0 else f"{span(spare)} past the cutoff"
    print(
        f"deadline: recorded {state['outcome']} after {span(now - state['started'])}, {margin}. "
        "Write the final answer now, with the evidence and the elapsed time."
    )
    lines = changed_lines(state)
    if lines is not None and state.get("lines_before") is not None:
        state["lines"] = max(lines - state["lines_before"], 0)
        save(state)
        expected = state.get("expected_lines")
        if expected and state["lines"] > 2 * expected + 10:
            print(
                f"The change is {state['lines']} lines against the {expected} expected. "
                "Say in the answer what the extra lines are for."
            )
    for entry in state.get("widened", []):
        print(f"Added to the declared files during the run: {entry['path']} ({entry['because']}). Say so in the answer.")
    if stray:
        print(f"Changed outside the declared files: {', '.join(stray)}. Say so in the answer.")
    return 0


def cmd_widen(args):
    state = for_shell()
    if not state:
        print("deadline: none active")
        return 0
    if state.get("files") is None:
        print("deadline: no files were declared, so there is nothing to widen")
        return 0
    if not state["files"] and not state.get("user_spoke"):
        # The agent committed to an answer, not a change. Turning one into the other is the user's call.
        print(
            "deadline: not widened. This deliverable was declared to change no files, and only the user can turn it "
            "into a change. Deliver what you committed to. In the answer, name the file and the change you would make."
        )
        return 1
    for path in args.paths:
        relative = relative_to_root(state, path) or path
        state.setdefault("widened", []).append({"path": relative, "because": args.because, "at": time.time()})
    state.pop("audited", None)
    save(state)
    print(f"deadline: now also covers {', '.join(args.paths)}. Name this in the final answer: {args.because}")
    return 0


def cmd_extend(args):
    state = for_shell()
    if not state:
        raise SystemExit("deadline: none active; use start")
    if not state.get("user_spoke"):
        raise SystemExit("deadline: only the user can extend. Ask them; a reply from them unlocks this.")
    for key in ("cutoff", "deliver_by", "verify_by"):
        state[key] += args.by
    state["budget_s"] += args.by
    state["user_spoke"] = False
    state.pop("outcome", None)
    save(state)
    print(f"deadline: extended by {span(args.by)}; cutoff {clock(state['cutoff'])}")
    return 0


def cmd_clear(_args):
    state = for_shell()
    if state:
        close(state, time.time(), "cleared")
    print("deadline: cleared" if state else "deadline: none active")
    return 0


def cmd_stats(_args):
    rows = history()
    mu, sigma, runs = calibrate(rows)
    finished = [r for r in rows if r.get("outcome") in ("verified", "incomplete", "unreported")]
    on_time = sum(1 for r in finished if r.get("on_time") and r["outcome"] == "verified")
    print(f"runs: {len(finished)} | verified on time: {on_time}")
    print(f"estimate bias: x{math.exp(mu):.2f} from {runs} verified runs | spread: {sigma:.2f}")
    print(f"handoff reserve for a 10m budget: {span(handoff_reserve(600, rows))}")
    scoped = [r for r in finished if r.get("declared") is not None]
    clean = sum(1 for r in scoped if not r.get("off_scope") and not r.get("widened"))
    print(f"runs with declared files: {len(scoped)} | stayed inside them without widening: {clean}")
    return 0


# ---------------------------------------------------------------- hooks


def reply(event_name, context=None, **fields):
    if context:
        fields["hookSpecificOutput"] = {"hookEventName": event_name, "additionalContext": context}
    if fields:
        sys.stdout.write(json.dumps(fields))
    return 0


def outlives(event, seconds_left, handoff_s=0.0):
    """Why a shell call could run past the last-tool-call time, or None.

    The call is judged by its timeout, the host default when it names none.
    Background jobs are left alone: they do not hold the turn. The agent picks
    its timeout from a figure that is seconds old by the time the call arrives,
    so a timeout may reach half-way into the handoff reserve. That tolerance is
    what keeps the figure quoted back acceptable after another round trip.
    """
    tool_input = event.get("tool_input") or {}
    if event.get("tool_name") != "Bash" or tool_input.get("run_in_background"):
        return None
    limit = tool_input.get("timeout", tool_input.get("timeout_ms"))
    if limit is not None and not isinstance(limit, (int, float)):
        return None
    allowed = int(seconds_left * 1000)
    if (limit or DEFAULT_SHELL_TIMEOUT_MS) <= allowed + int(min(handoff_s / 2, 10.0) * 1000):
        return None
    safe = max(allowed, 1000)
    named = f"a timeout of {span(limit / 1000)}" if limit else f"no timeout (the default is {span(DEFAULT_SHELL_TIMEOUT_MS / 1000)})"
    return (
        f"This call has {named}, but tool calls close in {span(seconds_left)}. It was not run. "
        f"A call with timeout {safe} ms or less is accepted; a command that needs longer does not fit."
    )


def cmd_hook(args):
    """Host lifecycle hook. Silent and fast when no deadline is active."""
    raw = PIPED if PIPED is not None else sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        event = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return 0
    name = args.event or event.get("hook_event_name") or ""
    now = time.time()
    command = (event.get("tool_input") or {}).get("command") or ""
    if isinstance(command, list):
        command = " ".join(map(str, command))
    if name == "UserPromptSubmit":
        if str(event.get("prompt") or "").lstrip().startswith("<task-notification"):
            return 0  # a background job reporting in, not the user
        if args.host == "codex":
            write_note("asked", event.get("session_id"), {"at": now})
    if name == "PreToolUse" and STARTS.search(command):  # however the agent phrases the call
        note = {"at": now, "session_id": event.get("session_id") or "", "asked": asked_at(event, now), "host": args.host}
        write_note("armed", os.path.realpath(event.get("cwd") or os.getcwd()), note)
    state = for_session(event, raw)
    if not state:
        return 0
    phase = phase_of(state, now)
    soft = state.get("enforce") == "soft"

    if name == "UserPromptSubmit":
        if now >= state["deliver_by"]:
            close(state, now)
            return reply(name, "The earlier deadline has ended. The user is deciding what happens next.")
        state["user_spoke"] = True
        save(state)
        return reply(name, status_line(state, now))

    if name == "SessionStart":
        state.pop("restate", None)
        save(state)
        return reply(name, f"{commitment(state)} {status_line(state, now)}")

    if name == "PreCompact":
        state["restate"] = True
        save(state)
        if args.host != "codex":  # Claude Code reads this as guidance for the summary
            sys.stdout.write(f"Keep this in the summary verbatim. {commitment(state)}")
        return 0

    closed = phase in ("DELIVER", "EXPIRED", "OVERRUN")
    if closed and not soft and args.host != "codex" and "jobs_ended" not in state and name != "UserPromptSubmit":
        state["jobs_ended"] = end_jobs(state, now)  # once, when time runs out
        save(state)
    if name == "Stop" and state.get("outcome") == "incomplete" and not soft and args.host != "codex" and "jobs_ended" not in state:
        state["jobs_ended"] = end_jobs(state, now)  # work that was given up should not report in later
        save(state)

    if name == "Stop":
        if state.get("outcome") or phase in ("DELIVER", "EXPIRED", "OVERRUN"):
            state["stopped"] = True
            added = [f"{entry['path']} ({entry['because']})" for entry in state.get("widened", [])]
            stray = close(state, now)["stray"]
            notes = []  # shown to the user: the agent can no longer act on them
            if stray:
                notes.append(f"changed outside the declared files: {', '.join(stray)}")
            if added:
                notes.append(f"the agent added to its declared files: {'; '.join(added)}")
            return reply(name, systemMessage=f"Deadline: {'. Also, '.join(notes)}") if notes else 0
        if event.get("stop_hook_active") or state.get("stop_blocked") or soft:
            return 0  # waiting on the user: the clock keeps running
        state["stop_blocked"] = True
        save(state)
        script = f"python3 {Path(__file__).resolve()}"
        stray = changed_outside(state)
        strayed = f"Changed outside the declared files: {', '.join(stray)}. " if stray else ""
        return reply(
            name,
            decision="block",
            reason=(
                f"{status_line(state, now)} The deadline is still open and no outcome is recorded. {strayed}"
                f'If the acceptance check passed, run `{script} done --verified "EVIDENCE"`. '
                f'If it cannot pass in time, run `{script} done --incomplete "EXACT GAP"`. '
                "If you need the user's answer to continue, ask it and stop again."
            ),
        )

    if name == "PreToolUse":
        if soft or own_command(command):
            return 0
        if phase in ("DELIVER", "EXPIRED", "OVERRUN"):
            verdict = {
                "hookSpecificOutput": {
                    "hookEventName": name,
                    "permissionDecision": "deny",
                    "permissionDecisionReason": status_line(state, now),
                }
            }
            if phase == "OVERRUN" and args.host != "codex":  # Codex has no stop from this event
                verdict.update({"continue": False, "stopReason": status_line(state, now)})
            return reply(name, **verdict)
        # Codex shell calls are not known to carry a timeout the agent can set.
        reason = outside_declaration(state, event)
        if reason is None and args.host != "codex":
            reason = outlives(event, state["deliver_by"] - now, state["handoff_s"])
        if reason:
            return reply(
                name,
                hookSpecificOutput={"hookEventName": name, "permissionDecision": "deny", "permissionDecisionReason": reason},
            )
        return 0

    if name in ("PostToolUse", "PostToolUseFailure"):
        state["last_tool"] = now
        restate = state.pop("restate", None) or now - state.get("restated_at", state["committed"]) >= RESTATE_SECONDS
        due = phase != state.get("said_phase") or phase != "BUILD" or restate
        due = due or now - state.get("said_at", 0) >= max(10.0, 0.05 * state["budget_s"])
        text = status_line(state, now)
        if restate:
            state["restated_at"] = now
            text = f"{commitment(state)} {text}"
        if due:
            state["said_phase"], state["said_at"] = phase, now
        save(state)
        return reply(name, text) if due else 0

    return 0


# ---------------------------------------------------------------- entry


class HookArgs:
    """The hook's two arguments, read without building the full parser."""

    def __init__(self, rest):
        self.host = "claude"
        if "--host" in rest:
            at = rest.index("--host")
            self.host = rest[at + 1] if at + 1 < len(rest) else "claude"
            rest = rest[:at] + rest[at + 2 :]
        self.event = rest[0] if rest else None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "hook":
        return cmd_hook(HookArgs(argv[1:]))
    import argparse

    parser = argparse.ArgumentParser(prog="deadline", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    start = commands.add_parser("start", help="commit to a cutoff")
    start.add_argument("--limit", type=duration, help="the user's time limit, e.g. 10m")
    start.add_argument(
        "--estimate", type=duration, nargs=3, metavar=("LOW", "LIKELY", "HIGH"),
        help="your three-point estimate of the work including verification",
    )
    start.add_argument("--verify", type=duration, help="how long one run of the acceptance check takes")
    start.add_argument("--deliverable", default="", help="what the user will receive")
    start.add_argument("--check", default="", help="the decisive acceptance check")
    start.add_argument(
        "--lines", type=int, metavar="N", help="roughly how many lines the deliverable should add or remove"
    )
    start.add_argument(
        "--files", nargs="*", metavar="PATH",
        help="files, folders or globs the deliverable needs changed; give none for a diagnosis",
    )
    start.add_argument("--enforce", choices=("hard", "soft"), default=os.environ.get("DEADLINE_ENFORCE", "hard"))
    start.set_defaults(run=cmd_start)

    for alias in ("check", "status"):
        check = commands.add_parser(alias, help="time left and what to do now")
        check.add_argument("--remaining", type=duration, help="your estimate of the work still required")
        check.set_defaults(run=cmd_check)

    done = commands.add_parser("done", help="record the outcome")
    outcome = done.add_mutually_exclusive_group(required=True)
    outcome.add_argument("--verified", metavar="EVIDENCE")
    outcome.add_argument("--incomplete", metavar="GAP")
    done.set_defaults(run=cmd_done)

    widen = commands.add_parser("widen", help="add a file a requested outcome turned out to need")
    widen.add_argument("paths", nargs="+", metavar="PATH")
    widen.add_argument("--because", required=True, help="which requested outcome needs it")
    widen.set_defaults(run=cmd_widen)

    extend = commands.add_parser("extend", help="add time the user granted")
    extend.add_argument("by", type=duration)
    extend.set_defaults(run=cmd_extend)

    commands.add_parser("clear", help="drop the active deadline").set_defaults(run=cmd_clear)
    commands.add_parser("stats", help="calibration learned so far").set_defaults(run=cmd_stats)

    hook = commands.add_parser("hook", help="host lifecycle hook; reads the event on stdin")
    hook.add_argument("event", nargs="?")
    hook.add_argument("--host", choices=("claude", "codex"), default="claude")
    hook.set_defaults(run=cmd_hook)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
