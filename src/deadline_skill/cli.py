"""Install the Deadline skill and its clock hooks for an agent host."""

import argparse
import json
import shlex
import shutil
from pathlib import Path

SOURCE = Path(__file__).with_name("deadline")
SCRIPT = "scripts/deadline.py"
TOOL_EVENTS = ("PreToolUse", "PostToolUse", "PostToolUseFailure")
EVENTS = TOOL_EVENTS + ("Stop", "UserPromptSubmit", "SessionStart", "PreCompact")
CODEX_LACKS = {"PostToolUseFailure"}  # Codex reports a failed call through PostToolUse
HOOK_SECONDS = 10


def roots(host, scope, project):
    """Where the skill goes and where its hooks are registered.

    Claude Code hooks go in settings, not in the skill: a skill's own hooks do
    not reach the subagents it starts, and settings hooks do. A project install
    uses the local settings file, because the commands hold absolute paths.
    """
    base = Path.home() if scope == "user" else project
    if host == "claude":
        settings = "settings.json" if scope == "user" else "settings.local.json"
        return base / ".claude" / "skills" / "deadline", base / ".claude" / settings
    return base / ".agents" / "skills" / "deadline", base / ".codex" / "hooks.json"


def hook_command(script, event, host):
    # The hooks live in settings and can outlive the skill folder. A missing script would make python exit 2,
    # which a host reads as "block this", so the command does nothing when the script is gone.
    # -S skips site-packages: the clock needs only the standard library, and this halves its start-up.
    path = shlex.quote(str(script))
    return f"test -f {path} || exit 0; python3 -S {path} hook {event} --host {host}"


def claude_frontmatter(script):
    """Leave to run the clock without a permission prompt."""
    return f"allowed-tools: Bash(python3 {script} *)\n"


def write_skill(destination, host):
    shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__"))
    script = destination / SCRIPT
    script.chmod(0o755)
    skill = destination / "SKILL.md"
    text = skill.read_text().replace(f"python3 {SCRIPT}", f"python3 {shlex.quote(str(script))}")
    if host == "claude":
        head, body = text.split("\n---\n", 1)
        text = f"{head}\n{claude_frontmatter(script)}---\n{body}"
    skill.write_text(text)
    return script


def ours(group):
    return any("deadline.py" in h.get("command", "") and " hook " in h.get("command", "") for h in group.get("hooks", []))


def register_hooks(path, host, script=None):
    """Merge our entries into a host's hooks, or remove them when script is None.

    Everything else in the file is kept. A file that cannot be read as JSON is
    left untouched.
    """
    try:
        config = json.loads(path.read_text())
    except FileNotFoundError:
        config = {}
    except ValueError as exc:
        raise SystemExit(f"Not changing {path}: it is not valid JSON ({exc}). Fix it and run again.")
    if not isinstance(config, dict) or not isinstance(config.get("hooks", {}), dict):
        raise SystemExit(f"Not changing {path}: its hooks are not in the expected form.")
    hooks = config.setdefault("hooks", {})
    for event in list(hooks):
        hooks[event] = [group for group in hooks[event] if not ours(group)]
        if not hooks[event]:
            del hooks[event]
    if script is not None:
        for event in EVENTS:
            if host == "codex" and event in CODEX_LACKS:
                continue
            handler = {"type": "command", "command": hook_command(script, event, host), "timeout": HOOK_SECONDS}
            group = {"hooks": [handler]}
            if host == "claude" and event in TOOL_EVENTS:
                group = {"matcher": "*", "hooks": [handler]}
            hooks.setdefault(event, []).append(group)
    if not hooks:
        del config["hooks"]
    if config or path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, indent=2) + "\n")


def install(args):
    destination, hooks_file = roots(args.host, args.scope, args.project)
    if destination.exists():
        if not args.force:
            raise SystemExit(f"Already exists: {destination}\nRun again with --force to replace it.")
        if not (destination / "SKILL.md").is_file():
            raise SystemExit(f"Not replacing {destination}: it does not look like a skill.")
        shutil.rmtree(destination)
    register_hooks(hooks_file, args.host)  # stops here, before anything is replaced, if the file cannot be merged
    destination.parent.mkdir(parents=True, exist_ok=True)
    script = write_skill(destination, args.host)
    print(f"skill: {destination}")
    register_hooks(hooks_file, args.host, script)
    print(f"hooks: {hooks_file}")
    if args.host == "codex":
        print("Codex runs new hooks only after you approve them: open Codex and review them with /hooks.")
    else:
        print("Open a new Claude Code session to load them.")


def uninstall(args):
    destination, hooks_file = roots(args.host, args.scope, args.project)
    if (destination / "SKILL.md").is_file():
        shutil.rmtree(destination)
        print(f"removed: {destination}")
    if hooks_file.exists():
        register_hooks(hooks_file, args.host)
        print(f"hooks removed from: {hooks_file}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("install", install), ("uninstall", uninstall)):
        command = commands.add_parser(name)
        command.add_argument("host", choices=("claude", "codex"))
        command.add_argument("--scope", choices=("user", "project"), default="user")
        command.add_argument("--project", type=Path, default=Path.cwd(), help="project root for --scope project")
        if name == "install":
            command.add_argument("--force", action="store_true", help="replace an installed copy")
        command.set_defaults(run=run)
    args = parser.parse_args(argv)
    args.project = args.project.expanduser().resolve()
    try:
        args.run(args)
    except OSError as exc:
        parser.exit(1, f"Failed: {exc}\n")


if __name__ == "__main__":
    main()
