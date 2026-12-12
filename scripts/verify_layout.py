"""Run the headless Chrome layout check against a disposable EventSaathi database."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from time import sleep

import httpx

from backend.auth import PASSWORD_HASHER
from backend.event import IST
from backend.setup_manager import bootstrap_manager
from backend.store import Store


def main():
    chrome = Path(os.environ.get("EVENTSAATHI_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    if not chrome.is_file():
        raise SystemExit("Set EVENTSAATHI_CHROME to an installed Chrome executable.")
    with (tempfile.TemporaryDirectory(prefix="eventsaathi-layout-") as directory,
          tempfile.TemporaryDirectory(prefix="eventsaathi-chrome-", ignore_cleanup_errors=True) as chrome_directory):
        root = Path(directory)
        db = root / "layout.sqlite3"
        store = Store(db)
        now = datetime.now(IST)
        store.initialize(now)
        password = secrets.token_urlsafe(26)
        bootstrap_manager(store, "layout-manager", "Layout Manager", password)
        with store.connect(write=True) as connection:
            connection.execute("UPDATE events SET name=? WHERE id=1", ("Royal Destination Wedding",))
            member_id = connection.execute(
                "INSERT INTO users(username,display_name,password_hash) VALUES (?,?,?)",
                ("layout-member", "Layout Member", PASSWORD_HASHER.hash(password)),
            ).lastrowid
            connection.execute("INSERT INTO event_memberships(event_id,user_id,role,team_id) VALUES (1,?,'member','production')",
                               (member_id,))
            connection.execute("""
                INSERT INTO tasks(event_id,title,assigned_team_id,assignee_user_id,due_at,status,created_at,priority)
                VALUES (1,'Layout fixture task','production',?,?,'open',?,'urgent')
            """, (member_id, (now + timedelta(hours=1)).isoformat(), now.isoformat()))
        env = {**os.environ, "EVENTSAATHI_AUTH_MODE": "localhost", "EVENTSAATHI_DB": str(db)}
        server = subprocess.Popen([
            sys.executable, "-c",
            'import os, uvicorn; from backend.main import create_app; '
            'uvicorn.run(create_app(static_directory=os.environ.get("EVENTSAATHI_LAYOUT_DIST")), '
            'host="127.0.0.1", port=3316, access_log=False)',
        ], env=env)
        browser = None
        try:
            profile = Path(chrome_directory)
            flags = ["--headless=new", "--disable-gpu", "--disable-background-networking", "--no-first-run",
                     "--disable-default-apps", "--disable-extensions", "--disable-component-update",
                     "--remote-debugging-port=0", f"--user-data-dir={profile}"]
            # Opt in only for a disposable test profile inside a restricted host environment.
            if os.environ.get("EVENTSAATHI_BROWSER_TEST_NO_SANDBOX") == "1":
                flags.append("--no-sandbox")
            browser = subprocess.Popen([str(chrome), *flags, "about:blank"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            debug = profile / "DevToolsActivePort"
            with httpx.Client(trust_env=False, timeout=2) as client:
                for _ in range(80):
                    if server.poll() is not None or browser.poll() is not None:
                        raise RuntimeError("Chrome or the localhost server exited before the layout check.")
                    try:
                        if debug.is_file() and client.get("http://127.0.0.1:3316/api/health").is_success:
                            port, endpoint = debug.read_text().splitlines()[:2]
                            break
                    except (OSError, ValueError, httpx.TransportError):
                        pass
                    sleep(.1)
                else:
                    raise RuntimeError("Chrome DevTools or the localhost server did not become ready.")
            test_env = {**env, "EVENTSAATHI_LAYOUT_FIXTURE": json.dumps({
                "socket": f"ws://127.0.0.1:{port}{endpoint}", "password": password,
                "url": "http://127.0.0.1:3316",
            })}
            subprocess.run(["node", "scripts/verify_layout.mjs"], env=test_env, check=True, timeout=100)
        finally:
            server.terminate()
            server.wait(timeout=10)
            if browser is not None:
                try:
                    browser.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    browser.terminate()
                    browser.wait(timeout=10)


if __name__ == "__main__":
    main()
