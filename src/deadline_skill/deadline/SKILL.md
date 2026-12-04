---
name: deadline
description: Deliver the requested coding outcome within a committed wall-clock budget. Use for time-bounded work where completing the actual task and avoiding scope drift both matter.
---

# Deadline

Take responsibility for delivering the user's requested result by a specific time. A timely status update on unfinished work is a missed delivery.

## Commit to the result

Read the time at intake. In one short update, name the deliverable, its decisive acceptance check, and the stop time with timezone. Honor any user limit. Otherwise estimate the time to trace the relevant path, implement the change, verify it and hand it over. A brief read to resolve a consequential unknown counts against the budget. If a fixed limit is unrealistic, surface that risk immediately. Keep the original success criteria unless the user changes them.

Anchor the commitment in the user's words. “First find out why” calls for a diagnosis. “Fix it” calls for working behavior at the entry point they use. Distinguish a future ambition, an example, and a requirement for this turn. Where two interpretations produce materially different deliverables, resolve that fork with available evidence or one focused question. Make routine implementation decisions yourself.

## Build the result while there is time to change course

- Identify what has to be true for the user to accept delivery. Check the current behavior where practical, including the cases the user explicitly cares about. Use that to find the first missing piece. A passing happy path can hide a partially fixed task.
- Trace one path from the user's entry point to the problem. Get a working result through that path early, then cover the other required cases. Choose a route that leaves time to run the checks and fix what they reveal. For a diagnosis, the first result is evidence that distinguishes the likely causes.
- At a failed attempt, a proposed detour, a slow operation or a scope change, compare the remaining required work **including verification** with the time left. If the route no longer fits, change the route immediately. Use a narrower reproduction, reuse a working path or check the riskiest assumption directly. Retry when new evidence changes the expected result. When no feasible route remains, surface the concrete tradeoff while the user can still decide.
- Before following a new lead, ask “Which requested outcome fails, or which necessary question stays unanswered, if I skip this?” Follow a genuine dependency across files when needed. Drop unrelated cleanup, speculative investigations and future features. Treat a user correction as a change to the affected requirement. Carry forward the other constraints and the original cutoff.

Use the host clock. Without one, the bundled `scripts/clock.py start MINUTES` prints an absolute UTC cutoff and `scripts/clock.py check CUTOFF` reports seconds remaining (invoke with Python 3). Preserve the original cutoff across retries and context changes. Bound slow operations to the time you can spend on them. Polling alone does not cancel a job.

## Deliver and stop

Run the acceptance check through the user's actual workflow. Compare the result and your edits against the original request plus corrections. Account for each required case, preserve the user's existing work, and remove residue from your own abandoned approaches when safe. Green tests for a different behavior, a prototype, or a narrower result cannot close the task.

As soon as the requested result works, deliver the artifact or answer with the verification evidence and actual elapsed time. If time expires first, stop, label the attempt incomplete, give the useful work already produced and identify the precise gap. Only the user can extend time or accept a smaller deliverable.
