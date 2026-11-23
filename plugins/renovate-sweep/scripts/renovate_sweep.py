#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml"]
# ///

# ABOUTME: Read-only sweep of Renovate state across GitHub repos: open PRs with CI status,
# ABOUTME: dashboard items awaiting action, config errors, and default-branch-only workflows

import re

VERSION = "0.1.0"  # SYNC_PLUGIN_VERSION kept in step with plugin.json by scripts/sync-marketplace.ts

STABILITY_CHECK = "renovate/stability-days"
PASSING = {"SUCCESS", "SKIPPED", "NEUTRAL"}
FAILING = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}

DASHBOARD_SECTIONS = {
    "pending approval": "pending_approval",
    "awaiting schedule": "awaiting_schedule",
}
DASHBOARD_ITEM = re.compile(r"^\s*- \[[ x]\] <!-- (approve|unschedule)-branch=\S+ -->(.+)$")


def classify_pr(title: str, branch: str) -> str:
    """Name the kind of Renovate PR, which decides how much scrutiny it needs."""
    if "[SECURITY]" in title:
        return "security"
    if branch == "renovate/lock-file-maintenance":
        return "lock-file"
    if branch == "renovate/non-major":
        return "non-major"
    if branch.startswith("renovate/major-"):
        return "major"
    major = re.search(r"-(\d+)\.x$", branch)
    if major and major.group(1) != "0":
        return "major"
    return "other"


def _check_name(check: dict) -> str:
    return check.get("name") or check.get("context") or ""


def _check_result(check: dict) -> str:
    return (check.get("conclusion") or check.get("status") or check.get("state") or "").upper()


def summarize_checks(rollup: list[dict]) -> dict:
    """Reduce a PR's check list to one state.

    A re-run leaves the older run in the list under the same name, so only the
    most recently started run of each name counts. Renovate's own stability-days
    status is informational and is left out.
    """
    latest: dict[str, dict] = {}
    for check in rollup:
        name = _check_name(check)
        if name == STABILITY_CHECK:
            continue
        seen = latest.get(name)
        if seen is None or (check.get("startedAt") or "") >= (seen.get("startedAt") or ""):
            latest[name] = check
    if not latest:
        return {"state": "none", "failed": []}
    results = {name: _check_result(check) for name, check in latest.items()}
    failed = sorted(name for name, result in results.items() if result in FAILING)
    if failed:
        return {"state": "fail", "failed": failed}
    if all(result in PASSING for result in results.values()):
        return {"state": "pass", "failed": []}
    return {"state": "pending", "failed": []}


def parse_dashboard(body: str) -> dict:
    """Pull the actionable items out of a Dependency Dashboard issue body."""
    found: dict[str, list[str]] = {key: [] for key in DASHBOARD_SECTIONS.values()}
    section = None
    for line in body.splitlines():
        if line.startswith("## "):
            section = DASHBOARD_SECTIONS.get(line[3:].strip().lower())
            continue
        item = DASHBOARD_ITEM.match(line)
        if section and item:
            found[section].append(item.group(2).strip())
    return found
