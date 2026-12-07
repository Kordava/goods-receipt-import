# Goods Receipt Import

A warehouse clerk can import goods receipts in small batches and resume after
an interruption. The demo uses a synthetic inbox from two suppliers. The first
batch accepts IDs 10 and 31, then the second rejects 56 for an invalid quantity
and accepts 70.

[Run and verify the demo](#run-and-verify-the-demo).

## Run and verify the demo

Use CPython 3.12.x with its SQLite module and a POSIX shell with `mktemp` and
`diff`. The demo and tests were verified on Linux with CPython 3.12.3 and
SQLite 3.45.1. Install the executable from the repository root, then run it
from a separate directory.

```sh
project=$(pwd)
demo_dir=$(mktemp -d)
tool="$demo_dir/goods-receipt-import"
python3.12 -B -m zipapp src -p '/usr/bin/env python3.12' -o "$tool"
cd "$demo_dir"
db="$demo_dir/demo.sqlite"
"$tool" seed "$db"
"$tool" import "$db" --batch-size 2
"$tool" status "$db" | diff -u "$project/examples/first.json" -
```

The first import prints `{"checkpoint": 31, "processed": 2}`. Stage the second
batch. Press Ctrl+C when the command prints `Batch staged.` to interrupt it
before the commit.

```sh
code=0
"$tool" import "$db" --batch-size 2 --pause-before-commit || code=$?
test "$code" -eq 130
"$tool" status "$db" | diff -u "$project/examples/first.json" -
```

Resume the import, then run it once more. The first command processes two
outcomes and advances the checkpoint to 70. The repeat prints
`{"checkpoint": 70, "processed": 0}`.

```sh
"$tool" import "$db" --batch-size 2
"$tool" status "$db" | diff -u "$project/examples/final.json" -
"$tool" import "$db" --batch-size 2
"$tool" status "$db" | diff -u "$project/examples/final.json" -
```

Run the full test suite from the repository root.

```sh
cd "$project"
python3.12 -B -m unittest discover -s tests -v
```

## Why the checkpoint commits with the journal

Adding the batch size to the previous ID can land in a gap. The
[importer](src/ledger.py) starts after the last committed ID and limits the
number of selected rows. It writes accepted and rejected outcomes alongside
the new checkpoint in a single SQLite transaction. If a staged batch is
interrupted, the next invocation resumes from the previous checkpoint.
[CLI tests](tests/test_cli.py) kill a process at that boundary, retry the same
input, and verify another inbox with different IDs and quantities.
The database must be writable so SQLite can recover a leftover rollback
journal when a command opens it after a crash.

The inbox and journal live in the same file. Each row has a positive integer
ID. Producers append immutable rows with IDs greater than all existing IDs.
A Harbor record supplies `receipt`, `item`, and integer `quantity`. A Ridge
record supplies `ref`, `sku`, and a digit string in `units`. Both formats
require a positive quantity that fits SQLite's signed 64-bit integer.
