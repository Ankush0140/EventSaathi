"""Deterministic readiness for an already authorized dashboard snapshot."""

from .coordination import COMPLETED_TASK_STATUS, OPEN_ISSUE_STATUS, URGENT_PRIORITY
from .replies import is_overdue


def calculate_readiness(tasks, issues, *, team_id, now):
    """Use active scoped tasks and narrow the existing issue view to team-tagged issues."""
    critical = [task for task in tasks if task["priority"] == URGENT_PRIORITY]
    total = len(critical)
    completed = sum(task["status"] == COMPLETED_TASK_STATUS for task in critical)
    overdue = sum(is_overdue(task, now) for task in critical)
    urgent_issues = sum(
        issue["priority"] == URGENT_PRIORITY
        and issue["status"] == OPEN_ISSUE_STATUS
        and (team_id is None or issue["team_id"] == team_id)
        for issue in issues
    )

    if overdue or urgent_issues:
        status = "needs_attention"
    elif not total:
        status = "not_assessed"
    elif completed < total:
        status = "in_progress"
    else:
        status = "ready"

    return {
        "scope": "event" if team_id is None else "team",
        "status": status,
        "critical_total": total,
        "critical_completed": completed,
        "critical_pending": total - completed,
        "critical_overdue": overdue,
        "urgent_open_issues": urgent_issues,
        "critical_progress_percent": (completed * 100 + total // 2) // total if total else None,
    }
