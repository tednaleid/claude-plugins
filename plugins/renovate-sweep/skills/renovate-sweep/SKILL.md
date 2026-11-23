---
name: renovate-sweep
description: Sweep Renovate pull requests across the user's GitHub repos and work through them. Use when the user says "check Renovate", "handle the Renovate PRs", asks what dependency update PRs are open, wants a digest of Renovate activity, asks to merge or fix a Renovate PR, or uses /renovate-sweep. Also use when adding Renovate to a repo or when Renovate looks idle. Reports every repo in one table, verifies each PR from a clean install, fixes what an update broke, and merges only the PRs the user names.
allowed-tools: Bash(*renovate_sweep.py *), Bash(gh pr list *), Bash(gh pr view *), Bash(gh pr checks *), Bash(gh pr diff *), Bash(gh run list *), Bash(gh run view *), Bash(gh issue view *), Bash(git fetch *), Bash(git worktree *), Bash(git log *), Bash(git diff *), Bash(git status *), Bash(just *), Read
---

# Renovate sweep

Renovate opens the dependency PRs. This skill does what is left: say what is
open across every repo, work out which PRs are safe, fix the ones an update
broke, and merge the ones the user names.

The costly mistake here is a wrong "safe to merge". Finding the PRs is easy;
every failure this procedure guards against came from trusting a result that
was not what it looked like. When a step below seems slow, that is the reason
it is there.

For Renovate or Mend behavior that looks wrong (no PRs at all, a PR that will
not update, a schedule that did not fire), read `references/gotchas.md`. To
add Renovate to a repo, read `references/setup.md`.

## 1. Sweep

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/renovate_sweep.py" --json
```

Add `--repo owner/name` (repeatable) when the user asked about specific repos.
The script only reads. Show the user the picture before doing anything else:
one row per open PR with its repo, kind, CI state, and whether it is behind
the default branch, then the counts of items pending approval.

Read these fields with care:

- `error` on a repo: `gh` could not read it. Report it and carry on with the rest.
- `note`: a repo with a config and no Renovate activity at all. This is almost
  always Mend's Silent mode; see the gotchas.
- `config_errors`: Renovate rejected the repo's config. Nothing else will
  happen in that repo until it is fixed, so raise it first.
- `default_ci` of `fail`: the default branch is already broken. Fix or flag
  that before judging any PR against it, since every PR inherits the failure.
- `push_only_workflows`: workflows a PR's checks never ran. See step 3.
- `edited` on a PR: someone other than Renovate pushed to its branch, so
  Renovate will never rebase or close it. See step 2.

Merging, pushing, and editing issues are left out of this skill's allowed
tools on purpose, so each one still asks the user.

## 2. Triage

Decide what each PR needs before spending time verifying it.

- **Stale or superseded.** A PR with `up_to_date` false may have been built
  from an old base. If its diff re-does something the default branch already
  has (an older version than the one now on the default branch, or a lockfile
  format the default branch already moved past), leave it. Renovate rebuilds
  or closes these on its next run, and merging one can undo newer work.
- **Edited.** A PR with `edited` true is the exception: Renovate will not
  touch it again, so waiting does nothing. Tell the user, and offer the two
  ways out: bring the branch up to date by hand and merge it, or have Renovate
  discard the extra commits and start over, by ticking that PR's box under
  "PR Edited (Blocked)" on the dashboard or deleting the branch. Both are the
  user's call.
- **Security PRs.** These skip Renovate's schedule and may skip its release-age
  rule. Check what the advisory affects and whether the repo uses that code
  path, and say so. That tells the user whether a release is urgent.
- **Beyond a patch bump.** Read the changelog or release notes between the old
  and new version and look for breaking changes that touch something the repo
  uses. Renovate's PR body links them.
- **0.x minor bumps.** Treat as breaking. Under semver a 0.x minor can change
  the API, and Renovate still files it as non-major.
- **Lock file maintenance.** Look at what was added, not only what was bumped.
  A refresh can pull new packages into what the project ships, or change the
  lockfile's format and with it how dependencies are laid out on disk.

## 3. Verify

CI on the PR is necessary and not sufficient. Verify locally every PR you are
going to recommend merging, with one exception: a PR that only bumps patch
versions, has green CI, and sits in a repo with no `push_only_workflows` can
rest on CI. Lock file maintenance and grouped non-major PRs are never that
exception; they change the most and are the ones that break installs. Also
verify locally whenever CI is failing, to find out why.

Work in a throwaway git worktree of the PR branch, never in the user's
checkout, and install from scratch:

```bash
git -C <checkout> fetch -q
git -C <checkout> worktree add --detach <scratch-dir> origin/<pr-branch>
```

Then, in the worktree:

1. Install dependencies the way the repo's CI does, with the lockfile frozen.
2. Run the repo's `just check`.
3. Run any extra verification the repo's `CLAUDE.md` names for dependency or
   integration changes, such as a smoke test.
4. For each workflow in `push_only_workflows`, read it and run the build
   recipe it runs. A deploy or release workflow that only runs on the default
   branch fails after the merge, where the PR's green checks cannot warn you.
   The script finds these by their triggers. It cannot see a workflow that
   runs on pull requests but gates a deploy job with a condition such as
   `if: github.event_name == 'push'`, so skim the workflows for those too.

Why a fresh worktree: an install directory reused across branches keeps
packages the current lockfile no longer provides. A change verified there can
pass locally and fail in CI. If you must reuse a directory, delete every
dependency directory first and confirm the delete happened; a shell glob that
matches nothing can abort the whole command without removing anything.

Remove the worktree when done.

If the repo has no local checkout (`checkout` is null), say the PR could not
be verified locally and rely on CI plus the changelog. Do not clone repos
unasked.

## 4. Fix

When verification fails, find the cause before changing anything. Reproduce
the failure from a clean install, read the error, and identify which update
caused it. A dependency update usually breaks things in one of three ways: a
changed API, a type definition that got stricter or appeared for the first
time, or a dependency the code used without declaring it.

Where the fix goes depends on whether it works with the old dependencies too:

- **Works with both old and new:** it belongs on the default branch. Renovate
  then rebases its own PR and the PR goes green without anyone touching its
  branch. Prove "works with both" by running the check from a clean install on
  the default branch and again on the PR branch. Prepare the commit in a
  worktree of the default branch, not in the user's checkout.
- **Only works with the new dependencies:** it has to land with them. In a
  worktree, merge the default branch into the Renovate branch, add the fix
  there, and verify from a clean install. Renovate stops maintaining a branch
  once someone else pushes to it, so this route only makes sense when the PR
  will be merged right after.

Either way, stop before pushing. Show the user the diff and the verification
result, and push only once they say to.

Prefer the smallest change that restores the old behavior over adapting many
call sites, when both are sound. Say which you chose and why.

## 5. Report

One row per PR:

| Column | Content |
|---|---|
| PR | repo and number, linked |
| Change | what it updates, in a few words, with anything new it pulls in |
| Verified | CI state, plus what was run locally and its result |
| Recommendation | merge, needs a look, wait, or close |

Follow the table with anything the user should know before deciding: a
breaking change that was checked and found harmless, a new package entering
what the project ships, a workflow that could not be exercised locally.

State plainly what was not verified. "CI passes; not run locally" is a
different claim from "verified".

## 6. Merge

Merge only the PRs the user names in this session. A go-ahead for one PR, or
an earlier session's approval, does not cover another.

For each named PR, one at a time:

1. Confirm its checks still pass and it is mergeable.
2. Squash merge: `gh pr merge <n> -R <repo> --squash`.
3. Wait for the default branch's CI, including the push-only workflows, to
   finish on the merge commit.
4. If it fails, stop and merge nothing else. Tell the user what failed and
   propose a fix or a revert. Both are pushes to the default branch, so wait
   for the user to choose before doing either.

One at a time matters because two lock file changes merged together make it
unclear which one broke the default branch, and the second PR was verified
against a base that no longer exists.

After a merge in a repo, the remaining Renovate PRs there are behind. Wait for
Renovate to rebase them, or re-verify, before merging the next.

## 7. Close out

Bring each local checkout that had a merge up to date with a fast-forward
pull, so the user's copy matches the default branch. Skip a checkout that has
uncommitted changes or is on another branch, and say so. Then report what is still open and why: waiting on Renovate
to rebuild, waiting on the user's decision, or blocked.

## What this skill does not do

- Merge or push without being told which PR.
- Edit `renovate.json` during a sweep. If the sweep shows the config needs to
  change, propose the change and let the user decide.
- Tick Dependency Dashboard boxes unasked. Ticking one makes Renovate open a
  PR; do it when the user asks for a specific pending update.
