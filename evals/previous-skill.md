---
name: deadline
description: Timebox a coding task when the user wants a deadline, a time commitment or a bounded attempt with explicit scope and a verified outcome.
---

# Deadline

At intake, read the clock. Preserve the user's exact deliverable and constraints. Before substantive work, tell the user what result you will deliver, how you will check it, and your stop time with timezone. Honor their cutoff. If they omit one, choose a realistic upper bound for this attempt, including verification. If the full task looks infeasible, say what you expect to establish within the budget and keep the outstanding requirements visible. Start immediately when the request is clear.

Use the host clock or the bundled helper. Run it relative to this skill's folder. For an example eight-minute budget, capture and display the absolute UTC cutoff as shown below. Preserve the displayed value across shell sessions, retries and context changes. Reuse it for each check. The check exits with status 1 at expiry.

```sh
cutoff=$(python3 scripts/clock.py start 8)
echo "$cutoff"
python3 scripts/clock.py check "$cutoff"
```

Choose the shortest path to the agreed check. Before investigating an adjacent issue, identify which requested outcome depends on it. Leave independent improvements alone. After a failed attempt, use the result to select a different test or a specific fix. Repeating a failed action requires a reason to expect a different result.

Read remaining time after slow calls and before a retry, a change of direction or a potentially long operation. Budget for the acceptance check and handoff. Bound tool runtimes to fit when the host supports it. A polling interval only controls when you regain control. If a job can outlive the budget, arrange cancellation or choose a bounded check. If clock access is unavailable, disclose that the timing is unverified.

Finish as soon as the acceptance check passes. If the deadline arrives first, stop task work and report the actual elapsed time, what changed, the verification result and the specific gap. Report earlier if progress requires user input. Only the user can extend the deadline or authorize a different deliverable.
