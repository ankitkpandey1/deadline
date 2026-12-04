# Deadline

Deadline is a skill for coding agents. Before starting work, the agent commits to **what it will deliver, how it will verify it, and when it will finish**. Give it a time limit or let it estimate one. Verification counts against the budget.

## Quickstart

With Python 3.9+ and `uv`, run this once to install the skill for Codex:

```sh
uvx --from agent-deadline-skill deadline-skill install ~/.agents/skills
```

Open a new session in your project and give the agent a task:

> Use $deadline to fix duplicate rows in the downloaded CSV. Keep the first row for each ID and preserve column order. I need it in ten minutes.

An example opening commitment:

> I’ll fix the download and verify it by exporting records with repeated IDs. I’ll check the rows and column order and deliver by 14:10 UTC.

The agent can follow the bug into a shared reader if that’s where the duplicates originate. An unrelated cleanup can wait. If a proposed fix takes too long, the agent changes approach while there is still time to verify the download. Only you can extend the deadline or accept a smaller deliverable.

Prefer a checkout install? From the repo root, run `python -m pip install .` in a virtual environment, then `deadline-skill install ~/.agents/skills`. For another agent that loads Agent Skills, pass its skills directory to the installer. The installer leaves an existing `deadline` directory untouched. [Read the skill](https://github.com/ankitkpandey1/deadline/blob/main/src/deadline_skill/deadline/SKILL.md)

## What counts as done?

Delivery succeeds when the requested behavior works, the user’s constraints hold, and the result arrives by the cutoff. A verified fix can ship early. If an essential check still fails at expiry, the agent reports the attempt as incomplete and identifies exactly what remains. Deadline relies on the agent following these instructions. A hard cutoff requires cancellation support in the agent host.

## How did it perform?

Six agent runs compared the current skill with its first version. Each task had a two-minute limit. Times include the final response.

| Task | First version | Current version |
| --- | ---: | ---: |
| Fix receipt prices on screen and in the downloaded CSV | 39.3 s | 42.4 s |
| Diagnose an invoice date change for support | 30.1 s | 24.3 s |
| Fix and verify a historical ChangeMap CLI bug | 110.1 s | 116.7 s |

Both versions delivered all three results on time. Review found zero unrelated final changes in either condition. With one run per task and version on a single model, a reduction in drift remains unproven. The repository includes the prompts, checks and instructions for repeating the comparison. [Reproduce the pilot](https://github.com/ankitkpandey1/deadline/tree/main/evals)

Clock feedback has improved deadline adherence in experiments, but agents can still spend their remaining time repeating actions. That finding motivated the skill’s requirement to reserve time for a check through the user’s actual workflow. [On the Clock](https://arxiv.org/abs/2610.10833)

## Feedback and license

If a run drifts, a useful issue includes the original request, the agent’s commitment, the first unrelated action and what it delivered by the cutoff. [Report an issue](https://github.com/ankitkpandey1/deadline/issues)

Released under Apache-2.0. [License](https://github.com/ankitkpandey1/deadline/blob/main/LICENSE)
