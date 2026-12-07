"""Create a fresh demo ledger with sparse IDs and two supplier formats."""

import json
from contextlib import closing
from pathlib import Path

from ledger import connect


SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE inbox (
    id INTEGER PRIMARY KEY CHECK (id > 0),
    supplier TEXT NOT NULL CHECK (typeof(supplier) = 'text'),
    payload TEXT NOT NULL CHECK (typeof(payload) = 'text')
);
CREATE TABLE journal (
    source_id INTEGER PRIMARY KEY,
    supplier TEXT NOT NULL,
    receipt TEXT,
    item TEXT,
    quantity INTEGER,
    reason TEXT
);
CREATE TABLE checkpoint (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    source_id INTEGER NOT NULL
);
INSERT INTO checkpoint VALUES (1, 0);
"""

DEMO_INBOX = (
    (10, "harbor", {"receipt": "H-104", "item": "M6 washers", "quantity": 12}),
    (31, "ridge", {"ref": "R-222", "sku": "Packing tape", "units": "5"}),
    (56, "ridge", {"ref": "R-227", "sku": "Cable ties", "units": "3.5"}),
    (70, "harbor", {"receipt": "H-109", "item": "Gloves", "quantity": 9}),
)


def seed(path: Path) -> None:
    """Initialize a new file without overwriting an existing ledger."""
    with path.open("xb"):
        pass
    with closing(connect(path)) as con, con:
        con.executescript(SCHEMA)
        con.executemany(
            "INSERT INTO inbox (id, supplier, payload) VALUES (?, ?, ?)",
            [(source_id, supplier, json.dumps(payload)) for source_id, supplier, payload in DEMO_INBOX],
        )
