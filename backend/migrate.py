"""Stage a migrated SQLite copy while retaining the original for rollback."""

import argparse
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .event import IST
from .migrations import legacy_layout, migrate


def create_migrated_copy(source, destination, *, now=None):
    """Snapshot source read-only and publish a validated copy at a new path."""
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    if not source.is_file():
        raise ValueError(f"Source is not a database file: {source}")
    for suffix in ("", "-journal", "-wal", "-shm"):
        candidate = Path(str(destination) + suffix)
        if candidate.exists() or candidate.is_symlink():
            raise FileExistsError(f"Destination database or sidecar already exists: {candidate}")

    with TemporaryDirectory(prefix=".eventsaathi-migration-", dir=destination.parent) as temp:
        staging = Path(temp) / "database.sqlite3"
        with closing(sqlite3.connect(staging)) as copy:
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
                original.backup(copy)
            # Publish one self-contained file, even if the source used WAL.
            if copy.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                raise ValueError("Could not switch the staged database to a self-contained journal mode.")
            if copy.execute("PRAGMA user_version").fetchone()[0] == 0 and not legacy_layout(copy):
                raise ValueError("Source is empty. Start the app with a new database path instead.")
            migrate(copy, now or datetime.now(IST), allow_legacy=True)
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("The migrated copy did not pass SQLite integrity_check.")
            if copy.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("The migrated copy did not pass SQLite foreign_key_check.")
        # Same-directory hard link publishes the complete file without replacing an existing path.
        os.link(staging, destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        destination = create_migrated_copy(args.source, args.destination)
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Migration failed: {error}\n")
    print(f"Verified migrated copy: {destination}")


if __name__ == "__main__":
    main()
