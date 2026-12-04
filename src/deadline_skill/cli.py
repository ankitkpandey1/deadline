"""Install the bundled Deadline skill into an agent's skills directory."""

import argparse
from pathlib import Path
from shutil import copytree


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install").add_argument("skills_directory", type=Path)
    args = parser.parse_args()
    destination = args.skills_directory.expanduser() / "deadline"
    try:
        copytree(Path(__file__).with_name("deadline"), destination)
    except FileExistsError:
        parser.exit(1, f"Already exists: {destination}\n")
    except OSError as exc:
        parser.exit(1, f"Installation failed: {exc}\n")
    print(destination)
