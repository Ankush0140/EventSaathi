"""Measure authenticated dashboard polling against an isolated loopback server.

Run from the repo root with python -m scripts.benchmark_dashboard.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter, sleep

import httpx

from backend.auth import AuthConfig, PASSWORD_HASHER, issue_session
from backend.event import IST
from backend.store import Store


def populate(path, users):
    now = datetime.now(IST)
    store = Store(path)
    store.initialize(now)
    password_hash = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))
    teams = [f"crew-{index}" for index in range(8)]
    with store.connect(write=True) as db:
        event = db.execute("""
            INSERT INTO events(name,venue,city,duration,event_date,end_date,status)
            VALUES ('Finale rehearsal','Main hall','Pune','1 day',?,?,'active')
        """, (now.date().isoformat(), now.date().isoformat())).lastrowid
        db.executemany("INSERT INTO teams(event_id,id,name) VALUES (?,?,?)",
                       ((event, team, f"Crew {index+1}") for index, team in enumerate(teams)))
        accounts = []
        for index in range(51):
            account = db.execute("INSERT INTO users(username,display_name,password_hash) VALUES (?,?,?)",
                                 (f"benchmark-{index}", f"Reviewer {index}", password_hash)).lastrowid
            team = teams[(index - 1) % len(teams)] if index else None
            db.execute("INSERT INTO event_memberships(event_id,user_id,role,team_id) VALUES (?,?,?,?)",
                       (event, account, "member" if index else "manager", team))
            accounts.append(account)
        for index in range(200):
            team = teams[index % len(teams)]
            due = now + timedelta(minutes=index - 35)
            completed = index % 5 == 0
            assignee = accounts[1 + index % 48] if index % 2 else None
            task = db.execute("""
                INSERT INTO tasks(event_id,title,assigned_team_id,assignee_user_id,due_at,status,created_at,completed_at)
                VALUES (?,?,?,?,?,?,?,?)
            """, (event, f"Rehearsal checklist {index+1}", team, assignee, due.isoformat(),
                  "completed" if completed else "open", now.isoformat(), now.isoformat() if completed else None)).lastrowid
            Store.record_activity(db, event, task, "created", now.isoformat(), actor_user_id=accounts[0])
        sessions = [issue_session(db, account, now)[0] for account in accounts[:users]]
    return event, sessions


def measure(client, route, repetitions, conditional):
    first = client.get(route)
    first.raise_for_status()
    tag = first.headers["etag"]
    records = []
    for _ in range(repetitions):
        start = perf_counter()
        result = client.get(route, headers={"If-None-Match": tag} if conditional else {})
        elapsed = (perf_counter() - start) * 1000
        expected = 304 if conditional else 200
        if result.status_code != expected:
            raise RuntimeError(f"Expected {expected}, received {result.status_code}.")
        records.append((elapsed, len(result.content)))
    return records


def summarize(samples, elapsed):
    timings = [duration for duration, _ in samples]
    return {
        "requests": len(samples),
        "p50_ms": round(statistics.median(timings), 2),
        "p95_ms": round(statistics.quantiles(timings, n=100, method="inclusive")[94], 2),
        "max_ms": round(max(timings), 2),
        "mean_body_bytes": round(statistics.mean(size for _, size in samples), 1),
        "elapsed_seconds": round(elapsed, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=3315, type=int)
    parser.add_argument("--users", default=12, type=int, choices=range(2, 52))
    parser.add_argument("--requests", default=25, type=int)
    args = parser.parse_args()
    if args.requests < 1:
        parser.error("--requests must be positive")
    with tempfile.TemporaryDirectory(prefix="eventsaathi-benchmark-") as directory:
        db = Path(directory) / "fixture.sqlite3"
        event, sessions = populate(db, args.users)
        env = {**os.environ, "EVENTSAATHI_AUTH_MODE": "localhost", "EVENTSAATHI_DB": str(db)}
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(args.port),
             "--no-access-log"],
            env=env,
        )
        base = f"http://127.0.0.1:{args.port}"
        route = f"/api/events/{event}/dashboard"
        clients = [httpx.Client(base_url=base, trust_env=False, timeout=10,
                                cookies={AuthConfig("localhost").cookie("session"): token}) for token in sessions]
        try:
            for _ in range(80):
                if server.poll() is not None:
                    raise RuntimeError("Benchmark server exited during startup.")
                try:
                    if clients[0].get("/api/health").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                sleep(.1)
            else:
                raise RuntimeError("Benchmark server did not start.")
            report = {"teams": 8, "members": 50, "tasks": 200, "concurrent_sessions": args.users}
            for conditional in (False, True):
                start = perf_counter()
                with ThreadPoolExecutor(max_workers=args.users) as executor:
                    tasks = [executor.submit(measure, client, route, args.requests, conditional) for client in clients]
                    results = [record for future in tasks for record in future.result()]
                report["conditional_304" if conditional else "full_200"] = summarize(results, perf_counter() - start)
            print(json.dumps(report, indent=2))
        finally:
            for client in clients:
                client.close()
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
