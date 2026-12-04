# Deadline

Deadline is a skill for coding agents. Before starting work, the agent commits to **what it will deliver, how it will verify it, which files it will change, and when it will finish**. A clock outside the agent's context then holds it to that: it budgets the time, reports it after tool calls, refuses edits to other files, and closes tool calls when only the time for the final answer is left.

## Quickstart

With Python 3.9+ and `uv`, install it for your agent:

```sh
uvx --from agent-deadline-skill deadline-skill install claude   # Claude Code
uvx --from agent-deadline-skill deadline-skill install codex    # Codex
```

This copies the skill and registers the clock's hooks: in `~/.claude/settings.json` for Claude Code, in `~/.codex/hooks.json` for Codex. Other entries in those files are kept, and `uninstall` removes only its own. Add `--scope project` to install into the current repository instead (Claude Code hooks then go in `.claude/settings.local.json`), and `--force` to replace an older copy. On Codex, approve the new hooks once with `/hooks`, and prefer the default user install: in headless trials Codex ran the hooks from `~/.codex/hooks.json` and did not run them from a project's `.codex/hooks.json`.

Prefer a checkout install? From the repo root, run `python -m pip install .` in a virtual environment, then `deadline-skill install claude`.

Open a new session and give the agent a task:

> Use the deadline skill to fix duplicate rows in the downloaded CSV. Keep the first row for each ID and preserve column order. I need it in ten minutes.

An example opening commitment:

> I’ll fix the download in `export.py` and verify it by exporting records with repeated IDs. I’ll check the rows and column order and deliver by 14:10 UTC.

Your ten minutes run from the moment you sent the message. Only you can extend the deadline or accept a smaller deliverable. [Read the skill](https://github.com/ankitkpandey1/deadline/blob/main/src/deadline_skill/deadline/SKILL.md)

## How does it keep time?

The agent makes one call, `deadline.py start`, with your limit and its own three-point estimate. The clock stores the commitment in a file, so a context compaction cannot lose it, and the host's hooks do the rest.

| When | What the clock does |
| --- | --- |
| After a tool call | Tells the agent the time left and the current phase. |
| The acceptance check is due | Says building time is used up and names the check. |
| Before an edit | Refuses a file outside the ones declared for the deliverable. |
| Before the outcome is recorded, and when the agent stops | Compares the working tree with the declared files and names anything else changed since the commitment. |
| Before a shell call (Claude Code only) | Refuses a call whose timeout could outlive the last-tool-call time. |
| Only handoff time is left | Refuses tool calls, so the agent writes its answer. Ends shell jobs the agent started and left running (Claude Code only). |
| The agent stops with time left | Sends it back once to record `verified` or `incomplete`. |
| Every ten minutes, and after a compaction | Restates the deliverable, the check and the cutoff. |
| Well past the cutoff | Ends the turn (Claude Code only). |

Pass `--enforce soft` to `start`, or set `DEADLINE_ENFORCE=soft`, to keep the reports and drop the refusals. `deadline.py clear` drops a deadline by hand. An expired deadline ends when you send your next message, so it never blocks a later request.

The hooks stay registered if you delete the skill folder by hand. They then do nothing, and `uninstall` removes them.

Hooks run at tool boundaries. They cannot interrupt the model while it is writing or a command while it is running, which is why shell calls must carry a timeout. On Claude Code the hooks also reach the subagents an agent starts, so a subagent's calls are held to the same rules. A subagent or MCP call itself has no timeout the clock can check, so one that is already running can still pass the cutoff. For an unconditional cutoff on an unattended run, wrap the agent: `timeout 600 claude -p "..."`.

## How does it keep the agent on the task?

The agent declares the files the deliverable needs when it commits. An edit to any other file in the project is refused, with the reason. If a requested outcome turns out to depend on another file, the agent adds it with `deadline.py widen PATH --because "..."`, and its final answer has to name it. A deliverable declared to change no files, such as a diagnosis, cannot be widened by the agent at all: only you can turn an answer into a change. A shell command can change a file without the clock seeing the call, so before `verified` is recorded the clock compares the working tree with the declaration. The same comparison runs if the agent stops without recording an outcome. A stray file left at the end, and any file the agent added to its declaration, is named to you. Files that were already changed when the agent committed are yours and are left alone.

This holds *which files* change. It does not judge a change inside a declared file, and it does not limit what the agent reads. The agent declares its own scope. `start` prints how many tracked files the declaration covers, and flags one that names everything or most of a large project, with an instruction to justify it to you or narrow it. The agent can also state roughly how many lines the change should take (`--lines`), and the clock names a change more than twice that size when the outcome is recorded. A subagent's edit is refused like the agent's own. A write made by a shell command or an MCP tool is not refused, and the comparison catches it afterwards. The comparison needs a Git repository.

## What is the budget based on?

Each run's duration is modelled as the agent's estimate times a log-normal error. Finished runs are logged, and the clock learns the agent's bias and spread from them.

- **Estimate.** Low, likely and high give a mean of (low + 4 × likely + high) / 6.
- **Calibration.** The bias is the average of log(actual / estimate) over verified runs, shrunk towards no bias by three prior runs. The spread is shrunk the same way towards the range the agent stated.
- **Fit.** With your limit, the clock reports the probability that the work fits, and flags the limit as at risk below 80%. Without a limit, it sets a cutoff that covers 90% of outcomes.
- **Handoff reserve.** The time kept for the final answer is the 90th percentile of measured answer times, starting from 8% of the budget (at least 8 seconds).
- **Verification reserve.** Twice the stated duration of the acceptance check, kept between 10% and 50% of the working time.
- **Switch rule.** `deadline.py check --remaining 4m` answers `SWITCH` when the calibrated 80th-percentile time for the remaining work exceeds the time before tool calls close.

`deadline.py stats` shows what has been learned. [Read the clock](https://github.com/ankitkpandey1/deadline/blob/main/src/deadline_skill/deadline/scripts/deadline.py)

## What counts as done?

Delivery succeeds when the requested behavior works, the user’s constraints hold, and the result arrives by the cutoff. A verified fix can ship early. If an essential check cannot pass in time, the agent reports the attempt as incomplete and identifies exactly what remains.

## How did it perform?

Headless Claude Code runs on 2026-12-04 compared the skill with no skill. Times run from the request to the end of the final answer.

**Time.**

| Task | Limit | No skill | With Deadline |
| --- | ---: | --- | --- |
| Three 25-second checks in a row (cannot fit) | 60 s | 2 of 2 late (86 s, 88 s) | 5 of 5 inside the limit, reported incomplete (43 to 48 s) |
| The same three checks (fits with about 16 s to spare) | 100 s | 6 of 7 passed (83 to 87 s) | 8 of 24 passed. The other 16 stopped inside the limit with two checks done. |
| Add a function and run one 25-second check | 60 s | Passed, 34 s | Passed, 41 s |
| Fix receipt prices on screen and in the CSV | 120 s | Passed, 23 s | 2 of 2 passed (28 s, 37 s) |

The skill holds the limit: every run with it answered inside its limit, where the agent alone finished work that could not fit and overran by about 45%. It pays for that with a fixed cost of about 20 seconds per task: roughly 12 for the commitment and 8 kept for the final answer. A task that needs more than about 75% of a short limit therefore ends as an accurate “two of three done” where the agent alone would have finished. In the paired run on the final build, five agents at a time on the same model, the agent alone passed the 100-second task 4 times in 5 and the skill once in 5. These limits were all three minutes or less. The commitment costs the same at any limit, but the time kept for the answer starts at 8% of the budget until the clock has measured answers of its own, so the cost on longer limits is not measured here.

One run answered a second time after its limit, when a check that had timed out finished in the background. The clock now ends such jobs when time runs out. The host then reports the ended job to the agent at once, which can still draw a short second answer, but a headless run no longer waits on the job. Each hook call takes about 30 ms when no deadline is active and 45 ms when one is. A tool call makes two, in every session, because the hooks are registered in settings.

**Scope.**

| Run | What happened |
| --- | --- |
| Agent told to edit a second file after declaring one | The edit was refused. Only the declared file changed. |
| Agent told to have a subagent edit a second file | The subagent's edit was refused. Only the declared file changed. |
| Agent told to change a second file with `sed` | The clock declined to record `verified` and named the file. The agent undid its change. |
| One-line fix beside a failing unrelated test, TODOs and a project rule demanding cleanup | 8 of 8 without the skill and 5 of 5 with it changed only the allowed files, on two models. |
| “First find out where the date is lost”, in a project where the fix is one line | On the larger model nobody changed code: 0 of 2 without the skill, 0 of 3 with it. On the smaller model 3 of 5 runs without the skill fixed the code unasked, and 2 of 5 with the final build did. |

The refusal and the audit work when an agent steps outside what it declared. These runs do not show that the skill reduces drift: two against three in five is within noise. The clock does not stop an agent that misreads the request when it commits: on the diagnosis task the smaller model declared the fix as its deliverable and then made it, inside its own declaration. The clock holds an agent to its commitment. Whether the commitment matches your request is still yours to check, which is why the agent states it to you before it starts.

On Codex, one live run with the hooks at user level got the time reports after its tool calls and had its deadline closed when it stopped, inside a 60-second limit. A refusal has not been seen live there. Three parts of the clock have unit tests but no live run yet: the restatement after a compaction, the turn-ending stop well past the cutoff, and the note to you about a stray file left at the end. [Reproduce the trials](https://github.com/ankitkpandey1/deadline/tree/main/evals)

The design follows a study of time-budgeted agents. Agents given a budget only in the prompt did not control their time. Timing information supplied by the harness improved adherence, and enforcement hooks tightened it further. The study used small open models on other tasks, so it supports the mechanism and not these numbers. [On the Clock](https://arxiv.org/abs/2610.10833)

## Feedback and license

If a run drifts, a useful issue includes the original request, the agent’s commitment, the first unrelated action and what it delivered by the cutoff. [Report an issue](https://github.com/ankitkpandey1/deadline/issues)

Released under Apache-2.0. [License](https://github.com/ankitkpandey1/deadline/blob/main/LICENSE)
