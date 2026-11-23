#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml"]
# ///

# ABOUTME: Read-only sweep of Renovate state across GitHub repos: open PRs with CI status,
# ABOUTME: dashboard items awaiting action, config errors, and default-branch-only workflows

import fnmatch
import re
import subprocess
from pathlib import Path

import yaml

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


def _runs_on_push_to(push, default_branch: str) -> bool:
    """Whether a workflow's `push` trigger fires when a PR merges into the default branch."""
    if not isinstance(push, dict):
        return True
    branches = push.get("branches")
    if branches is None:
        return "tags" not in push
    if isinstance(branches, str):
        branches = [branches]
    return any(fnmatch.fnmatch(default_branch, pattern) for pattern in branches)


def push_only_workflows(workflows: dict[str, str], default_branch: str) -> list[str]:
    """Workflow files that run on a merge to the default branch but never on a PR.

    A PR's green checks say nothing about these, so they need a local run
    before a merge can be called safe.
    """
    found = []
    for name, text in workflows.items():
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError:
            continue
        if not isinstance(doc, dict):
            continue
        # YAML 1.1 reads the bare key `on` as the boolean True.
        triggers = doc.get("on", doc.get(True))
        if isinstance(triggers, str):
            triggers = {triggers: None}
        elif isinstance(triggers, list):
            triggers = {trigger: None for trigger in triggers}
        if not isinstance(triggers, dict) or "push" not in triggers:
            continue
        if "pull_request" in triggers or "pull_request_target" in triggers:
            continue
        if _runs_on_push_to(triggers["push"], default_branch):
            found.append(name)
    return sorted(found)


GITHUB_REMOTE = re.compile(r"^(?:git@github\.com:|(?:https|ssh)://(?:git@)?github\.com/)([^/]+)/(.+?)(?:\.git)?/?$")


def normalize_remote(url: str) -> str | None:
    """Reduce a GitHub remote URL to lower-case "owner/name"; None for any other host."""
    match = GITHUB_REMOTE.match(url.strip())
    if not match:
        return None
    return f"{match.group(1)}/{match.group(2)}".lower()


def find_checkouts(search_dir: Path) -> dict[str, Path]:
    """Map "owner/name" to each immediate subdirectory that is a checkout of that GitHub repo."""
    found: dict[str, Path] = {}
    if not search_dir.is_dir():
        return found
    for child in sorted(search_dir.iterdir()):
        if not (child / ".git").exists():
            continue
        result = subprocess.run(["git", "-C", str(child), "remote", "get-url", "origin"],
                                capture_output=True, text=True, check=False)
        repo = normalize_remote(result.stdout) if result.returncode == 0 else None
        if repo:
            found.setdefault(repo, child)
    return found
