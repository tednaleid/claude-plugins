# renovate-sweep Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `renovate-sweep` plugin: a script that reports Renovate state across Ted's GitHub repos, and a skill that triages, verifies, fixes, and merges on request.

**Architecture:** One PEP 723 `uv` script, `renovate_sweep.py`, split into pure functions (classification and parsing, unit tested with recorded JSON) and a thin `gh` layer that gathers data and assembles a report. `SKILL.md` holds the judgment steps and points at two reference files.

**Tech Stack:** Python 3.12, `uv` single-file script, PyYAML, `gh` CLI, pytest.

**Spec:** `docs/spec/renovate-sweep-design.md`

## Global Constraints

- Script starts with the `uv` shebang and PEP 723 block used by `plugins/worktree/scripts/worktree_tool.py`: `requires-python = ">=3.12"`, `dependencies = ["pyyaml"]`.
- Every code file starts with two `# ABOUTME: ` comment lines.
- `VERSION = "0.1.0"  # SYNC_PLUGIN_VERSION ...` line in the script, same marker comment as `worktree_tool.py`, matching `plugin.json` version `0.1.0`.
- No network in tests. Tests feed recorded `gh` JSON and YAML strings to pure functions.
- `SKILL.md` under 500 lines; heavy content in `references/`; explain reasoning, not rote rules.
- No emoji or em dashes in any file.
- `just check`, `just test`, and `just typecheck` pass before each commit.
- The script never merges, pushes, edits issues, or writes outside stdout. It only reads.

## Review Focus

1. A PR's check list holds two runs with the same name, an older failure and a newer success. Expected: the newer run decides. Test in Task 1.
2. PyYAML parses the workflow key `on:` as the boolean `True`. Expected: triggers are still read. Test in Task 2.
3. A workflow triggers on `push` limited to `tags`. Expected: not reported as a default-branch-only workflow, since a merge does not run it. Test in Task 2.
4. A repo has a Renovate config but no dashboard issue and no PRs. Expected: reported as quiet with a hint to check Mend Silent mode, no crash. Test in Task 3.
5. `gh` fails for one repo (permissions, rate limit). Expected: that repo's row carries the error text and the sweep continues. Test in Task 3.

---

## File Structure

| File | Responsibility |
|---|---|
| `plugins/renovate-sweep/.claude-plugin/plugin.json` | plugin metadata, version `0.1.0` |
| `plugins/renovate-sweep/scripts/renovate_sweep.py` | the sweep script |
| `plugins/renovate-sweep/skills/renovate-sweep/SKILL.md` | the procedure |
| `plugins/renovate-sweep/skills/renovate-sweep/references/gotchas.md` | known Renovate and Mend behaviors |
| `plugins/renovate-sweep/skills/renovate-sweep/references/setup.md` | adding Renovate to a repo |
| `plugins/renovate-sweep/README.md` | what the plugin does, how to run the script by hand |
| `tests/renovate_sweep/test_classify.py` | Task 1 tests |
| `tests/renovate_sweep/test_workflows.py` | Task 2 tests |
| `tests/renovate_sweep/test_report.py` | Task 3 tests |
| `justfile`, `ty.toml` | add PyYAML to `test` and `typecheck`; add the script dir to `extra-paths` |

Tests import the script the same way `tests/worktree/test_worktree_tool.py` imports `worktree_tool`.

---

### Task 1: Scaffold and PR classification

**Files:**
- Create: `plugins/renovate-sweep/.claude-plugin/plugin.json`, `plugins/renovate-sweep/scripts/renovate_sweep.py`, `tests/renovate_sweep/test_classify.py`
- Modify: `justfile` (`test`, `test-ui`, `typecheck` recipes gain `--with pyyaml`), `ty.toml` (`extra-paths`)

**Interfaces:**
- Produces:
  - `classify_pr(title: str, branch: str) -> str`, one of `"security"`, `"lock-file"`, `"non-major"`, `"major"`, `"other"`
  - `summarize_checks(rollup: list[dict]) -> dict` with keys `state` (`"pass"`, `"fail"`, `"pending"`, `"none"`) and `failed` (list of check names)
  - `parse_dashboard(body: str) -> dict` with keys `pending_approval` and `awaiting_schedule`, each a list of titles

- [ ] **Step 1: Write the failing tests**

```python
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
    }
    assert parse_dashboard("") == {"pending_approval": [], "awaiting_schedule": []}
```

- [ ] **Step 2: Run to verify they fail**

Run: `just test`
Expected: FAIL, `renovate_sweep` cannot be imported.

- [ ] **Step 3: Create `plugin.json` and the script with the three functions**

`plugin.json`: name `renovate-sweep`, version `0.1.0`, author as in the `worktree` plugin, description "Sweep Renovate pull requests across your GitHub repos: one table of open PRs, CI status, and pending approvals, then triage, verify from a clean install, fix breakages, and merge only the PRs you name."

Classification rules, checked in this order: title contains `[SECURITY]`; branch is `renovate/lock-file-maintenance`; branch is `renovate/non-major`; branch matches `renovate/major-*` or ends in `-<digits>.x` where the digits are not `0`. A check entry's name is `name` or `context`; its result is `conclusion`, else `status`, else `state`. `SKIPPED` and `NEUTRAL` count as passing.

- [ ] **Step 4: Run to verify they pass**

Run: `just test && just typecheck`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add plugins/renovate-sweep tests/renovate_sweep justfile ty.toml` and commit as "renovate-sweep: scaffold the plugin and classify PRs, checks, and dashboard items".

---

### Task 2: Workflow triggers and local checkouts

**Files:**
- Modify: `plugins/renovate-sweep/scripts/renovate_sweep.py`
- Create: `tests/renovate_sweep/test_workflows.py`

**Interfaces:**
- Produces:
  - `push_only_workflows(workflows: dict[str, str], default_branch: str) -> list[str]`: maps workflow file name to YAML text; returns the file names, sorted, that run on a push to `default_branch` and do not run on `pull_request`
  - `normalize_remote(url: str) -> str | None`: `"owner/name"` in lower case, or `None` for a non-GitHub URL
  - `find_checkouts(search_dir: Path) -> dict[str, Path]`: maps `"owner/name"` to the path of each immediate subdirectory that is a git repo with a GitHub `origin`

- [ ] **Step 1: Write the failing tests**

```python
DEPLOY = "name: Deploy\non:\n  push:\n    branches: [main]\n"
CI = "on:\n  push:\n    branches: [main]\n  pull_request:\n"
RELEASE = "on:\n  push:\n    tags: ['v*']\n"
BARE = "on: push\n"
LIST = "on: [push, pull_request]\n"
OTHER_BRANCH = "on:\n  push:\n    branches: [release]\n"

def test_push_only_workflows():
    files = {"deploy.yml": DEPLOY, "ci.yml": CI, "release.yml": RELEASE,
             "bare.yml": BARE, "list.yml": LIST, "other.yml": OTHER_BRANCH, "broken.yml": ": : :"}
    assert push_only_workflows(files, "main") == ["bare.yml", "deploy.yml"]

def test_normalize_remote():
    assert normalize_remote("git@github.com:TedNaleid/Quoth.git") == "tednaleid/quoth"
    assert normalize_remote("https://github.com/tednaleid/quoth") == "tednaleid/quoth"
    assert normalize_remote("https://github.com/tednaleid/quoth.git") == "tednaleid/quoth"
    assert normalize_remote("git@gitlab.com:x/y.git") is None

def test_find_checkouts(tmp_path):
    # create tmp_path/a as a git repo with origin git@github.com:o/a.git,
    # tmp_path/b as a plain directory, tmp_path/c as a git repo with no origin
    assert find_checkouts(tmp_path) == {"o/a": tmp_path / "a"}
```

- [ ] **Step 2: Run to verify they fail**

Run: `just test`
Expected: FAIL, names not defined.

- [ ] **Step 3: Implement the three functions**

`push_only_workflows`: parse with `yaml.safe_load`; read triggers from key `"on"` or, when absent, key `True`. Triggers may be a string, a list, or a mapping. A `push` mapping with `tags` and no `branches` does not count. A `push` mapping with `branches` counts only when `default_branch` is listed (exact match or `fnmatch`). A file that fails to parse is skipped.

`find_checkouts`: read each subdirectory's origin with `git -C <dir> remote get-url origin`; no recursion.

- [ ] **Step 4: Run to verify they pass**

Run: `just test && just typecheck`
Expected: PASS.

- [ ] **Step 5: Commit**

Commit as "renovate-sweep: detect default-branch-only workflows and local checkouts".

---

### Task 3: Gather, assemble, and print the report

**Files:**
- Modify: `plugins/renovate-sweep/scripts/renovate_sweep.py`
- Create: `tests/renovate_sweep/test_report.py`, `plugins/renovate-sweep/README.md`

**Interfaces:**
- Consumes: everything from Tasks 1 and 2.
- Produces:
  - `gh_json(*args: str) -> Any`: runs `gh` with the arguments, returns parsed JSON, raises `GhError(message)` on a non-zero exit
  - `build_repo_report(repo: str, default_branch: str, raw: dict, checkout: Path | None) -> dict`: pure; `raw` has keys `prs`, `issues`, `default_runs`, `workflows`; each PR dict carries a gathered `behind_by` count
  - `sweep(repos: list[str] | None, search_dir: Path) -> list[dict]`: gathers with `gh`, one report per repo; a repo whose gathering raises `GhError` yields `{"repo": repo, "error": message}`
  - `render_table(reports: list[dict]) -> str`
  - CLI: `renovate_sweep.py [--repo owner/name ...] [--json] [--dir PATH]`; `--dir` defaults to the parent of the current git repo's root, or the current directory outside a repo

Report shape, per repo:

```python
{
  "repo": "tednaleid/quoth",
  "checkout": "/path/to/quoth",        # or None
  "default_branch": "main",
  "default_ci": "pass",                # pass, fail, pending, none
  "push_only_workflows": ["deploy.yml"],
  "prs": [{"number": 6, "title": "...", "kind": "lock-file", "files": ["bun.lock"],
           "mergeable": "MERGEABLE", "up_to_date": False,
           "checks": {"state": "fail", "failed": ["check"]}}],
  "pending_approval": ["..."],
  "awaiting_schedule": ["..."],
  "config_errors": ["Action Required: Fix Renovate Configuration"],
  "note": "",                          # see below
}
```

- [ ] **Step 1: Write the failing tests**

```python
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
                         "checks": {"state": "fail", "failed": ["check"]}}]
    assert r["pending_approval"] == ["Update x to v2"]
    assert r["note"] == ""

def test_config_error_issue_is_reported():
    issue = {"title": "Action Required: Fix Renovate Configuration", "body": ""}
    r = build_repo_report("o/a", "main", raw(issues=[issue]), None)
    assert r["config_errors"] == ["Action Required: Fix Renovate Configuration"]

def test_default_ci_uses_latest_run_per_workflow():
    runs = [{"workflowName": "CI", "conclusion": "success", "createdAt": "2026-11-23T16:00:00Z"},
            {"workflowName": "CI", "conclusion": "failure", "createdAt": "2026-11-23T15:00:00Z"},
            {"workflowName": "Deploy", "conclusion": "failure", "createdAt": "2026-11-23T16:00:00Z"}]
    assert build_repo_report("o/a", "main", raw(default_runs=runs), None)["default_ci"] == "fail"

def test_sweep_continues_after_gh_error(monkeypatch):
    # monkeypatch the per-repo gather function to raise GhError("HTTP 403") for "o/bad"
    # and return raw() for "o/good"; call sweep(["o/bad", "o/good"], tmp dir)
    # assert reports[0] == {"repo": "o/bad", "error": "HTTP 403"} and reports[1]["repo"] == "o/good"
    ...

def test_render_table_mentions_every_repo_and_error():
    out = render_table([{"repo": "o/bad", "error": "HTTP 403"},
                        build_repo_report("o/good", "main", raw(), None)])
    assert "o/bad" in out and "HTTP 403" in out and "o/good" in out
```

Replace the `...` test body with real code following its comment; the gather function it patches is the one `sweep` calls per repo.

- [ ] **Step 2: Run to verify they fail**

Run: `just test`
Expected: FAIL, names not defined.

- [ ] **Step 3: Implement gathering, assembly, rendering, and the CLI**

- Repo discovery when `--repo` is absent: `gh repo list --source --no-archived --limit 300 --json nameWithOwner,defaultBranchRef`, then keep repos whose root tree (`gh api repos/{repo}/git/trees/{branch}`) contains `renovate.json`, `renovate.json5`, `.renovaterc`, or `.renovaterc.json`, or whose `.github` tree contains `renovate.json`. Fetch trees concurrently with `ThreadPoolExecutor`.
- Per repo: open PRs by `app/renovate` (`gh pr list --json number,title,headRefName,files,mergeable,statusCheckRollup`), open issues created by `renovate[bot]`, the last 10 default-branch runs, and the text of each file under `.github/workflows`.
- For each PR, `behind_by` comes from `gh api repos/{repo}/compare/{default_branch}...{headRefName}`. `up_to_date` is `behind_by == 0`.
- `note` is the Silent mode hint when there are no PRs, no dashboard issue, and no config error: "No Renovate activity. Check that Silent mode is off in the Mend portal."
- `render_table`: one block per repo, repo name first, then one line per PR (`#number kind checks-state title`), then counts of pending approvals and awaiting schedule, default-branch CI, and push-only workflows. Layout is the builder's choice.

- [ ] **Step 4: Run to verify they pass, then run it for real**

Run: `just test && just typecheck`
Expected: PASS.

Run: `plugins/renovate-sweep/scripts/renovate_sweep.py --repo tednaleid/quoth --repo tednaleid/limn`
Expected: a block for each repo; `limn` lists its Pages deploy workflow under push-only workflows.

- [ ] **Step 5: Write `README.md`**

What the plugin does, the script's flags, and that the script is read-only.

- [ ] **Step 6: Commit**

Commit as "renovate-sweep: gather Renovate state across repos and print the report".

---

### Task 4: The skill and its references

**Files:**
- Create: `plugins/renovate-sweep/skills/renovate-sweep/SKILL.md`, `references/gotchas.md`, `references/setup.md`
- Modify: `.claude-plugin/marketplace.json` (through `just sync`)

**Interfaces:**
- Consumes: the CLI from Task 3, run as `"${CLAUDE_PLUGIN_ROOT}/scripts/renovate_sweep.py" --json`.

- [ ] **Step 1: Write `SKILL.md`**

Frontmatter: `name: renovate-sweep`; description that triggers on "check Renovate", "handle the Renovate PRs", "dependency update PRs", and `/renovate-sweep`; `allowed-tools` covering the script, `gh`, `git`, `just`, and `Read`.

Body: the seven steps from the spec's "Skill procedure" section, each with its reason. These rules must appear, with the reason given in the spec or below:

- Verify in a throwaway git worktree from a clean install. A reused `node_modules` once made a failing change look green.
- A PR's green CI does not cover workflows listed under `push_only_workflows`; run their build recipes locally.
- Where a fix goes: works with old and new dependencies, default branch; needs the new dependencies, Renovate branch after merging the default branch into it.
- Never push a fix or merge without the user naming it in this session.
- Merge one PR at a time and wait for default-branch CI before the next.
- A PR with `up_to_date` false whose diff no longer makes sense is stale; leave it for Renovate to rebuild or close.

- [ ] **Step 2: Write `references/gotchas.md`**

One short section each, stating the behavior and what to do: Mend Silent mode; schedule windows versus Mend's job cadence; security PRs skip the schedule; superseded PRs are closed by Renovate; Renovate stops maintaining a branch someone else pushed to; a lock file refresh by a newer bun moves `bun.lock` to the isolated install layout, which exposes undeclared dependencies, and `linker = "hoisted"` in `bunfig.toml` restores the old layout; 0.x minor bumps are classed as non-major; release-age settings and which paths they cover.

- [ ] **Step 3: Write `references/setup.md`**

The `renovate.json` template (copy from `tednaleid/sumpig`, which has the schedule, the 0.x rule, and no semantic commit settings), the Go variant (`postUpdateOptions: ["gomodTidy"]`, no `lockFileMaintenance`, no 0.x rule), the Mend portal toggles (Silent mode off, Automated PRs on, Require config file on, Create onboarding PRs off), and the release-age setting per package manager: bun `minimumReleaseAge = 604800` in `bunfig.toml`, uv `exclude-newer = "7 days"` under `[tool.uv]`, Cargo `global-min-publish-age = "7 days"` under `[registry]` in `.cargo/config.toml` (needs Cargo 1.100.0 or later).

- [ ] **Step 4: Verify**

Run: `just sync && just check && just test && just typecheck`
Expected: PASS, and `marketplace.json` lists `renovate-sweep`.

Run: `wc -l plugins/renovate-sweep/skills/renovate-sweep/SKILL.md`
Expected: under 500.

- [ ] **Step 5: Commit**

Commit as "renovate-sweep: add the skill and its references".
