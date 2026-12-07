"""Run the goods-receipt import demo from the command line."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from demo import seed
from ledger import import_batch, status


def batch_size(value: str) -> int:
    """Accept only batch limits between one and one thousand records."""
    try:
        size = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("batch size must be an integer from 1 to 1000") from None
    if not 1 <= size <= 1000:
        raise argparse.ArgumentTypeError("batch size must be an integer from 1 to 1000")
    return size


def pause_before_commit() -> None:
    """Give the operator a chance to interrupt the staged demo transaction."""
    print("Batch staged. Press Enter to commit or Ctrl+C to interrupt.", file=sys.stderr, flush=True)
    input()


def main() -> int:
    """Dispatch a CLI command and report input, database, or interruption errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="create a demo database").add_argument("database", type=Path)
    run = commands.add_parser("import", help="process one batch")
    run.add_argument("database", type=Path)
    run.add_argument("--batch-size", type=batch_size, default=2)
    run.add_argument("--pause-before-commit", action="store_true", help="pause a staged demo batch")
    commands.add_parser("status", help="read the committed ledger").add_argument("database", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "seed":
            seed(args.database)
        elif args.command == "import":
            pause = pause_before_commit if args.pause_before_commit else None
            cursor, processed = import_batch(args.database, args.batch_size, pause)
            print(json.dumps({"checkpoint": cursor, "processed": processed}))
        else:
            print(json.dumps(status(args.database), indent=2))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except (EOFError, OSError, sqlite3.Error) as error:
        print(f"Import command failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
