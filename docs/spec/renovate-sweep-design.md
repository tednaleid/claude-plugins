# renovate-sweep design

## Intent

Ted runs Renovate (Mend-hosted) on several personal repos. Each week it opens
a handful of PRs per repo. Handling the first round by hand across five repos
took many repeated `gh` queries, and the mistakes were in verification, not in
finding the PRs. `renovate-sweep` is one command, run about weekly from any
repo, that answers "what does Renovate want across my repos, what is safe, and
what needs me?" and then does the legwork: verify, fix breakages, and merge
only the PRs Ted names.

## Goals

- One table covering every repo: open Renovate PRs with CI status, pending
  dashboard approvals, config error issues, and CI state on the default branch.
- A recommendation per PR (merge, needs a look, close, wait) backed by a local
  verification run.
- Fix breakages a dependency update causes, in the right place.
- Merge on request, one PR at a time, confirming the default branch stays green.

## Non-goals

- Unattended merging. Every merge needs Ted to name the PR in that session.
- Scheduled or background runs.
- Replacing Renovate's own job: finding updates, opening PRs, rebasing.
- Editing `renovate.json` as part of a sweep. Config changes are a separate ask.

## Anti-goals

- A green report built on a reused `node_modules` or a stale branch. A wrong
  "safe to merge" is worse than no report.
- Email or notification noise. The sweep table is the digest.

## Approaches

1. **Skill plus a sweep script (chosen).** A `uv` Python script gathers state
   through `gh` and prints it; `SKILL.md` holds the judgment steps. Gathering
   is mechanical and was repeated about fifteen times by hand, so it belongs in
   code. Verifying and fixing need judgment, so they stay in the skill.
2. **Prompt-only skill.** Fewer files, but the model re-derives the `gh` and
   `jq` queries on every run, which is slow and inconsistent.
3. **Full CLI that also verifies and fixes.** Overbuilt. What to run, where a
   fix belongs, and whether a changelog matters differ per repo and per PR.

## Design

Plugin `plugins/renovate-sweep/`, following the `worktree` plugin's layout:

```
plugins/renovate-sweep/
  .claude-plugin/plugin.json
  README.md
  scripts/renovate_sweep.py
  skills/renovate-sweep/SKILL.md
  skills/renovate-sweep/references/gotchas.md
  skills/renovate-sweep/references/setup.md
```

### Sweep script

`renovate_sweep.py`, a `uv` script shelling out to `gh`. Its one dependency
is PyYAML, for reading workflow triggers.

- **Repo discovery:** the authenticated user's non-archived, non-fork repos
  that have a Renovate config file at the root (`renovate.json`,
  `renovate.json5`, `.renovaterc`, `.renovaterc.json`, `.github/renovate.json`).
  `--repo owner/name` (repeatable) limits the sweep.
- **Per repo it reports:**
  - open PRs authored by `renovate[bot]`: number, title, kind (lock file
    maintenance, non-major group, major, security), changed files, mergeable
    state, whether the branch contains the default branch head, and CI checks
    excluding `renovate/stability-days`
  - the Dependency Dashboard issue: items pending approval and awaiting schedule
  - any open Renovate config error issue
  - the latest CI conclusion on the default branch
  - workflows that trigger on push to the default branch but not on
    `pull_request`, since a PR's green CI says nothing about them
  - the local checkout path, if one exists
- **Local checkouts:** sibling directories of the current repo whose `origin`
  remote matches. Repos with no checkout are still reported, marked as not
  verifiable locally.
- **Output:** a readable table by default, `--json` for the skill to consume.
- **Tests:** unit tests for the parsing and classification functions, fed with
  recorded `gh` JSON. No network in tests.

### Skill procedure

1. **Sweep.** Run the script and show the table.
2. **Triage.** For each open PR:
   - skip stale or superseded PRs and say why (branch built from an old base,
     or the default branch already has newer versions)
   - for anything beyond a patch bump, read the changelog between versions and
     flag breaking changes that touch code the repo uses
   - treat 0.x minor bumps as breaking
3. **Verify.** In a throwaway git worktree of the PR branch, from a clean
   install: run the repo's `just check`, plus any extra verification its
   `CLAUDE.md` names (for example a smoke test). Run the build recipes used by
   workflows that only run on the default branch.
4. **Fix.** When verification fails, find the cause before changing anything.
   - a fix that works with both the old and new dependencies goes on the
     default branch, so Renovate rebases its own PR
   - a fix that only works with the new dependencies goes on the Renovate
     branch, after merging the default branch into it
   - no fix is pushed without Ted's go-ahead
5. **Report.** One row per PR: what it changes, verification result,
   recommendation, and anything Ted should know before merging.
6. **Merge.** Only the PRs Ted names. One at a time, squash merge, then wait
   for default-branch CI before the next. If it fails, stop and fix or revert.
7. **Close out.** Pull the local checkouts and report what is still open.

### References

- `gotchas.md`: Mend Silent mode; schedule windows versus Mend's job cadence;
  security PRs skip the schedule; superseded PRs close themselves; Renovate
  stops maintaining a branch someone else pushed to; bun's lockfile and install
  layout change; release-age settings do not cover every path.
- `setup.md`: adding Renovate to another repo. The `renovate.json` template,
  the Mend portal toggles, and the release-age setting for bun, uv, and Cargo.

## Left to the builder

- Exact table layout and JSON field names.
- How PR kind is classified (title and branch name patterns).
- Wording of `SKILL.md`, within the repo's conventions: under 500 lines, heavy
  content in `references/`, reasoning explained instead of rote rules.
