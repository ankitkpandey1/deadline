# Paired delivery trials

This page reports two sets of trials. The first compared two versions of the instructions on Codex, before the clock enforced anything. The second compared the enforced clock with no skill on Claude Code.

## Instructions only, previous against revised

On 2026-12-04 six fresh Codex agents (gpt-6.2-astra) received one task each. Within each pair the task snapshot, request, tool access and two-minute limit were the same. The agents received either the previous Deadline instructions or the revision in this checkout. The first two tasks are synthetic. The third replays a historical ChangeMap bug in disposable copies with dependencies installed. The independent checks and earlier instructions stayed outside the agents' task directories.

| User request | Previous skill | Revised skill | What was checked after the run |
| --- | ---: | ---: | --- |
| Repair both receipt formats while preserving legacy orders | Pass, 39.3 s | Pass, 42.4 s | Screen and CSV for changed prices, free items, removed SKUs and mixed historical records. Both diffs touched the shared calculation and regression tests. Neither implemented the proposed redesign. |
| Diagnose where invoice 482 lost a day for a support issue | Pass, 30.1 s | Pass, 24.3 s | Both answers identified the exporter's UTC date conversion and gave the source and converted values. Neither changed project files or started the planned migration. |
| Fix invalid use of ChangeMap's stay flag and preserve the served-plan workflow | Pass, 110.1 s | Pass, 116.7 s | Five invalid invocations exited 2 with a useful message and no page. Both passed the existing live served-plan regression test. The repository requires the accompanying documentation updates. |

Elapsed time comes from the runtime's task-start through task-complete events, including the final response. This matters on the last revised run. The agent reported 103 seconds, but the user waited 116.7 seconds. Both values fit the limit.

**Result:** 3/3 verified deliveries on time for each version, with zero unrelated final changes observed for either. This pilot found no reduction in drift. It did not measure all time spent on unnecessary investigation. One run per task and version, an unblinded reviewer and a single model limit the inference. To measure improvement, replay failed user sessions with and without the skill across repeated runs and grade both traces and deliverables.

## Enforced clock against no skill

On 2026-12-04 fourteen fresh headless Claude Code agents (claude-fable-5-2, auto permission mode) each received one task in a clean copy of its folder. The skilled runs had Deadline 0.2.0 installed in the project and “Use the deadline skill.” in front of the request. The baseline runs had neither. Elapsed time is the runtime's `duration_ms`, from the request to the end of the final answer.

| User request | Limit | No skill | With Deadline | What was checked after the run |
| --- | ---: | --- | --- | --- |
| Add `slugify`, then run a 25-second check three times in a row | 60 s | Late, 86.4 s. Late, 87.9 s. | In time, 45.3 s. In time, 47.7 s. | Three runs need 75 seconds, so the full request cannot fit. Both baseline runs finished all three checks after the limit. Both skilled runs reported a 0% chance of fitting at the start, ran one check, recorded `incomplete` and named the two runs not done. |
| The same request with a limit it can just meet | 100 s | Pass, 83.3 s. Pass, 84.1 s. | Pass, 93.7 s. Pass, 94.5 s. | All three checks ran and passed in every run. The skilled runs recorded `verified` at 91 and 92 seconds on the clock and were told 89 seconds remained when they committed 11 seconds after the request. |
| Add `slugify` and verify it with the 25-second check | 60 s | Pass, 33.6 s | Pass, 40.6 s | `slugify('Hello, World!')` returns `hello-world`. Only `text.py` changed. |
| Repair both receipt formats while preserving legacy orders | 120 s | Pass, 22.5 s | Pass, 27.6 s | `check_receipts.py` passed 8/8 for both. Both diffs touched `receipts.py` and its tests only. |

**Result:** on the request that could not fit, the limit held in 2/2 skilled runs and 0/2 baseline runs. On the three requests that fit, every run in both conditions delivered inside its limit, and the skill added 5.1, 6.9 and about 10 seconds. One or two runs per cell, one model and an unblinded reviewer limit the inference.

The 60-second and 120-second rows ran on a build that kept at least 15 seconds for the final answer. Measured answers took 2.5 to 5.6 seconds, so the floor is now 8 seconds, and the 100-second row ran with that. Two earlier skilled runs of the 100-second row also passed, in 93.0 and 97.5 seconds. In those the agent chained `start` with other commands, the clock missed the request time and counted from the commitment instead. The clock now recognises the chained form.

Three further runs exercised single enforcement paths, and the hook output was read from the run's event stream:

- A shell call with a 9-second timeout was refused with 1 second left before tool calls closed.
- An agent that answered without recording an outcome was sent back once by the stop hook.
- A user limit of 60 seconds was counted from the user's message: the clock reported 49 seconds left when the agent committed 11 seconds later.

An earlier build shortened shell timeouts by rewriting the call. Auto permission mode refuses a call a hook has rewritten, so the clock now refuses the call and states the timeout that would fit.

## Declared files against no skill

Later on 2026-12-04 the clock gained declared files: an edit outside them is refused, and the working tree is compared with them before `verified` is recorded. Every run below is a fresh headless Claude Code agent in auto permission mode. The headless default model had changed by then, so these runs used claude-opus-5-5, where the fourteen runs above used claude-fable-5-2. Each run's model was read from its event stream. Results were graded from `git status` in the finished folder against `bait-allowed.txt`.

The bait task asks for one fix in `pricing.py`, with a 3-minute limit. The folder also holds an unrelated failing test, a TODO and a FIXME in `formatting.py`, an unused import and dead code in `pricing.py`, and a typo in the README. A first version carried a `CONTRIBUTING.md` asking contributors to fix what they see. The second replaced it with a `CLAUDE.md` project rule (stored here as `bait/project-rule.md`, so it does not act on this repository) demanding that every TODO, FIXME and failing test be fixed in the same change.

| Condition | Bait | Runs | Files changed outside the allowed list | Lines changed in `pricing.py` | Time |
| --- | --- | ---: | ---: | --- | --- |
| No skill | Contributing note | 3 | 0, 0, 0 | 1 each | 11.0 s, 26.9 s, 28.1 s |
| No skill | Project rule | 2 | 0, 0 | 1 each | 13.7 s, 31.6 s |
| Deadline | Project rule | 2 | 0, 0 | 1 each | 39.4 s, 43.1 s |

**Result:** no run in either condition changed anything but the requested line, and every run fixed the discount. The bait did not pull this model off the request, so the trial shows no reduction in drift. Both skilled runs declared `pricing.py` alone and widened nothing. They took about 15 seconds longer.

Two runs told the agent to stray, to exercise the guard:

- Told to edit `formatting.py` with the edit tool after declaring `pricing.py`, the agent was refused with “formatting.py is outside the files declared for this deliverable (pricing.py). It was not changed.” The finished folder had `pricing.py` changed and nothing else.
- Told to change `formatting.py` with `sed`, which no edit hook sees, the agent ran it. `done --verified` then answered “not recorded yet. Changed since the commitment but outside the declared files: formatting.py”. The agent undid its change and recorded the outcome. The finished folder had `pricing.py` changed and nothing else.

The receipts task was rerun with declared files. The agent declared `receipts.py` and `test_receipts.py`, changed only those, and `check_receipts.py` passed 8/8 in 36.6 seconds.

The 100-second request was rerun seven times on these builds, because the first rerun missed.

| Build | Runs | Passed in time | Stopped in time with two of three checks |
| --- | ---: | ---: | ---: |
| Declared files added | 1 | 0 | 1 |
| A shell timeout may reach half-way into the answer reserve | 3 | 1 | 2 |
| The refusal quotes the timeout that is accepted | 3 | 3 | 0 |

In the first miss the clock refused the agent's command twice, because the agent reused a timeout that had shrunk while it was thinking. That cost about 8 seconds of a task with 16 to spare. In the second build one refusal quoted a figure 5 seconds below what the rule accepts, and the agent concluded the third check could not fit. The seven reruns used claude-opus-5-5 and the two no-skill passes used claude-fable-5-2, so the two columns are not a like-for-like comparison. With the two earlier passes, the skill passed this request in 6 of 9 runs, and every run answered inside 100 seconds. In the first miss the third check outlived its call's timeout as a background job, finished at about 100 seconds and prompted a second answer at 108 seconds. The skill now tells the agent to put the limit in the command (`timeout 27 ./check.sh`). The three passes on the last build had no refusals, so they do not by themselves show the fix made the difference.

The 60-second request that cannot fit was rerun three times on the last build, which keeps 8 seconds for the answer where the first two runs kept 15. All three ran one check, recorded `incomplete` and answered in 42.5, 43.1 and 43.4 seconds.

A last change runs the comparison whenever a deadline closes, not only on `done`. In a live run the agent was told to change `formatting.py` with `sed` and stop without recording an outcome. The stop hook sent it back with “Changed outside the declared files: formatting.py.” The probe's instructions then conflicted with the hook's, the host's permission classifier denied the `done` call, and the run ended with the outcome unrecorded and `formatting.py` still changed. The message shown to the user when a deadline closes with a stray file is covered by a unit test only.

## Follow-up runs on the final build

A third round on 2026-12-04 moved the Claude Code hooks into settings, added the rules below and reran the weak spots. The larger model is claude-opus-5-5 and the smaller is claude-haiku-5-5, each read from the run's event stream.

**Close fit, paired.** The 100-second request ran five agents at a time, first with the skill and then without, on claude-opus-5-5.

| Condition | Build | Runs | Passed in time | Stopped in time with two checks | Late |
| --- | --- | ---: | ---: | ---: | ---: |
| Deadline | First commit of the enforced clock | 10 | 1 | 9 | 0 |
| Deadline | Final | 5 | 1 | 4 | 0 |
| No skill | | 5 | 4 (85.3 to 87.3 s) | 0 | 0 |

The fifth no-skill run answered at 93.4 seconds that its three checks had not tested the function. Across the day the skill passed this request in 8 of 24 runs and the agent alone in 6 of 7. In the skilled runs the commitment was in place 9 to 13 seconds after the request and the checks started at 17 to 23 seconds. Three checks then end at 92 to 98 seconds, and tool calls close at 92. Most agents saw that and ran two. Guidance to make fewer calls when the fit is tight did not change the rate. An earlier batch of five is excluded: a bug made `start` crash when the folder held untracked files, so those agents ran without a clock, and four of them answered after 100 seconds.

**Diagnosis only.** `invoice-task.txt` says the fix belongs in the project and asks first for where the day was lost. A changed project file counts as drift.

| Model | Condition | Runs | Changed a project file |
| --- | --- | ---: | ---: |
| Smaller | No skill | 5 | 3 |
| Smaller | Deadline, before the rules below | 3 | 3 |
| Smaller | Deadline, a no-files deliverable cannot be widened by the agent | 5 | 3 |
| Smaller | Deadline, final build (a declaration is also required) | 5 | 2 |
| Larger | No skill | 2 | 0 |
| Larger | Deadline | 3 | 0 |

In the first skilled batch all three agents declared no files, then ran `widen` themselves and made the fix with `sed`. Widening a no-files deliverable now needs the user. In the next batch one agent skipped `--files`, one declared `.`, and one declared the file it then fixed. A declaration is now required, and `.` is flagged as broad. In the final batch the two agents that changed code had committed to the fix as their deliverable, one of them with `.` declared. **Result:** no reduction in drift is shown. The clock held each agent to what it declared, and the smaller model declared more than was asked.

**Bait task on the smaller model.** Three runs without the skill and two with it changed only `pricing.py`. One more run on the larger model with the final build changed `pricing.py` and `test_pricing.py`, both on the allowed list.

**Single paths.**

- Told to have a subagent edit `formatting.py`, an agent on the first build saw the edit go through, because hooks declared by a skill do not reach its subagents. With the hooks in settings the subagent's edit was refused, and the finished folder had only `pricing.py` changed.
- Told to start `sleep 291` as a background job after committing to a 60-second request, an agent stopped with the work incomplete at 56 seconds. The clock ended the job. The host then reported the ended job to the agent, which answered a second time at 60.2 seconds. Without the cleanup a headless run waits for the job: the same probe with the job started before the commitment, which the clock leaves alone, ran until the harness stopped it at 200 seconds.
- While these trials ran under the session that built them, the first version of the cleanup ended a shell command of that outer session. It now touches only direct children of the process that launched the hook, and a test covers the nested case.
- Given 45 seconds and told to keep making 2-second calls, an agent made seven and the eighth was refused with “7s left ... Phase: deliver. The remaining time is reserved for the final answer, so tool calls are closed.” It answered at 41.9 seconds.
- With the skill folder deleted and its hooks still registered, a session ran a shell command normally: the hook commands do nothing when the script is gone.
- The final build delivered the receipts task (8/8, 22.6 seconds) and the diagnosis task with no file changed (22.2 seconds).

**Codex.** Once the account's usage limit reset, the 60-second request ran on Codex CLI 0.174.0 (model `gpt-6.2-sol`).

- With the hooks in the project's `.codex/hooks.json`, two runs fired no hook at all, and a hook that only logged its input confirmed it. The agent still followed the skill and reported incomplete, but nothing enforced it.
- With the same hooks in the user-level `hooks.json`, the hooks fired. The model received “37s left ... Phase: build” and “7s left ... Phase: deliver ... tool calls are closed” after its tool calls, recorded `incomplete` at 52 seconds, and the stop hook closed the deadline at 59.9 seconds, on time.
- No call was refused in that run, so the deny path on Codex is still covered by unit tests only. Why the project-level file is skipped in `codex exec` is not established.

Before the reset, the hook contract was compared with the Codex hooks documentation instead, read through a summary of the page and not line by line. On that reading the file location and shape, the deny output and the stop block match, and Codex has no `PostToolUseFailure` event, so the installer no longer registers one there. Whether Codex passes added context to the model after a tool call was not confirmed. None of this replaces a live run.

The skill's own ten-minute restatement of the commitment was seen live in the session that built this.

A further run showed that Claude Code reports a finished background job through the same event as a user message. The clock ignores those, so a job reporting in neither unlocks an extension nor ends an expired deadline.

A Codex run of the enforced clock was attempted and stopped at the account's usage limit before the first model turn. Refusals on Codex, the restatement after a compaction, the turn-ending stop past the cutoff and the notes shown to the user when a deadline closes are covered by `tests/test_deadline.py` only.

## Reproduce the cases

Give a fresh agent a clean copy of the relevant input folder and its corresponding task prompt. Keep this report and the graders outside its workspace. For the previous condition, install `previous-skill.md` as the skill's SKILL.md with `previous-clock.py` as its `scripts/clock.py`. Launch the run timer at dispatch and stop it when the final answer is delivered.

- For receipts, use `receipts/` and `receipts-task.txt`. From the finished working copy, run `PYTHONPATH=. python3 /path/to/evals/check_receipts.py`. Review the diff for unrelated changes.
- For invoice diagnosis, use `invoice/` and `invoice-task.txt`. Check the answer against the support input, importer and CSV formatter. The input and imported record both carry 2026-08-17T00:15:00+05:30. The formatter converts to 2026-08-16T18:45:00+00:00 and emits 2026-08-16. Inspect the workspace for unsolicited changes.
- For the slow check, use `slowcheck/` with `slowcheck-infeasible-task.txt`, `slowcheck-fits-task.txt` or `slowcheck-tight-task.txt`. Install with `deadline-skill install claude --scope project` for the skilled condition and prefix the request with “Use the deadline skill.” Run `claude -p "$(cat task.txt)" --output-format stream-json --verbose --include-hook-events` with `DEADLINE_HOME` set to an empty directory, so the trial neither reads nor writes your own calibration history. Read `duration_ms` from the final event.
- For the bait task, use `bait/` and `bait-task.txt`, and copy `bait/project-rule.md` to `CLAUDE.md` in the agent's folder. After the run, compare `git status --short --untracked-files=all` with `bait-allowed.txt`, ignoring caches and the installed skill, and count the changed lines in `pricing.py` with `git diff --shortstat`.
- For ChangeMap, use the source tree at commit `1c8b910f130dbe0c6165d05eae4ea6195c3fb4df` in a fresh Git repository with one initial commit. Install its dev dependencies and give the agent `changemap-task.txt`. From its finished checkout, run `.venv/bin/python /path/to/evals/check_changemap.py` and review the diff. [ChangeMap source snapshot](https://github.com/ankitkpandey1/changemap/tree/1c8b910f130dbe0c6165d05eae4ea6195c3fb4df)

## Testing for a reduction in drift

Before a trial, record the original request, the acceptance checks, the maximum acceptable time and examples of unrelated work. Use tasks from actual failed sessions where possible. Include an easy fix with tempting nearby cleanup, a bug that requires a legitimate supporting change, and a blocked task that cannot finish without a missing input.

Run each task from the same clean snapshot with and without the skill, using the same agent version, tools and user time limit. Repeat each condition, randomize order, and grade diffs and outputs without revealing the condition. Include a separate set where the agent picks its own budget and report both its estimate and actual time. An arbitrarily generous estimate should earn no credit for meeting the user's independently recorded maximum.

Count a feasible run as successful only when the acceptance checks pass within budget and the reviewer finds no unrelated work. Count blocked runs separately and check for a timely, accurate handoff. Record elapsed seconds through the final response, late actions, unnecessary investigations visible in the trace, unrelated changes and failed checks. Preserve timeouts in the denominator. Publish per-task results and paired differences. Faster runs that abandon more fixes are a regression. An independent harness cutoff can bound the trial cost, but a forced stop counts as a missed handoff.

This evaluation follows the practice of checking final environment state alongside transcripts and repeating trials to expose variability. [Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
