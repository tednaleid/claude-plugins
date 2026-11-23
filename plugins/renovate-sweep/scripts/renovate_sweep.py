#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml"]
# ///

# ABOUTME: Read-only sweep of Renovate state across GitHub repos: open PRs with CI status,
# ABOUTME: dashboard items awaiting action, config errors, and default-branch-only workflows

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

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
EDITED_SECTION = "pr edited (blocked)"
EDITED_ITEM = re.compile(r"^\s*- \[[ x]\] <!-- rebase-branch=\S+ -->.*\(\.\./pull/(\d+)\)")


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

    A re-run leaves the older run in the list under the same workflow and job
    name, so only the most recently started run of each counts. Two workflows
    may each have a job with the same name; those are separate checks.
    Renovate's own stability-days status is informational and is left out.
    """
    latest: dict[tuple[str, str], dict] = {}
    for check in rollup:
        name = _check_name(check)
        if name == STABILITY_CHECK:
            continue
        key = (check.get("workflowName") or "", name)
        seen = latest.get(key)
        if seen is None or (check.get("startedAt") or "") >= (seen.get("startedAt") or ""):
            latest[key] = check
    if not latest:
        return {"state": "none", "failed": []}
    results = {key: _check_result(check) for key, check in latest.items()}
    failed = sorted({name for (_, name), result in results.items() if result in FAILING})
    if failed:
        return {"state": "fail", "failed": failed}
    if all(result in PASSING for result in results.values()):
        return {"state": "pass", "failed": []}
    return {"state": "pending", "failed": []}


def parse_dashboard(body: str) -> dict:
    """Pull the actionable items out of a Dependency Dashboard issue body.

    `edited_prs` holds the numbers of PRs whose branch someone other than
    Renovate pushed to. Renovate no longer rebases or closes those.
    """
    found: dict[str, list] = {key: [] for key in DASHBOARD_SECTIONS.values()}
    found["edited_prs"] = []
    heading = ""
    for line in body.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip().lower()
            continue
        section = DASHBOARD_SECTIONS.get(heading)
        item = DASHBOARD_ITEM.match(line)
        if section and item:
            found[section].append(item.group(2).strip())
        edited = EDITED_ITEM.match(line)
        if heading == EDITED_SECTION and edited:
            found["edited_prs"].append(int(edited.group(1)))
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
    return any(fnmatch.fnmatch(default_branch, str(pattern)) for pattern in branches)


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
            # A list entry is an event name or a one-key mapping of event to filters.
            merged: dict = {}
            for trigger in triggers:
                merged.update(trigger if isinstance(trigger, dict) else {trigger: None})
            triggers = merged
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


CONFIG_FILES = {"renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json"}
DASHBOARD_TITLE = "Dependency Dashboard"
SILENT_HINT = "No Renovate activity. Check that Silent mode is off in the Mend portal."
PR_FIELDS = "number,title,headRefName,files,mergeable,statusCheckRollup"
RUN_FIELDS = "workflowName,conclusion,status,createdAt"


class GhError(Exception):
    """A gh command exited non-zero; the message is its error output."""


def gh(*args: str) -> str:
    try:
        result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise GhError("gh not found on PATH") from None
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        raise GhError(lines[-1] if lines else f"gh exited {result.returncode}")
    return result.stdout


def gh_json(*args: str) -> Any:
    return json.loads(gh(*args))


def default_branch_of(repo: str) -> str:
    return gh_json("repo", "view", repo, "--json", "defaultBranchRef")["defaultBranchRef"]["name"]


def _has_renovate_config(repo: str, branch: str) -> bool:
    try:
        root = gh_json("api", f"repos/{repo}/git/trees/{branch}")["tree"]
    except GhError:
        return False
    if any(entry["path"] in CONFIG_FILES for entry in root):
        return True
    dot_github = next((entry for entry in root if entry["path"] == ".github"), None)
    if dot_github is None:
        return False
    try:
        sub = gh_json("api", f"repos/{repo}/git/trees/{dot_github['sha']}")["tree"]
    except GhError:
        return False
    return any(entry["path"] == "renovate.json" for entry in sub)


def discover_repos() -> list[tuple[str, str]]:
    """The user's own active repos that carry a Renovate config, with their default branch."""
    listed = gh_json("repo", "list", "--source", "--no-archived", "--limit", "300",
                     "--json", "nameWithOwner,defaultBranchRef")
    candidates = [(repo["nameWithOwner"], repo["defaultBranchRef"]["name"])
                  for repo in listed if repo.get("defaultBranchRef")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        keep = list(pool.map(lambda pair: _has_renovate_config(*pair), candidates))
    return sorted(pair for pair, wanted in zip(candidates, keep) if wanted)


def _workflow_texts(repo: str, branch: str) -> dict[str, str]:
    try:
        entries = gh_json("api", f"repos/{repo}/contents/.github/workflows?ref={branch}")
    except GhError:
        return {}
    texts = {}
    for entry in entries:
        name = entry["name"]
        if name.endswith((".yml", ".yaml")):
            texts[name] = gh("api", f"repos/{repo}/contents/.github/workflows/{name}?ref={branch}",
                             "-H", "Accept: application/vnd.github.raw")
    return texts


def gather_repo(repo: str, default_branch: str) -> dict:
    """Everything build_repo_report needs for one repo, fetched through gh."""
    prs = gh_json("pr", "list", "-R", repo, "--author", "app/renovate", "--state", "open",
                  "--limit", "50", "--json", PR_FIELDS)
    for pr in prs:
        compare = gh_json("api", f"repos/{repo}/compare/{default_branch}...{pr['headRefName']}")
        pr["behind_by"] = compare["behind_by"]
    issues = [issue for issue in gh_json(
        "api", f"repos/{repo}/issues?state=open&creator=renovate%5Bbot%5D&per_page=50")
        if "pull_request" not in issue]
    runs = gh_json("run", "list", "-R", repo, "--branch", default_branch, "--limit", "10",
                   "--json", RUN_FIELDS)
    return {"prs": prs, "issues": issues, "default_runs": runs,
            "workflows": _workflow_texts(repo, default_branch)}


def _default_ci(runs: list[dict]) -> str:
    """One state for the default branch, from the newest run of each workflow."""
    latest: dict[str, dict] = {}
    for run in runs:
        seen = latest.get(run["workflowName"])
        if seen is None or run["createdAt"] > seen["createdAt"]:
            latest[run["workflowName"]] = run
    if not latest:
        return "none"
    results = [(run.get("conclusion") or "").upper() for run in latest.values()]
    if any(result in FAILING for result in results):
        return "fail"
    if all(result in PASSING for result in results):
        return "pass"
    return "pending"


def build_repo_report(repo: str, default_branch: str, raw: dict, checkout: Path | None) -> dict:
    dashboards = [issue for issue in raw["issues"] if DASHBOARD_TITLE in issue["title"]]
    config_errors = [issue["title"] for issue in raw["issues"] if DASHBOARD_TITLE not in issue["title"]]
    items = parse_dashboard(dashboards[0].get("body") or "") if dashboards else parse_dashboard("")
    prs = [{
        "number": pr["number"],
        "title": pr["title"],
        "kind": classify_pr(pr["title"], pr["headRefName"]),
        "files": [changed["path"] for changed in pr.get("files") or []],
        "mergeable": pr.get("mergeable"),
        "up_to_date": pr.get("behind_by") == 0,
        "edited": pr["number"] in items["edited_prs"],
        "checks": summarize_checks(pr.get("statusCheckRollup") or []),
    } for pr in raw["prs"]]
    quiet = not prs and not dashboards and not config_errors
    return {
        "repo": repo,
        "checkout": str(checkout) if checkout else None,
        "default_branch": default_branch,
        "default_ci": _default_ci(raw["default_runs"]),
        "push_only_workflows": push_only_workflows(raw["workflows"], default_branch),
        "prs": prs,
        "pending_approval": items["pending_approval"],
        "awaiting_schedule": items["awaiting_schedule"],
        "config_errors": config_errors,
        "note": SILENT_HINT if quiet else "",
    }


def sweep(repos: list[str] | None, search_dir: Path) -> list[dict]:
    """One report per repo. A repo that cannot be read or parsed yields an error row and the sweep goes on."""
    checkouts = find_checkouts(search_dir)
    targets: list[tuple[str, str | None]] = (
        list(discover_repos()) if repos is None else [(repo, None) for repo in repos])

    def report(target: tuple[str, str | None]) -> dict:
        repo, branch = target
        try:
            branch = branch or default_branch_of(repo)
            raw = gather_repo(repo, branch)
            return build_repo_report(repo, branch, raw, checkouts.get(repo.lower()))
        except GhError as error:
            return {"repo": repo, "error": str(error)}
        except Exception as error:
            # An unexpected shape in one repo's data must not cost the other repos their rows.
            return {"repo": repo, "error": f"{type(error).__name__}: {error}"}

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(report, targets))


def render_table(reports: list[dict]) -> str:
    lines = []
    for report in reports:
        if "error" in report:
            lines += [report["repo"], f"  error: {report['error']}", ""]
            continue
        where = report["checkout"] or "no local checkout"
        lines.append(f"{report['repo']}  ({report['default_branch']} CI: {report['default_ci']}, {where})")
        for pr in report["prs"]:
            checks = pr["checks"]["state"]
            if pr["checks"]["failed"]:
                checks += f" ({', '.join(pr['checks']['failed'])})"
            flags = "" if pr["up_to_date"] else "  [behind default branch]"
            if pr["edited"]:
                flags += "  [edited; Renovate will not update it]"
            lines.append(f"  #{pr['number']:<4} {pr['kind']:<10} {checks:<24} {pr['title']}{flags}")
        if not report["prs"]:
            lines.append("  no open Renovate PRs")
        for label, key in (("pending approval", "pending_approval"), ("awaiting schedule", "awaiting_schedule")):
            if report[key]:
                lines.append(f"  {label}: {len(report[key])}")
                lines += [f"    - {title}" for title in report[key]]
        for title in report["config_errors"]:
            lines.append(f"  config error issue: {title}")
        if report["push_only_workflows"]:
            lines.append(f"  not covered by PR checks: {', '.join(report['push_only_workflows'])}")
        if report["note"]:
            lines.append(f"  note: {report['note']}")
        lines.append("")
    return "\n".join(lines)


def _default_search_dir() -> Path:
    result = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                            capture_output=True, text=True, check=False)
    if result.returncode == 0:
        return Path(result.stdout.strip()).parent
    return Path.cwd()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Report Renovate state across GitHub repos. Read-only.")
    parser.add_argument("--repo", action="append", metavar="OWNER/NAME",
                        help="limit the sweep to this repo (repeatable); default is every repo of yours with a Renovate config")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    parser.add_argument("--dir", type=Path, metavar="PATH",
                        help="directory holding local checkouts; default is the parent of the current repo")
    parser.add_argument("--version", action="version", version=f"renovate-sweep {VERSION}")
    args = parser.parse_args(argv)
    try:
        reports = sweep(args.repo, args.dir or _default_search_dir())
    except GhError as error:
        print(f"renovate-sweep: {error}", file=sys.stderr)
        return 1
    print(json.dumps(reports, indent=2) if args.json else render_table(reports))
    return 0


if __name__ == "__main__":
    sys.exit(main())
