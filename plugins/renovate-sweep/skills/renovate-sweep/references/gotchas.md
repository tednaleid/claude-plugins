# Renovate and Mend gotchas

Behaviors that look like bugs and are not, each with what to do. These were
all met in practice with the Mend-hosted Renovate GitHub App.

## A repo has a config and Renovate does nothing

**Behavior:** no Dependency Dashboard issue, no PRs, no `renovate/*` branches,
yet the app is installed and jobs show as DONE in the Mend portal.

**Cause:** installing the app on "All repositories" leaves each repo in
Silent mode. Renovate scans and logs but creates nothing on GitHub.

**Fix:** in the Mend portal (`https://developer.mend.io/github/<owner>/<repo>`),
open Settings, then Dependencies. Turn Silent mode off, Automated PRs on,
Require config file on, and leave Create onboarding PRs off. Saving triggers a
job, which creates the dashboard issue. Only the user can do this; the portal
needs their login.

## The schedule passed and no PRs opened

**Behavior:** items sit under "Awaiting Schedule" on the dashboard after the
scheduled window has gone by.

**Cause:** Renovate can only act when Mend runs a job for the repo, and Mend
does not run one for every repo every few hours. A window of a few hours is
missed most weeks.

**Fix:** use a window of days, for example `"schedule": ["* * * * 0,1,6"]`
(Saturday through Monday, UTC). To open the waiting PRs now, tick "Create all
awaiting schedule PRs at once" on the dashboard issue, when the user asks.

Schedules are in UTC unless the config sets `timezone`.

## A security PR opened outside the schedule

**Behavior:** a PR titled `... [SECURITY]` appears at any time.

**Cause:** Renovate treats fixes for known vulnerabilities as urgent. They
skip the schedule and the grouping rules, and may skip the release-age rule.

**What to do:** check what the advisory affects and whether the repo uses that
code. Check the new version's publish date yourself if the release-age rule
matters to the user.

## A PR closed itself

**Behavior:** an open Renovate PR is closed with "- autoclosed" in its title.

**Cause:** the default branch already has that version or a newer one, often
because another PR pulled it in as a transitive update.

**What to do:** nothing. Do not merge a superseded PR; check whether a PR is
superseded before verifying it.

## A new PR appears right after merging the previous one

**Behavior:** a lock file maintenance PR is merged and another opens minutes
later, sometimes with a diff that seems to redo the first.

**Cause:** Renovate built the new branch from the default branch as it was
before the merge. The sweep reports it as behind the default branch.

**What to do:** leave it. The next Renovate run rebuilds it against the
current default branch, usually down to a small diff or nothing.

## Renovate stopped updating a PR

**Behavior:** a PR no longer rebases when the default branch moves.

**Cause:** someone other than Renovate pushed a commit to its branch. Renovate
then treats the branch as the user's.

**What to do:** only push to a Renovate branch when the PR is about to be
merged. For a fix that also works with the old dependencies, commit to the
default branch and let Renovate rebase.

**It can outlive the merge.** If the edited branch is not deleted when its PR
merges, Renovate reuses the branch for the next PR of the same kind, with the
extra commits still on it. That PR is then listed under "PR Edited (Blocked)"
on the dashboard and the sweep marks it `edited`. Delete the branch after
merging an edited PR, or tick the PR's box in that dashboard section so
Renovate discards the commits and starts over.

## 0.x updates arrive in the "non-major" group and break the build

**Behavior:** a grouped non-major PR fails with removed or renamed APIs.

**Cause:** Renovate classes a 0.x minor bump (0.20 to 0.21) as minor. Under
semver, 0.x minors may break.

**Fix:** a package rule that holds them for approval, placed after the
grouping rule so it wins:

```json
{
  "description": "0.x minor bumps can be breaking; hold them for approval like majors.",
  "matchUpdateTypes": ["minor"],
  "matchCurrentVersion": "/^0\\./",
  "groupName": null,
  "dependencyDashboardApproval": true
}
```

Leave this out of Go repos. `golang.org/x/...` modules stay at 0.x and their
minor bumps are routine.

Lock file maintenance is not covered by this rule: when a version range
already allows the newer 0.x release, the lock refresh takes it.

## A lock file refresh changes how bun installs packages

**Behavior:** after a lock file maintenance PR, typecheck cannot find a type
package, or a build script reports a command such as `vite` as not found.

**Cause:** Mend runs the latest bun. A lockfile it regenerates is written as
`lockfileVersion 2` with `configVersion 1`, which switches bun to its isolated
install layout. A package then only sees dependencies it declares. Code that
relied on a package being hoisted to the root `node_modules` stops working.

**Fix, one of:**

- Declare the missing dependency in the package that uses it. Right when
  there is one or two.
- Pin the old layout in `bunfig.toml` with `linker = "hoisted"` under
  `[install]`. Right when a build tool resolves packages it does not declare
  itself, and declaring them one at a time keeps finding another.

Also keep the local bun current. An older bun rewrites the lockfile back to
the old format on every install.

## The release-age rule does not cover everything

**Behavior:** `minimumReleaseAge` is set, and a version published yesterday
still arrives.

**Cause:** Renovate applies the rule only to versions it picks for a PR. It
does not apply to lock file maintenance, where the package manager resolves
everything in range, or to installs run by hand.

**Fix:** set the age in the package manager too, so every resolution honors
it. See `setup.md` for the setting per package manager.

**How to confirm it works:** in a lock file maintenance PR, look for a package
whose newest release is under the age limit. The PR should have picked an
older version.

## The dashboard and commit prefixes

`config:recommended` sets its own semantic commit type for package updates,
which overrides a top-level `semanticCommitType`. Titles may read `chore:`
where the config asked for something else. It is cosmetic.
