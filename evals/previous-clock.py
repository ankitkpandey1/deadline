"""Read the wall clock for a bounded attempt. All timestamps use UTC."""

import argparse
from datetime import datetime, timedelta, timezone


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("minutes", type=int)
    commands.add_parser("check").add_argument("cutoff", type=datetime.fromisoformat)
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.command == "start":
        if args.minutes <= 0:
            parser.error("minutes must be positive")
        try:
            cutoff = now + timedelta(minutes=args.minutes)
        except OverflowError:
            parser.error("budget exceeds the supported date range")
        print(cutoff.isoformat())
        return 0
    if args.cutoff.tzinfo is None:
        parser.error("include the UTC offset in the cutoff")
    seconds = (args.cutoff - now).total_seconds()
    print(f"{max(0, seconds):.1f} seconds remaining")
    return int(seconds <= 0)


if __name__ == "__main__":
    raise SystemExit(main())
