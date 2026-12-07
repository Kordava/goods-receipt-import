"""Import one batch or read a consistent snapshot of the local SQLite ledger."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from receipts import normalize


NEXT_BATCH = "SELECT id, supplier, payload FROM inbox WHERE id > ? ORDER BY id LIMIT ?"


def connect(path: Path) -> sqlite3.Connection:
    """Open an existing ledger with write access for SQLite crash recovery."""
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=rw", uri=True, isolation_level=None)
    con.row_factory = sqlite3.Row
    return con


def _position(con: sqlite3.Connection) -> int:
    """Read the last committed source ID inside the caller's transaction."""
    row = con.execute("SELECT source_id FROM checkpoint WHERE singleton = 1").fetchone()
    if row is None:
        raise sqlite3.DatabaseError("checkpoint row missing")
    return row[0]


def import_batch(
    path: Path, size: int, before_commit: Callable[[], None] | None = None
) -> tuple[int, int]:
    """Commit at most one batch and its checkpoint as a single transaction."""
    with closing(connect(path)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        cursor = _position(con)
        batch = con.execute(NEXT_BATCH, (cursor, size)).fetchall()
        if not batch:
            return cursor, 0

        for source_id, supplier, payload in batch:
            try:
                details = (*normalize(supplier, payload), None)
            except ValueError as error:
                details = (None, None, None, str(error))
            con.execute(
                "INSERT INTO journal (source_id, supplier, receipt, item, quantity, reason) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (source_id, supplier, *details),
            )

        cursor = batch[-1]["id"]
        con.execute("UPDATE checkpoint SET source_id = ? WHERE singleton = 1", (cursor,))
        if before_commit is not None:
            before_commit()
        return cursor, len(batch)


def status(path: Path) -> dict:
    """Return all committed outcomes together with their checkpoint."""
    with closing(connect(path)) as con, con:
        con.execute("BEGIN")
        cursor = _position(con)
        rows = con.execute(
            "SELECT source_id, supplier, receipt, item, quantity, reason FROM journal ORDER BY source_id"
        )
        outcomes = []
        for row in rows:
            outcome = {"id": row["source_id"], "supplier": row["supplier"]}
            if row["reason"] is None:
                outcome.update(
                    status="accepted", receipt=row["receipt"], item=row["item"], quantity=row["quantity"]
                )
            else:
                outcome.update(status="rejected", reason=row["reason"])
            outcomes.append(outcome)
        return {"checkpoint": cursor, "outcomes": outcomes}
