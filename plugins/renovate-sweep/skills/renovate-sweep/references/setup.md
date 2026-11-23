# Adding Renovate to a repo

Renovate is worth adding when the repo has a dependency manifest with a
lockfile and CI that runs on pull requests. Without CI nothing tests the
bot's PRs, and merging them is guesswork.

Three parts: the config file, the Mend portal setting, and the release-age
setting in the package manager.

## 1. `renovate.json`

At the repo root:

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": [
    "config:recommended",
    ":dependencyDashboard"
  ],
  "labels": ["dependencies"],
  "minimumReleaseAge": "7 days",
  "internalChecksFilter": "strict",
  "semanticCommits": "disabled",
  "schedule": ["* * * * 0,1,6"],
  "lockFileMaintenance": {
    "enabled": true,
    "schedule": ["* * * * 0,1,6"]
  },
  "packageRules": [
    {
      "description": "Group all in-range minor/patch updates into one PR; CI gates it.",
      "matchUpdateTypes": ["minor", "patch", "pin", "digest"],
      "groupName": "non-major dependencies",
      "groupSlug": "non-major"
    },
    {
      "description": "Hold majors for focused, one-at-a-time review via the dependency dashboard.",
      "matchUpdateTypes": ["major"],
      "dependencyDashboardApproval": true
    },
    {
      "description": "0.x minor bumps can be breaking; hold them for approval like majors.",
      "matchUpdateTypes": ["minor"],
      "matchCurrentVersion": "/^0\\./",
      "groupName": null,
      "dependencyDashboardApproval": true
    }
  ]
}
```

What each choice is for:

- **`minimumReleaseAge` with `internalChecksFilter: "strict"`:** Renovate does
  not propose a version until it has been public for a week. Most malicious
  releases are found and pulled within days.
- **`schedule`:** Saturday through Monday, UTC. Wide on purpose; see the
  gotchas on schedule windows.
- **Grouped non-major PR:** one PR a week to review instead of one per package.
- **Majors and 0.x minors behind approval:** these need a changelog read, so
  they wait on the Dependency Dashboard until the user ticks one.
- **`semanticCommits`:** `"disabled"` gives plain titles. For a repo that uses
  conventional commits, set `"enabled"` and a `semanticCommitType`.

### Go repos

Go has no separate lock refresh, and its `golang.org/x` modules stay at 0.x.
Drop the `lockFileMaintenance` block and the 0.x rule, and add:

```json
"postUpdateOptions": ["gomodTidy"]
```

## 2. Mend portal

The config does nothing until the hosted app is allowed to act on the repo.
The user does this; it needs their login.

1. The app must be installed for the account with access to the repo:
   `https://github.com/settings/installations`, or install from
   `https://github.com/apps/renovate`.
2. At `https://developer.mend.io/github/<owner>/<repo>`, open Settings, then
   Dependencies, and set:
   - Silent mode: off
   - Automated PRs: on
   - Require config file: on
   - Create onboarding PRs: off
3. Saving runs a job. The Dependency Dashboard issue should appear within
   minutes. If a "config error" issue appears instead, the config is invalid.

## 3. Release age in the package manager

Renovate's release-age rule does not cover lock file maintenance or installs
run by hand. Setting it in the package manager covers both.

| Package manager | File | Setting |
|---|---|---|
| bun | `bunfig.toml` | `minimumReleaseAge = 604800` under `[install]` (seconds) |
| uv | `pyproject.toml` | `exclude-newer = "7 days"` under `[tool.uv]`, then run `uv lock` |
| Cargo | `.cargo/config.toml` | `global-min-publish-age = "7 days"` under `[registry]` |

Notes:

- **bun:** older versions accept only a number of seconds for this key.
- **uv:** the lockfile records the rule as a span, so re-locking does not
  churn. `exclude-newer-package` exempts a single package.
- **Cargo:** needs Cargo 1.100.0 or later. Older versions ignore the key
  without warning, so check the toolchain the repo pins in
  `rust-toolchain.toml`.
- **Go:** nothing to set. There is no lock refresh, and Go picks the minimum
  version each module requires.

Verify each setting once in a scratch project before trusting it: set a very
long age and confirm the resolver picks an older version or refuses.

## 4. First run

Expect the first round to be larger and noisier than a normal week, since it
carries the whole backlog. Run the sweep, handle the non-major and lock file
PRs first, and take majors one at a time afterward.
