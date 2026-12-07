"""Provision the first manager through a local terminal."""

import argparse
from datetime import datetime
import getpass
from pathlib import Path
import sqlite3
import sys

from .auth import hash_password, username_key
from .event import IST, LEGACY_EVENT_ID
from .store import Store


def bootstrap_manager(store, username, display_name, password, event_id=LEGACY_EVENT_ID):
    username = username_key(username)
    display_name = display_name.strip()
    if not 1 <= len(display_name) <= 80:
        raise ValueError("Enter a display name of 1–80 characters.")
    encoded = hash_password(password)
    with store.connect(write=True) as db:
        if db.execute("SELECT id FROM users LIMIT 1").fetchone():
            raise ValueError("Setup is only available before the first account is provisioned.")
        if not db.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone():
            raise ValueError("The selected event does not exist.")
        user_id = db.execute("INSERT INTO users (username, display_name, password_hash) VALUES (?, ?, ?)",
                             (username, display_name, encoded)).lastrowid
        db.execute("INSERT INTO event_memberships (event_id, user_id, role) VALUES (?, ?, 'manager')",
                   (event_id, user_id))
    return user_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--event", type=int, default=LEGACY_EVENT_ID)
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Use a local interactive terminal for password entry.")
    try:
        password = getpass.getpass("Manager password (12–128 characters): ")
        if password != getpass.getpass("Repeat password: "):
            raise ValueError("The passwords did not match.")
        store = Store(args.db)
        store.initialize(datetime.now(IST))
        bootstrap_manager(store, args.username, args.name, password, args.event)
    except (OSError, sqlite3.Error, ValueError, EOFError) as error:
        parser.exit(1, f"Setup failed: {error}\n")
    print(f"Manager created for event {args.event}.")


if __name__ == "__main__":
    main()
