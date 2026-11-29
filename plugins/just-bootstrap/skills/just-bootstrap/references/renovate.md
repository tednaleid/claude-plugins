# Renovate

Renovate opens pull requests that update a repo's dependencies and the
versions of the GitHub Actions its workflows use. The hosted app (Mend) is
free for public and private repositories.

Add it after the CI workflow exists. Renovate's PRs are only as trustworthy
as the checks that run on them, and a repo with no CI on pull requests has
none.

## Audit

| State | Evidence |
|---|---|
| Present | A config file, and a "Dependency Dashboard" issue in the repo |
| Partial | A config file and no dashboard issue |
| Missing | No config file |

Config files to look for: `renovate.json`, `renovate.json5`,
`.github/renovate.json`, `.renovaterc`.

A config with no dashboard issue means the hosted app is not acting on the
repo. Either it is not installed for the account, or the repo is in Silent
mode, which is where installing the app on "All repositories" leaves each
repo. The config has also done nothing if it was never pushed to the default
branch.

If `.github/dependabot.yml` exists, the repo already has an update bot. Do
not add Renovate beside it; report what is there and let the user choose one.

## The config

The config template and the reasons for each choice live in the
`renovate-sweep` skill, in its `references/setup.md`. Invoke that skill for
adding Renovate to a repo and write the `renovate.json` it gives, with the
adjustments below. Keeping one copy of the template means the two skills
cannot drift apart.

If the skill is not installed, say so and offer the install command,
`claude plugin install renovate-sweep@tednaleid`. Do not write a config from
memory.

## Adjustments per language

The template assumes a package manager with a lockfile that Renovate can
refresh. Where that is not true, drop the `lockFileMaintenance` block, since
it has nothing to refresh.

| Language | Adjustment |
|---|---|
| TypeScript with Bun or npm, Rust | None. Also set the package manager's own release-age rule, as `setup.md` describes. |
| Go | Drop `lockFileMaintenance` and the 0.x rule; add `"postUpdateOptions": ["gomodTidy"]`. |
| Swift | Drop `lockFileMaintenance`. Renovate updates the version requirements in `Package.swift`, and updates `Package.resolved` only for dependencies that come from a package registry. One named by URL keeps its resolved version until someone runs `swift package update`. |
| Others | Look the build system up in Renovate's list of managers, `https://docs.renovatebot.com/modules/manager/`. With no manager, Renovate still maintains the GitHub Actions versions, which is reason enough to add it. Drop `lockFileMaintenance`. |

## GitHub Actions pinned to commits

A workflow that names an action by tag (`uses: owner/action@v2`) runs
whatever that tag points to on the day, so a compromised release of the
action runs with the job's secrets. Pinning to a commit removes that, and
Renovate keeps the pin current when it carries the version as a comment:

```yaml
- uses: taiki-e/install-action@073e1fd0bc889c9aee68dbaaa927cde1b5653a83 # v2.90.11
```

Renovate does not update a commit pin that has no version comment, since it
cannot tell which tag the commit belongs to.

To have Renovate pin every action itself, add the preset to `extends`:

```json
"extends": ["config:recommended", ":dependencyDashboard", "helpers:pinGitHubActionDigests"]
```

Recommend the preset for a release workflow that holds signing or publishing
secrets. The digest updates fall under the template's "non-major
dependencies" group and its seven-day release age, so they arrive as one PR
that CI has tested.

## What the user does

The portal needs the user's login, so these steps are theirs:

1. Push the config to the default branch.
2. Install the app for the account if it is not installed:
   `https://github.com/apps/renovate`.
3. At `https://developer.mend.io/github/{OWNER}/{REPO}`, under Settings and
   then Dependencies: Silent mode off, Automated PRs on, Require config file
   on, Create onboarding PRs off.

Saving the settings runs a job, and the Dependency Dashboard issue should
appear within minutes. An issue titled as a config error means Renovate
rejected the config.

From then on the `renovate-sweep` skill handles the PRs: what is open, which
are safe, and merging the ones the user names.
