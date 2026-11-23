# ABOUTME: tests for renovate_sweep's report assembly and rendering, fed with
# ABOUTME: recorded gh JSON so no test touches the network
import renovate_sweep
from renovate_sweep import GhError, build_repo_report, render_table, sweep


def raw(**over):
    base = {"prs": [], "issues": [], "default_runs": [], "workflows": {}}
    return base | over


def test_quiet_repo_gets_silent_mode_hint():
    r = build_repo_report("o/a", "main", raw(), None)
    assert r["prs"] == [] and r["pending_approval"] == []
    assert "Silent mode" in r["note"]


def test_pr_fields():
    pr = {"number": 6, "title": "deps: lock file maintenance", "headRefName": "renovate/lock-file-maintenance",
          "files": [{"path": "bun.lock"}], "mergeable": "MERGEABLE", "behind_by": 3,
          "statusCheckRollup": [{"name": "check", "conclusion": "FAILURE"}]}
    dash = {"title": "Dependency Dashboard", "body": "## Pending Approval\n - [ ] <!-- approve-branch=renovate/x-2.x -->Update x to v2\n"}
    r = build_repo_report("o/a", "main", raw(prs=[pr], issues=[dash]), None)
    assert r["prs"] == [{"number": 6, "title": "deps: lock file maintenance", "kind": "lock-file",
                         "files": ["bun.lock"], "mergeable": "MERGEABLE", "up_to_date": False,
                         "edited": False, "checks": {"state": "fail", "failed": ["check"]}}]
    assert r["pending_approval"] == ["Update x to v2"]
    assert r["note"] == ""


def test_pr_edited_by_someone_else_is_marked():
    pr = {"number": 7, "title": "deps: lock file maintenance", "headRefName": "renovate/lock-file-maintenance",
          "files": [], "mergeable": "MERGEABLE", "behind_by": 0, "statusCheckRollup": []}
    dash = {"title": "Dependency Dashboard", "body": "## PR Edited (Blocked)\n - [ ] <!-- rebase-branch=renovate/lock-file-maintenance -->[deps: lock file maintenance](../pull/7)\n"}
    r = build_repo_report("o/a", "main", raw(prs=[pr], issues=[dash]), None)
    assert r["prs"][0]["edited"] is True
    assert "edited" in render_table([r])


def test_config_error_issue_is_reported():
    issue = {"title": "Action Required: Fix Renovate Configuration", "body": ""}
    r = build_repo_report("o/a", "main", raw(issues=[issue]), None)
    assert r["config_errors"] == ["Action Required: Fix Renovate Configuration"]
    assert r["note"] == ""


def test_default_ci_uses_latest_run_per_workflow():
    runs = [{"workflowName": "CI", "conclusion": "success", "createdAt": "2026-11-23T16:00:00Z"},
            {"workflowName": "CI", "conclusion": "failure", "createdAt": "2026-11-23T15:00:00Z"},
            {"workflowName": "Deploy", "conclusion": "failure", "createdAt": "2026-11-23T16:00:00Z"}]
    assert build_repo_report("o/a", "main", raw(default_runs=runs), None)["default_ci"] == "fail"
    assert build_repo_report("o/a", "main", raw(default_runs=runs[:2]), None)["default_ci"] == "pass"
    assert build_repo_report("o/a", "main", raw(), None)["default_ci"] == "none"


def test_report_carries_checkout_and_push_only_workflows(tmp_path):
    workflows = {"deploy.yml": "on:\n  push:\n    branches: [main]\n"}
    r = build_repo_report("o/a", "main", raw(workflows=workflows), tmp_path)
    assert r["checkout"] == str(tmp_path)
    assert r["push_only_workflows"] == ["deploy.yml"]
    assert build_repo_report("o/a", "main", raw(), None)["checkout"] is None


def test_sweep_continues_after_gh_error(monkeypatch, tmp_path):
    def fake_gather(repo, default_branch):
        if repo == "o/bad":
            raise GhError("HTTP 403")
        return raw()

    monkeypatch.setattr(renovate_sweep, "gather_repo", fake_gather)
    monkeypatch.setattr(renovate_sweep, "default_branch_of", lambda repo: "main")
    reports = sweep(["o/bad", "o/good"], tmp_path)
    assert reports[0] == {"repo": "o/bad", "error": "HTTP 403"}
    assert reports[1]["repo"] == "o/good"


def test_sweep_turns_an_unexpected_exception_into_an_error_row(monkeypatch, tmp_path):
    def fake_gather(repo, default_branch):
        if repo == "o/odd":
            return {"prs": [{"number": 1}], "issues": [], "default_runs": [], "workflows": {}}
        return raw()

    monkeypatch.setattr(renovate_sweep, "gather_repo", fake_gather)
    monkeypatch.setattr(renovate_sweep, "default_branch_of", lambda repo: "main")
    reports = sweep(["o/odd", "o/good"], tmp_path)
    assert reports[0]["repo"] == "o/odd" and "KeyError" in reports[0]["error"]
    assert reports[1]["repo"] == "o/good"


def test_render_table_mentions_every_repo_and_error():
    out = render_table([{"repo": "o/bad", "error": "HTTP 403"},
                        build_repo_report("o/good", "main", raw(), None)])
    assert "o/bad" in out and "HTTP 403" in out and "o/good" in out
