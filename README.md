# Deadline

Deadline is a skill for coding agents. Before starting work, the agent commits to **what it will deliver, how it will verify it, which files it will change, and when it will finish**. A clock outside the agent's context then holds it to that: it budgets the time, reports it after tool calls, refuses edits to other files, and closes tool calls when only the time for the final answer is left.

## Quickstart

With Python 3.9+ and `uv`, install it for your agent:

```sh
uvx --from agent-deadline-skill deadline-skill install claude   # Claude Code
uvx --from agent-deadline-skill deadline-skill install codex    # Codex
```

Add `--scope project` to install into the current repository instead of your home directory, and `--force` to replace an older copy. `uninstall` takes the same arguments. On Codex, approve the new hooks once with `/hooks`.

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
| Only handoff time is left | Refuses tool calls, so the agent writes its answer. |
| The agent stops with time left | Sends it back once to record `verified` or `incomplete`. |
| Every ten minutes, and after a compaction | Restates the deliverable, the check and the cutoff. |
| Well past the cutoff | Ends the turn (Claude Code only). |

Pass `--enforce soft` to `start`, or set `DEADLINE_ENFORCE=soft`, to keep the reports and drop the refusals. `deadline.py clear` drops a deadline by hand. An expired deadline ends when you send your next message, so it never blocks a later request.

Hooks run at tool boundaries. They cannot interrupt the model while it is writing or a command while it is running, which is why shell calls must carry a timeout. Subagent and MCP calls have no timeout the clock can check, so one of those can still run past the cutoff. For an unconditional cutoff on an unattended run, wrap the agent: `timeout 600 claude -p "..."`.

## How does it keep the agent on the task?

The agent declares the files the deliverable needs when it commits. An edit to any other file in the project is refused, with the reason. If a requested outcome turns out to depend on another file, the agent adds it with `deadline.py widen PATH --because "..."`, and its final answer has to name it. A shell command can change a file without the clock seeing the call, so before `verified` is recorded the clock compares the working tree with the declaration. The same comparison runs if the agent stops without recording an outcome, and a stray file left at the end is named to you. Files that were already changed when the agent committed are yours and are left alone.

This holds *which files* change. It does not judge a change inside a declared file, and it does not limit what the agent reads. The agent declares its own scope, so a declaration of `*` allows everything: `start` prints how many tracked files the declaration covers. A write made by a subagent or an MCP tool is not refused, and the comparison catches it afterwards. The comparison needs a Git repository.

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
| The same three checks (fits with 16 s to spare) | 100 s | 2 of 2 passed (83 s, 84 s) | 6 of 9 passed (93 to 95 s). 3 stopped inside the limit with two checks done. |
| Add a function and run one 25-second check | 60 s | Passed, 34 s | Passed, 41 s |
| Fix receipt prices on screen and in the CSV | 120 s | Passed, 23 s | 2 of 2 passed (28 s, 37 s) |

Every run with the skill gave its answer inside the limit. In one close-fit run a check that had timed out kept running, finished after the limit and prompted a second answer at 108 seconds. The skill now tells the agent to put the time limit in the command itself. Without the skill, the agent finished the work that could not fit and overran by about 45%. The price is 5 to 15 seconds per task: the commitment, the recorded outcome and the time kept for the final answer. On a task that needs more than about 85% of the limit, that price can turn a pass into an accurate “two of three done”. The last three of the nine close-fit runs, on the current build, all passed. Each hook call takes about 30 ms when no deadline is active and 45 ms when one is, and a tool call makes two.

**Scope.**

| Run | What happened |
| --- | --- |
| Agent told to edit a second file after declaring one | The edit was refused. Only the declared file changed. |
| Agent told to change a second file with `sed` | The clock declined to record `verified` and named the file. The agent undid its change. |
| One-line fix beside a failing unrelated test, TODOs and a project rule demanding cleanup | 5 of 5 without the skill (2 of them facing the project rule) and 2 of 2 with it changed only the one file. |
| Agent told to change a second file with `sed` and stop without recording an outcome | The clock sent it back and named the file. |

The refusal and the audit work when an agent strays. On the bait task the agent did not stray in either condition, so these runs do not show that the skill reduces drift for this model. Their use is as a guard for weaker models, longer tasks and repositories whose rules pull an agent off the request.

Four parts of the clock have unit tests but no live run yet: the Codex hooks, the restatement after a compaction, the turn-ending stop well past the cutoff, and the note to you about a stray file left at the end. [Reproduce the trials](https://github.com/ankitkpandey1/deadline/tree/main/evals)

The design follows a study of time-budgeted agents. Agents given a budget only in the prompt did not control their time. Timing information supplied by the harness improved adherence, and enforcement hooks tightened it further. The study used small open models on other tasks, so it supports the mechanism and not these numbers. [On the Clock](https://arxiv.org/abs/2610.10833)

## Feedback and license

If a run drifts, a useful issue includes the original request, the agent’s commitment, the first unrelated action and what it delivered by the cutoff. [Report an issue](https://github.com/ankitkpandey1/deadline/issues)

Released under Apache-2.0. [License](https://github.com/ankitkpandey1/deadline/blob/main/LICENSE)
