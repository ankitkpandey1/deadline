---
name: deadline
description: Deliver the requested coding outcome within a committed wall-clock budget. Use for time-bounded work where completing the actual task and avoiding scope drift both matter.
---

# Deadline

Take responsibility for delivering the user's requested result by a specific time. A timely status update on unfinished work is a missed delivery.

The clock is `python3 scripts/deadline.py` in this skill's folder. It stores the commitment outside your context, sets the thresholds below from a calibrated estimate, and reports the time after tool calls. Where the host supports it, it also closes tool calls when only the time for your final answer remains. Plan to be finished before that happens.

## Commit to the result

Make the commitment your first action. Give the user's limit when there is one, and always your own three-point estimate of the work including verification:

```sh
python3 scripts/deadline.py start --limit 10m --estimate 3m 5m 9m --verify 30s \
  --deliverable "Receipt reprints show the price paid, on screen and in the CSV" \
  --check "Reprint an order whose price changed; compare both outputs with the stored amount" \
  --files receipts.py test_receipts.py
```

`--lines 20` is optional: roughly how many lines the deliverable should add or remove. The clock names a change more than twice that size when you record the outcome.

`--files` lists the files, folders or globs the deliverable needs changed. Name the smallest set you can defend from the request. For a diagnosis or an answer, give `--files` with nothing after it: that deliverable then changes nothing, and only the user can turn it into a change. If you cannot name the files of a fix before reading, declare the narrowest folder that must hold them. The clock refuses an edit to any other file in the project.

`--verify` is how long one run of the acceptance check takes. A user's limit runs from the moment they asked. Without a user limit, omit `--limit` and the clock sets a cutoff that covers 90% of outcomes for estimates like yours. Estimate in agent time: reading a file takes seconds. A brief read to resolve a consequential unknown comes after `start` and counts against the budget.

Then, in one short update, tell the user the deliverable, the acceptance check and the cutoff the clock printed. Put that update in the same message as your next tool call, so that it costs no turn. If it reports the limit as at risk, say what may not fit in that same update. Keep the original success criteria unless the user changes them.

Anchor the commitment in the user's words. “First find out why” calls for a diagnosis. “Fix it” calls for working behavior at the entry point they use. Distinguish a future ambition, an example, and a requirement for this turn. Where two interpretations produce materially different deliverables, resolve that fork with available evidence or one focused question. Make routine implementation decisions yourself.

## Build the result while there is time to change course

- Identify what has to be true for the user to accept delivery. Check the current behavior where practical, including the cases the user explicitly cares about. Use that to find the first missing piece. A passing happy path can hide a partially fixed task.
- Trace one path from the user's entry point to the problem. Get a working result through that path early, then cover the other required cases. For a diagnosis, the first result is evidence that distinguishes the likely causes.
- At a failed attempt, a proposed detour, a slow operation or a scope change, run `python3 scripts/deadline.py check --remaining 4m` with your estimate of the work still required, verification included. `FITS` means continue. `SWITCH` means the route no longer fits: change it immediately. Use a narrower reproduction, reuse a working path or check the riskiest assumption directly. Retry only when new evidence changes the expected result. When no feasible route remains, surface the concrete tradeoff while the user can still decide.
- Before following a new lead, ask “Which requested outcome fails, or which necessary question stays unanswered, if I skip this?” Follow a genuine dependency across files when needed: `python3 scripts/deadline.py widen shared_reader.py --because "duplicates originate in the shared reader"` adds the file, and your final answer names it. A repository rule or a nearby flaw that the user did not ask about is not a dependency. Mention it in the answer and leave it. Drop unrelated cleanup, speculative investigations and future features. Treat a user correction as a change to the affected requirement. Carry forward the other constraints and the original cutoff.
- Every call costs a few seconds of round trip. When the work needs most of the limit, make the change and run the whole check in one command, and record the outcome in that same command: `timeout 80 ./check.sh && python3 scripts/deadline.py done --verified "check passed"`.
- When the clock says the acceptance check is due, stop building and verify what works. Give each shell command a timeout that ends before the last-tool-call time. The clock refuses a call that could outlive it. A timeout on the call can leave the command itself running, so put the limit in the command too: `timeout 27 ./check.sh`. Polling alone does not cancel a job. When time runs out, or you record `incomplete`, the clock ends shell jobs you started since the commitment and left running.

## Deliver and stop

Run the acceptance check through the user's actual workflow. Compare the result and your edits against the original request plus corrections. Account for each required case, preserve the user's existing work, and remove residue from your own abandoned approaches when safe. Green tests for a different behavior, a prototype, or a narrower result cannot close the task.

Record the outcome, then answer at once. The clock first compares the working tree with the declared files and names anything else changed since the commitment. Undo your own stray changes, and leave files you did not change.

```sh
python3 scripts/deadline.py done --verified "Reprint of order 1042 shows 19.00 on screen and in the CSV; 14 tests pass"
python3 scripts/deadline.py done --incomplete "CSV still shows today's price for orders with removed SKUs"
```

As soon as the requested result works, deliver the artifact or answer with the verification evidence and the elapsed time the clock reported. If the time for tool calls runs out first, stop, label the attempt incomplete, give the useful work already produced and identify the precise gap. Only the user can extend time or accept a smaller deliverable. After they grant more, run `python3 scripts/deadline.py extend 5m`.
