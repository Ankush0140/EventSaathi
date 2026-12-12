"""Deterministic readiness for an already authorized dashboard snapshot."""

from typing import NamedTuple

from .coordination import COMPLETED_TASK_STATUS, OPEN_ISSUE_STATUS, URGENT_PRIORITY, is_overdue


class ReadinessDetails(NamedTuple):
    summary: dict
    pending: list
    overdue: list
    urgent_issues: list


def calculate_readiness(tasks, issues, *, team_id, now):
    return readiness_details(tasks, issues, team_id=team_id, now=now).summary


def readiness_details(tasks, issues, *, team_id, now):
    """Use active scoped tasks and narrow the existing issue view to team-tagged issues."""
    critical = [task for task in tasks if task["priority"] == URGENT_PRIORITY]
    total = len(critical)
    pending = [task for task in critical if task["status"] != COMPLETED_TASK_STATUS]
    completed = total - len(pending)
    overdue = [task for task in pending if is_overdue(task, now)]
    urgent_issues = [
        issue for issue in issues
        if issue["priority"] == URGENT_PRIORITY
        and issue["status"] == OPEN_ISSUE_STATUS
        and (team_id is None or issue["team_id"] == team_id)
    ]

    if overdue or urgent_issues:
        status = "needs_attention"
    elif not total:
        status = "not_assessed"
    elif completed < total:
        status = "in_progress"
    else:
        status = "ready"

    summary = {
        "scope": "event" if team_id is None else "team",
        "status": status,
        "critical_total": total,
        "critical_completed": completed,
        "critical_pending": len(pending),
        "critical_overdue": len(overdue),
        "urgent_open_issues": len(urgent_issues),
        "critical_progress_percent": (completed * 100 + total // 2) // total if total else None,
    }
    return ReadinessDetails(summary, pending, overdue, urgent_issues)
