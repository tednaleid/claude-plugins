# ABOUTME: tests for renovate_sweep's pure classification helpers: PR kind,
# ABOUTME: CI check summaries, and Dependency Dashboard parsing
from renovate_sweep import classify_pr, parse_dashboard, summarize_checks


def test_classify_pr():
    assert classify_pr("Update module x/net to v0.55.0 [SECURITY]", "renovate/go-golang.org-x-net-vulnerability") == "security"
    assert classify_pr("deps: lock file maintenance", "renovate/lock-file-maintenance") == "lock-file"
    assert classify_pr("Update non-major dependencies", "renovate/non-major") == "non-major"
    assert classify_pr("Update dependency typescript to v7", "renovate/typescript-7.x") == "major"
    assert classify_pr("Update vitest monorepo to v5", "renovate/major-vitest-monorepo") == "major"
    assert classify_pr("Update dependency ty to v0.0.104", "renovate/ty-0.x") == "other"


def test_summarize_checks_ignores_stability_days():
    rollup = [{"name": "check", "conclusion": "SUCCESS", "startedAt": "2026-11-23T15:00:00Z"},
              {"context": "renovate/stability-days", "state": "PENDING"}]
    assert summarize_checks(rollup) == {"state": "pass", "failed": []}


def test_summarize_checks_newer_run_wins():
    rollup = [{"name": "check", "conclusion": "FAILURE", "startedAt": "2026-11-23T15:00:00Z"},
              {"name": "check", "conclusion": "SUCCESS", "startedAt": "2026-11-23T16:00:00Z"}]
    assert summarize_checks(rollup) == {"state": "pass", "failed": []}
    assert summarize_checks(list(reversed(rollup))) == {"state": "pass", "failed": []}


def test_summarize_checks_newer_run_in_progress_is_pending():
    rollup = [{"name": "check", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "2026-11-23T16:00:00Z"},
              {"name": "check", "conclusion": "FAILURE", "startedAt": "2026-11-23T15:00:00Z"}]
    assert summarize_checks(rollup) == {"state": "pending", "failed": []}


def test_summarize_checks_same_job_name_in_two_workflows():
    rollup = [{"name": "build", "workflowName": "CI", "conclusion": "FAILURE", "startedAt": "2026-11-23T15:00:00Z"},
              {"name": "build", "workflowName": "Docs", "conclusion": "SUCCESS", "startedAt": "2026-11-23T16:00:00Z"}]
    assert summarize_checks(rollup) == {"state": "fail", "failed": ["build"]}


def test_summarize_checks_states():
    assert summarize_checks([]) == {"state": "none", "failed": []}
    assert summarize_checks([{"name": "e2e", "status": "IN_PROGRESS", "conclusion": ""}])["state"] == "pending"
    assert summarize_checks([{"name": "a", "conclusion": "SUCCESS"}, {"name": "b", "conclusion": "FAILURE"}]) == {"state": "fail", "failed": ["b"]}
    assert summarize_checks([{"name": "a", "conclusion": "SUCCESS"}, {"name": "e2e", "conclusion": "SKIPPED"}])["state"] == "pass"


def test_parse_dashboard():
    body = """## Pending Approval
 - [ ] <!-- approve-branch=renovate/typescript-7.x -->chore: update dependency typescript to v7
 - [ ] <!-- approve-all-pending-prs -->**Create all pending approval PRs at once**
## Awaiting Schedule
 - [ ] <!-- unschedule-branch=renovate/non-major -->chore: update non-major dependencies (`wxt`)
 - [ ] <!-- create-all-awaiting-schedule-prs -->**Create all awaiting schedule PRs at once**
## Detected Dependencies
"""
    assert parse_dashboard(body) == {
        "pending_approval": ["chore: update dependency typescript to v7"],
        "awaiting_schedule": ["chore: update non-major dependencies (`wxt`)"],
        "edited_prs": [],
    }
    assert parse_dashboard("") == {"pending_approval": [], "awaiting_schedule": [], "edited_prs": []}


def test_parse_dashboard_edited_prs():
    body = """## PR Edited (Blocked)
The following updates have been manually edited so Renovate will no longer make changes.
 - [ ] <!-- rebase-branch=renovate/lock-file-maintenance -->[deps: lock file maintenance](../pull/7)
## Detected Dependencies
"""
    assert parse_dashboard(body)["edited_prs"] == [7]
