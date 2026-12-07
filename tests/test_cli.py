"""Verify the installed import command against independent SQLite ledgers."""

import json
import select
import sqlite3
import subprocess
import tempfile
import unittest
import zipapp
from contextlib import closing, contextmanager
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ImportCliTests(unittest.TestCase):
    """Check committed CLI results outside the source directory."""

    @classmethod
    def setUpClass(cls):
        """Install the CLI as an executable Python archive."""
        cls.install_dir = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.tool = cls.install_dir / "goods-receipt-import"
        zipapp.create_archive(ROOT / "src", cls.tool, interpreter="/usr/bin/env python3.12")

    def setUp(self):
        """Create a fresh ledger for each scenario."""
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.work / "receipts #1.sqlite"
        self.cli("seed")

    def cli(self, command, *args, check=True):
        """Run an installed CLI command and capture its output."""
        return subprocess.run(
            [self.tool, command, self.db, *args], cwd=self.work, text=True,
            capture_output=True, timeout=6, check=check,
        )

    @contextmanager
    def staged_import(self, *args):
        """Yield an import process after its uncommitted checkpoint is staged."""
        with subprocess.Popen(
            [self.tool, "import", self.db, "--pause-before-commit", *args], cwd=self.work,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as process:
            try:
                ready, _, _ = select.select([process.stderr], [], [], 3)
                self.assertTrue(ready, "CLI did not signal the staged write")
                self.assertIn("Batch staged.", process.stderr.readline())
                yield process
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=3)

    def test_crash_and_retry_preserve_first_batch(self):
        """Recover exactly once from a process killed after staging its second batch."""
        self.assertEqual(json.loads(self.cli("import").stdout), {"checkpoint": 31, "processed": 2})
        first = self.cli("status").stdout
        self.assertEqual(json.loads(first), json.loads((ROOT / "examples/first.json").read_text()))

        with self.staged_import() as process:
            self.assertEqual(self.cli("status").stdout, first)
            process.kill()
            self.assertLess(process.wait(timeout=3), 0)
        self.assertEqual(self.cli("status").stdout, first)

        self.assertEqual(json.loads(self.cli("import").stdout), {"checkpoint": 70, "processed": 2})
        final = self.cli("status").stdout
        self.assertEqual(json.loads(final), json.loads((ROOT / "examples/final.json").read_text()))
        self.assertEqual(json.loads(self.cli("import").stdout), {"checkpoint": 70, "processed": 0})
        self.assertEqual(self.cli("status").stdout, final)

    def test_status_recovers_a_spilled_transaction(self):
        """Recover the last committed status even when a killed writer flushed pages."""
        self.cli("import")
        committed = self.cli("status").stdout
        payload = json.dumps({"receipt": "H-500", "item": "X" * 12000, "quantity": 1})
        with closing(sqlite3.connect(self.db)) as con, con:
            con.executemany("INSERT INTO inbox VALUES (?, 'harbor', ?)",
                            ((source_id, payload) for source_id in range(100, 500)))
        with self.staged_import("--batch-size", "500") as process:
            process.kill()
            self.assertLess(process.wait(timeout=3), 0)
        self.assertEqual(self.cli("status").stdout, committed)
        self.assertEqual(json.loads(self.cli("import").stdout), {"checkpoint": 70, "processed": 2})

    def test_second_input_with_large_gaps_and_invalid_rows(self):
        """Import a different sparse source and keep one explicit result per row."""
        rows = [
            (7, "harbor", '{"receipt":" H-7 ","item":"Paint","quantity":true}'),
            (91, "ridge", '{"ref":"R-91","sku":"Brush","units":"0018"}'),
            (600, "harbor", '{"receipt":" ","item":"Tray","quantity":3}'),
            (901, "ridge", '{broken'),
            (2**63 - 1, "harbor", '{"receipt":" H-1 ","item":" Mask ","quantity":2}'),
        ]
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("DELETE FROM inbox")
            con.executemany("INSERT INTO inbox VALUES (?, ?, ?)", rows)
        for expected in [91, 901, 2**63 - 1]:
            self.assertEqual(json.loads(self.cli("import").stdout)["checkpoint"], expected)

        self.assertEqual(json.loads(self.cli("status").stdout), {
            "checkpoint": 2**63 - 1,
            "outcomes": [
                {"id": 7, "supplier": "harbor", "status": "rejected", "reason": "invalid quantity"},
                {"id": 91, "supplier": "ridge", "status": "accepted",
                 "receipt": "R-91", "item": "Brush", "quantity": 18},
                {"id": 600, "supplier": "harbor", "status": "rejected",
                 "reason": "invalid receipt number"},
                {"id": 901, "supplier": "ridge", "status": "rejected", "reason": "invalid payload"},
                {"id": 2**63 - 1, "supplier": "harbor", "status": "accepted",
                 "receipt": "H-1", "item": "Mask", "quantity": 2},
            ],
        })
        self.assertEqual(json.loads(self.cli("import").stdout)["processed"], 0)

    def test_overlapping_writers(self):
        """Allow two import commands to finish at distinct batch boundaries."""
        with self.staged_import() as first, subprocess.Popen(
            [self.tool, "import", self.db], cwd=self.work,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as second:
            first_out, _ = first.communicate("\n", timeout=3)
            second_out, second_error = second.communicate(timeout=6)
            self.assertEqual(first.returncode, 0)
            self.assertEqual(second.returncode, 0, second_error)
        self.assertEqual(json.loads(first_out), {"checkpoint": 31, "processed": 2})
        self.assertEqual(json.loads(second_out), {"checkpoint": 70, "processed": 2})
        self.assertEqual(json.loads(self.cli("status").stdout),
                         json.loads((ROOT / "examples/final.json").read_text()))

    def test_invalid_invocations_leave_ledger_unchanged(self):
        """Reject an invalid batch size and a second seed without changing state."""
        before = self.db.read_bytes()
        self.assertEqual(self.cli("import", "--batch-size", "0", check=False).returncode, 2)
        self.assertEqual(self.cli("seed", check=False).returncode, 1)
        self.assertEqual(self.db.read_bytes(), before)
