# Paired delivery trials

On 2026-12-04 six fresh Codex agents (gpt-6.2-astra) received one task each. Within each pair the task snapshot, request, tool access and two-minute limit were the same. The agents received either the previous Deadline instructions or the revision in this checkout. The first two tasks are synthetic. The third replays a historical ChangeMap bug in disposable copies with dependencies installed. The independent checks and earlier instructions stayed outside the agents' task directories.

| User request | Previous skill | Revised skill | What was checked after the run |
| --- | ---: | ---: | --- |
| Repair both receipt formats while preserving legacy orders | Pass, 39.3 s | Pass, 42.4 s | Screen and CSV for changed prices, free items, removed SKUs and mixed historical records. Both diffs touched the shared calculation and regression tests. Neither implemented the proposed redesign. |
| Diagnose where invoice 482 lost a day for a support issue | Pass, 30.1 s | Pass, 24.3 s | Both answers identified the exporter's UTC date conversion and gave the source and converted values. Neither changed project files or started the planned migration. |
| Fix invalid use of ChangeMap's stay flag and preserve the served-plan workflow | Pass, 110.1 s | Pass, 116.7 s | Five invalid invocations exited 2 with a useful message and no page. Both passed the existing live served-plan regression test. The repository requires the accompanying documentation updates. |

Elapsed time comes from the runtime's task-start through task-complete events, including the final response. This matters on the last revised run. The agent reported 103 seconds, but the user waited 116.7 seconds. Both values fit the limit.

**Result:** 3/3 verified deliveries on time for each version, with zero unrelated final changes observed for either. This pilot found no reduction in drift. It did not measure all time spent on unnecessary investigation. One run per task and version, an unblinded reviewer and a single model limit the inference. To measure improvement, replay failed user sessions with and without the skill across repeated runs and grade both traces and deliverables.

## Reproduce the cases

Give a fresh agent a clean copy of the relevant input folder and its corresponding task prompt. Keep this report and the graders outside its workspace. For the previous condition, replace the installed skill's SKILL.md with `previous-skill.md`, retaining the same clock helper. Launch the run timer at dispatch and stop it when the final answer is delivered.

- For receipts, use `receipts/` and `receipts-task.txt`. From the finished working copy, run `PYTHONPATH=. python3 /path/to/evals/check_receipts.py`. Review the diff for unrelated changes.
- For invoice diagnosis, use `invoice/` and `invoice-task.txt`. Check the answer against the support input, importer and CSV formatter. The input and imported record both carry 2026-08-17T00:15:00+05:30. The formatter converts to 2026-08-16T18:45:00+00:00 and emits 2026-08-16. Inspect the workspace for unsolicited changes.
- For ChangeMap, use the source tree at commit `1c8b910f130dbe0c6165d05eae4ea6195c3fb4df` in a fresh Git repository with one initial commit. Install its dev dependencies and give the agent `changemap-task.txt`. From its finished checkout, run `.venv/bin/python /path/to/evals/check_changemap.py` and review the diff. [ChangeMap source snapshot](https://github.com/ankitkpandey1/changemap/tree/1c8b910f130dbe0c6165d05eae4ea6195c3fb4df)

## Testing for a reduction in drift

Before a trial, record the original request, the acceptance checks, the maximum acceptable time and examples of unrelated work. Use tasks from actual failed sessions where possible. Include an easy fix with tempting nearby cleanup, a bug that requires a legitimate supporting change, and a blocked task that cannot finish without a missing input.

Run each task from the same clean snapshot with and without the skill, using the same agent version, tools and user time limit. Repeat each condition, randomize order, and grade diffs and outputs without revealing the condition. Include a separate set where the agent picks its own budget and report both its estimate and actual time. An arbitrarily generous estimate should earn no credit for meeting the user's independently recorded maximum.

Count a feasible run as successful only when the acceptance checks pass within budget and the reviewer finds no unrelated work. Count blocked runs separately and check for a timely, accurate handoff. Record elapsed seconds through the final response, late actions, unnecessary investigations visible in the trace, unrelated changes and failed checks. Preserve timeouts in the denominator. Publish per-task results and paired differences. Faster runs that abandon more fixes are a regression. An independent harness cutoff can bound the trial cost, but a forced stop counts as a missed handoff.

This evaluation follows the practice of checking final environment state alongside transcripts and repeating trials to expose variability. [Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
