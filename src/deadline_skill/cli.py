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
HOOK_SECONDS = 10


def roots(host, scope, project):
    """Where the skill goes and, for Codex, where its hooks are registered."""
    base = Path.home() if scope == "user" else project
    if host == "claude":
        return base / ".claude" / "skills" / "deadline", None
    return base / ".agents" / "skills" / "deadline", base / ".codex" / "hooks.json"


def hook_command(script, event, host):
    # -S skips site-packages: the clock needs only the standard library, and this halves its start-up
    return f"python3 -S {shlex.quote(str(script))} hook {event} --host {host}"


def claude_frontmatter(script):
    """Hooks declared by the skill itself, active once the skill is invoked, and
    leave to run the clock without a permission prompt."""
    lines = [f"allowed-tools: Bash(python3 {script} *)", "hooks:"]
    for event in EVENTS:
        lines.append(f"  {event}:")
        if event in TOOL_EVENTS:
            lines.append('    - matcher: "*"')
            lines.append("      hooks:")
        else:
            lines.append("    - hooks:")
        lines.append("        - type: command")
        lines.append(f"          command: {json.dumps(hook_command(script, event, 'claude'))}")
        lines.append(f"          timeout: {HOOK_SECONDS}")
    return "\n".join(lines) + "\n"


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


def codex_hooks(path, script=None):
    """Merge our entries into a Codex hooks file, or remove them when script is None."""
    try:
        config = json.loads(path.read_text())
    except FileNotFoundError:
        config = {}
    hooks = config.setdefault("hooks", {})
    for event in list(hooks):
        hooks[event] = [group for group in hooks[event] if not ours(group)]
        if not hooks[event]:
            del hooks[event]
    if script is not None:
        for event in EVENTS:
            handler = {"type": "command", "command": hook_command(script, event, "codex"), "timeout": HOOK_SECONDS}
            hooks.setdefault(event, []).append({"hooks": [handler]})
    if hooks or path.exists():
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
    destination.parent.mkdir(parents=True, exist_ok=True)
    script = write_skill(destination, args.host)
    print(f"skill: {destination}")
    if hooks_file:
        codex_hooks(hooks_file, script)
        print(f"hooks: {hooks_file}")
        print("Codex runs new hooks only after you approve them: open Codex and review them with /hooks.")
    else:
        print("hooks: declared by the skill; they start when the skill is first used in a session.")


def uninstall(args):
    destination, hooks_file = roots(args.host, args.scope, args.project)
    if (destination / "SKILL.md").is_file():
        shutil.rmtree(destination)
        print(f"removed: {destination}")
    if hooks_file and hooks_file.exists():
        codex_hooks(hooks_file)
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
