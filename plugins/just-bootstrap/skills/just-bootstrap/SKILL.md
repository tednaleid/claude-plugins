---
name: just-bootstrap
description: Audit and set up CI, release, Justfile, and Homebrew infrastructure for any repo. Detects language (Rust, Zig, Swift, TypeScript/Bun) and project type (CLI, macOS app) automatically. Use this whenever the user mentions CI setup, release automation, homebrew tap, justfile recipes, bump/retag commands, pre-commit hooks, or wants to normalize build infrastructure across projects. Also use when the user asks about GitHub Actions workflows for building, testing, or releasing their project.
allowed-tools: Bash(gh release list *), Bash(gh api /repos/*/subscription)
---

# just-bootstrap

Audit a repo's build/release infrastructure and generate what's missing,
normalized to battle-tested patterns from production projects.

## Workflow

```
DETECT --> AUDIT --> CHECKLIST --> GENERATE --> VERIFY --> SUGGEST
```

Work through each step in order. Do not skip detection or audit.

## Step 1: Detection

Read the repo to determine language, project type, and existing conventions.
This drives all downstream decisions.

### Detection Signals

Check for these files at the repo root:

| File | Language | Build System |
|------|----------|-------------|
| `Cargo.toml` | Rust | Cargo |
| `build.zig.zon` | Zig | zig build |
| `project.yml` + `*.xcodeproj` | Swift | Xcode via XcodeGen |
| `Package.swift` | Swift | Swift Package Manager |
| `package.json` + `bun.lockb` | TypeScript | Bun |
| `package.json` + `package-lock.json` | TypeScript | npm |

### Project Type

Determine CLI vs macOS app -- this affects homebrew (formula vs cask) and
whether Apple code signing is relevant:

- **macOS app**: `project.yml` with app target, or `Info.plist` with `CFBundleIdentifier`
- **CLI**: everything else (Rust, Zig, TypeScript CLIs, libraries)

### Existing Conventions

Gather these before generating anything:

1. **Tag prefix**: run `git tag -l` and check existing tags. If tags use `v`
   prefix (e.g., `v1.2.3`), preserve that. If bare (e.g., `1.2.3`), preserve
   that. If no tags exist, default to `v` prefix.

2. **Version file locations**: varies by language.
   - Rust: `Cargo.toml` (`version = "x.y.z"`)
   - Zig: `build.zig.zon` (`version = "x.y.z"`) + `src/main.zig` (`const version = "x.y.z"`)
   - Swift macOS: `Resources/Info.plist` (`CFBundleShortVersionString`)
   - TypeScript/Bun: `package.json` (`version`), possibly multiple packages

3. **GitHub owner/repo**: extract from `git remote get-url origin`.

4. **Current version**: extract from the canonical version file.

Record all detection results before proceeding to the audit.

## Step 2: Audit

Check each concern and classify as present, partial, or missing.

### Concerns to Audit

**Justfile**: Does a `justfile` or `Justfile` exist? If yes, which of these
standard recipes are present: `check`, `test`, `lint`, `fmt`, `build`,
`install`, `clean`, `bump`, `retag`, `install-hooks`?

**CI workflow**: Does `.github/workflows/ci.yml` exist? Does it use `just check`
(or install just + call `just check`)? If CI runs individual commands (e.g.,
`cargo test` + `cargo clippy` separately instead of `just check`), classify as
**partial** -- individual commands can drift from the justfile's `check` recipe,
meaning local checks and CI checks diverge silently. Also flag as **partial**
if it uses `extractions/setup-just` (deprecated, see GitHub Actions Versions).
Check every `uses:` action in the workflow for outdated major versions --
flag any that are behind as needing upgrade. To check the latest version of
an action, run `gh release list --repo <owner>/<repo> --limit 1`.

**Release workflow**: Does `.github/workflows/release.yml` exist? Does it
build for multiple platforms? Does it create a GitHub release? Does it use
`--notes-from-tag` (or equivalent) for release notes? Does it update a
homebrew tap? Does it use `extractions/setup-just` (deprecated)? Check every
`uses:` action for outdated major versions using
`gh release list --repo <owner>/<repo> --limit 1`. Are there redundant
test/lint jobs that duplicate what CI already runs?

**Homebrew**: Does `scripts/setup-homebrew-tap.sh` exist? Is there a homebrew
tap update step in the release workflow? For CLIs, this means a formula. For
macOS apps, a cask.

**Repo watch subscription**: Is the owner subscribed to their own repo? Check
with `gh api /repos/<owner>/<repo>/subscription`. A 404 means no subscription
record exists, so issues and pull requests opened by other people generate no
notification and therefore no email. Owning a repo does not subscribe you to
it: GitHub sunset automatic watching of repositories and teams on 2025-05-23,
so every repo created after that date starts unwatched. Classify as **missing**
on a 404, **present** when `.subscribed` is true. If `.ignored` is true, leave
it alone and classify as present, since that is a deliberate opt-out.

**Renovate**: Is something keeping the dependencies and the GitHub Actions
versions current? Look for a Renovate config (`renovate.json`,
`renovate.json5`, `.github/renovate.json`, `.renovaterc`), then for the
Dependency Dashboard issue that shows the hosted app is acting on the repo:
`gh issue list -R <owner>/<repo> --state all --search "Dependency Dashboard in:title" --json number,title`.
Classify as **missing** with no config, **partial** with a config and no
dashboard issue (the app is not installed for the repo, or is in Silent
mode), **present** with both. A repo that has `.github/dependabot.yml`
already has an update bot: classify it as present and name Dependabot, since
two bots open duplicate PRs. Renovate needs a CI workflow that runs on pull
requests, because nothing else tests what it proposes.

**Bump recipe**: Does a bump recipe exist in the justfile? Does it create
annotated tags (not lightweight)? Does it generate release notes via
`claude -p` (with fallback)?

**Retag recipe**: Does a retag recipe exist? Does it preserve the existing
tag annotation before deleting and recreating?

**Pre-commit hook**: Does an `install-hooks` recipe exist in the justfile?
Does `.git/hooks/pre-commit` exist?

**Apple code signing** (macOS apps only): Run the keychain probes from
`references/apple-signing.md`. Report which signing prerequisites are
present and which are missing. This determines whether the seed script
is generated alongside the push script, or just the push script alone.

**CLAUDE.md**: Does the project's CLAUDE.md mention CI commands, testing
workflow (red/green), or `just check`?

### Classification

- **[x] Present**: fully matches the normalized pattern
- **[~] Partial**: exists but is missing key features (e.g., bump exists but
  uses lightweight tags, or release workflow exists but doesn't update homebrew)
- **[ ] Missing**: does not exist at all

## Step 3: Present Checklist

Display the audit results as a formatted checklist, then use `AskUserQuestion`
with `multiSelect: true` to let the user pick what to set up or upgrade.

**Example format:**

```
## Infrastructure Audit: {project} ({language} {type})

[x] Justfile         -- present (check, test, lint, fmt, build, install, clean, bump, retag)
[x] CI workflow       -- present (.github/workflows/ci.yml)
[~] Release workflow  -- PARTIAL (builds + releases, but no homebrew update)
[ ] Homebrew tap      -- MISSING
[~] Bump recipe       -- PARTIAL (uses lightweight tags, no Claude release notes)
[~] Retag recipe      -- PARTIAL (does not preserve tag annotations)
[ ] Pre-commit hook   -- MISSING
[~] Renovate          -- PARTIAL (renovate.json present, no Dependency Dashboard issue)
[x] CLAUDE.md         -- present (has CI/testing section)
```

For the AskUserQuestion, list each missing or partial item as a selectable
option. Include a "Set up all missing/partial items" option as the first
choice for convenience.

## Step 4: Generate

For each selected item, read the corresponding reference file from
`references/` and generate the appropriate files. Generate in dependency order:

1. **Justfile** (read `references/justfile.md`) -- other recipes depend on this
2. **CI workflow** (read `references/ci.md`) -- uses `just check`
3. **Release workflow** (read `references/release.md`) -- uses tag trigger
4. **Homebrew** (read `references/homebrew.md`) -- setup script + release integration
5. **Apple signing** (read `references/apple-signing.md`) -- macOS apps only
6. **Bump + retag** (read `references/bump.md`) -- creates tags that trigger release
7. **Pre-commit hook** (read `references/pre-commit.md`) -- runs `just check`
8. **Renovate** (read `references/renovate.md`) -- its PRs are tested by the CI workflow

### Generation Rules

When reading a reference file, find the section for the detected language and
adapt the template by filling in:
- `{OWNER}` -- GitHub username (e.g., `tednaleid`)
- `{REPO}` -- repository name (e.g., `veer`)
- `{BINARY_NAME}` -- the executable name (e.g., `veer`)
- `{DESC}` -- one-line project description (from README or ask user)
- `{TAG_PREFIX}` -- `v` or empty string, based on detection
- `{VERSION}` -- current version string

When modifying an existing justfile, preserve all existing recipes. Add new
recipes or replace partial ones. Match the indentation and style of the
existing file.

When modifying an existing release workflow, add the homebrew update steps
rather than rewriting the whole file. Preserve existing build matrix and
packaging steps if they work.

**Repo watch**: If the audit found no subscription record, subscribe the owner:

```
gh api --method PUT /repos/<owner>/<repo>/subscription \
  -F subscribed=true -F ignored=false
```

Verify with `gh api /repos/<owner>/<repo> --jq .subscribers_count`, which should
be at least 1. Never run this against a repo whose existing subscription has
`ignored: true`.

### GitHub Actions Versions

When generating or modifying workflows, use the latest major version of each
GitHub Action. Check the action's repository or marketplace page to confirm
the current version rather than assuming. Key actions to keep current:
- `actions/checkout`
- `actions/upload-artifact`
- `actions/download-artifact`
- `actions/cache`
- `taiki-e/install-action` (with `tool: just`)
- `softprops/action-gh-release` (if used)
- Language-specific setup actions (`dtolnay/rust-toolchain`, `mlugg/setup-zig`,
  `oven-sh/setup-bun`, etc.)

Old action versions cause real bugs (e.g., older checkout versions have issues
with annotated tag fetching) and GitHub periodically deprecates the Node.js
runtime they use. When auditing, flag any actions that are not on their latest
major version as needing upgrade.

**Deprecated: `extractions/setup-just`** -- This action depends on
`extractions/setup-crate`, which is pinned to Node.js 20. GitHub will force
Node 24 by default on June 2, 2026 and remove Node 20 entirely on
September 16, 2026 (see extractions/setup-crate#10). When auditing, flag any
use of `extractions/setup-just` (any version) and replace it with
`taiki-e/install-action@v2` with `tool: just`. This is a composite action
with no Node.js runtime dependency, so it is immune to this deprecation.

### Redundant Jobs in Release Workflows

If a release workflow contains a standalone test/lint job that duplicates what
the CI workflow already runs on push/PR, remove it. Release workflows should
focus on building, packaging, and publishing. Testing belongs in CI. If the
release workflow currently has a redundant test job, flag it in the audit as
part of the release workflow being partial, and remove it when generating.

### Bump and Retag Convention

Both `just bump` and `just retag` always accept a **bare version number**
(e.g., `just bump 1.2.3`), never with a tag prefix. The recipe adds the
prefix internally based on the project's convention. This is non-negotiable
and must be consistent across all languages.

### CLAUDE.md Updates

After generating infrastructure, check the project's CLAUDE.md. If it doesn't
already cover these, add a brief section:

```markdown
## Build and Test

- `just check` -- run all tests, linting, and type checking (used by CI)
- `just test` -- run tests only
- `just lint` -- run linter only
- `just clean` -- remove build artifacts and caches (use this, never bare rm -rf)
- `just bump` -- bump version, generate release notes, tag, and push
- `just retag` -- re-trigger release workflow for an existing version

Red/green testing: write a failing test before implementing, then make it pass.
All commits should pass `just check`.
```

Keep it brief. Don't duplicate what's already documented.

## Step 5: Verify

After generation, verify the changes work:

1. Run `just check` (if the justfile was modified or created)
2. If a new CI workflow was created, suggest: "Push a branch to verify the
   CI workflow runs successfully."
3. If homebrew was set up, remind the user to run the setup script and
   configure the HOMEBREW_TAP_TOKEN secret before the first release.
4. If Renovate was set up, remind the user that the config does nothing
   until it is pushed and the hosted app is allowed to act on the repo, and
   give them the portal link from `references/renovate.md`.

## Step 6: Suggest Optional Enhancements

After the main generation is complete, briefly suggest enhancements that make
sense for the detected project type. These are not generated -- just mentioned
as things the user might want to add later:

- **Coverage badges** -- useful for TypeScript/Bun projects with vitest or
  jest coverage. Uses a GitHub Gist + dynamic badge action.
- **Binary size checks** -- useful for Zig and Rust CLIs where small binary
  size is a goal. Adds a CI job that fails if the binary exceeds a threshold.
- **Benchmark CI runs** -- useful for projects with benchmark suites (cargo
  bench, zig build bench). Runs benchmarks on release tags and archives results.

Only suggest enhancements that are relevant. A TypeScript web app doesn't
need binary size checks. A Zig CLI without benchmarks doesn't need benchmark
CI.

## Bundled Resources

### References

Read these on demand during Step 4 (Generate). Each file contains complete,
copy-paste-ready templates organized by language with parameterized
placeholders.

- `references/justfile.md` -- Standard Justfile recipes per language
- `references/ci.md` -- GitHub Actions CI workflow templates
- `references/release.md` -- GitHub Actions release workflow templates
- `references/homebrew.md` -- Homebrew formula/cask templates, setup script, release integration
- `references/apple-signing.md` -- Apple code signing keychain probe, seed script, push script (macOS apps)
- `references/bump.md` -- Bump and retag Justfile recipe templates
- `references/pre-commit.md` -- install-hooks recipe
- `references/renovate.md` -- Renovate audit, config adjustments per language, action pinning

### Examples

- `examples/audit-output.md` -- Example audit checklist for a Zig CLI project

## Important Notes

- Every project must have a `just clean` recipe for removing build artifacts,
  caches, and generated files. Never use bare `rm -rf` commands -- always use
  `just clean` instead. This keeps destructive operations auditable, safe, and
  consistent. The clean recipe should remove only project-local artifacts (build
  output, caches inside the project), never global or user-level directories.
- No secrets are stored in generated files. All secrets (HOMEBREW_TAP_TOKEN,
  APPLE_CERTIFICATE, etc.) live in GitHub's encrypted secrets and are
  referenced only by name in workflow YAML. For macOS apps, the Apple
  signing secrets are provisioned from the local keychain via
  `scripts/push-apple-secrets.sh` (see `references/apple-signing.md`).
- Bump and retag always take bare version numbers. The recipe adds the tag
  prefix. This is normalized across all languages.
- When upgrading partial infrastructure, preserve existing functionality.
  Add to what's there rather than rewriting from scratch.
- The homebrew setup script is a one-time operation. It creates the tap repo
  and prints instructions for the user to create a fine-grained PAT. The
  release workflow then uses that PAT (stored as HOMEBREW_TAP_TOKEN) to push
  formula/cask updates automatically.
