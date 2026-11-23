# renovate-sweep

One report of what Renovate wants across your GitHub repos, and a skill that
works through it: triage each PR, verify it from a clean install, fix what a
dependency update broke, and merge only the PRs you name.

## Install

```
claude plugin install renovate-sweep@tednaleid
```

## Use

Say "check Renovate" or "handle the Renovate PRs" in any repo, or run
`/renovate-sweep`. The skill never merges or pushes without being told which
PR in that session.

## The sweep script

`scripts/renovate_sweep.py` is a `uv` single-file script. It only reads; it
never merges, pushes, or edits an issue. It needs `gh`, authenticated.

```
renovate_sweep.py                      # every repo of yours with a Renovate config
renovate_sweep.py --repo owner/name    # limit to one repo (repeatable)
renovate_sweep.py --json               # JSON for the skill, instead of the table
renovate_sweep.py --dir ~/code         # where to look for local checkouts
```

For each repo it reports:

- open Renovate PRs: kind (security, lock-file, non-major, major), CI state,
  and whether the branch is behind the default branch
- Dependency Dashboard items pending approval or awaiting schedule
- open Renovate config error issues
- CI state on the default branch
- workflows that run on a merge to the default branch but not on pull
  requests, which a PR's green checks do not cover
- the local checkout, found among sibling directories of the current repo

A repo with a Renovate config and no activity at all gets a note to check
Mend's Silent mode.
