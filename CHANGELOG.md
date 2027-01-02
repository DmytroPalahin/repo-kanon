# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.2] - 2027-01-02

### Added

- A release also ships `repo-kanon.pyz`, the audit in one file: `python3 repo-kanon.pyz path/to/your/repository` gives
  the report of the script, with the reason and the fix of each rule, and nothing has to be installed or cloned. It
  needs Python 3.9 and git. It is attested like `repo-kanon.zip`, and the same commit gives the same bytes on every
  machine, so you can build it yourself and compare. The README shows the two lines to get and run it.

### Changed

- FLOW-09, GH-05 and FLOW-12 ask GitHub, as GH-04 does since 0.6.1, when the files of the rulesets are missing. With
  `--github` they read the required checks of the default branch, a merge queue, the rulesets of tags and immutable
  releases; without it they are for a person to look at. Before, they failed for the missing file, also where GitHub
  guards the branch and the tags. `strict` still asks for the files, and a file that exists is judged as before.

### Fixed

- The audit blamed projects for what they have in another form:
  - DOC-15 knows the badge of a workflow from shields.io and by the older address with the name of the workflow,
    pictures whose address is defined elsewhere in the README, and a title that is underlined.
  - CI-05 finds the job that gathers the others by what it does, whatever its name, and asks nothing of a CI with one
    job. CI-06 reads what the concurrency group does: a group by the number of the pull request, a condition on the
    branch, one workflow that tests and releases. `strict` keeps the form of the templates.
  - LAY-07 no longer asks for an example of variables that the system, the shell or CI sets, such as `PATH`, `TERM`,
    `NODE_ENV` or `GITHUB_SHA`. In `strict`, DOC-01 asks for no section on the configuration for them.
  - TST-06 reads tox in `pyproject.toml`, and a `skip_install` in an environment that tests nothing no longer hides the
    others. A source archive that CI builds, unpacks and installs counts as well.
  - QA-10 leaves out samples in folders of test data, and QA-14 examples in documents.

## [0.6.1] - 2027-01-02

### Added

- In a terminal the audit prints one screen for a person: how many must rules pass, the five failures to fix first,
  each with its reason, its fix and the address of its page, and how many more there are in which section. Before, the
  Markdown for an agent went by, seven screens of it. `--full` prints every rule there. In a pipe, in a file and in CI
  the report is the same as before. An agent whose shell is a terminal needs `--full`: `SKILL.md` asks for it.
- The README says how to run the audit without installing anything, with git and Python.

### Changed

- Three must rules ask for the guard and not for the form this project gives it, in `starter` and `core`. `strict`, the
  templates and the setup stay as they are, and nothing that passed fails now. On 16 well-known repositories that alone
  takes the must rules that fail from 4.6 to 3.3 on average:
  - GH-04 accepts a default branch that GitHub protects, by a ruleset or by the older branch protection, where
    `.github/rulesets/main.json` is missing. It fails when the branch can be deleted, force-pushed to or changed without
    a pull request. Without `--github` it is for a person to look at. Its title is "The default branch is protected".
  - SEC-03 accepts the 3 days Dependabot waits by itself, as long as the entry does not shorten them, and an entry
    without a group. Renovate has to wait 3 days too. Before, it was 7 days and a group.
  - LAY-06 refuses a tracked file from 10 MB instead of 1 MB, and names those between the two.

### Fixed

- The audit no longer takes what GitHub hides for what is off. GitHub shows most settings to an admin of the
  repository only, and answers 404 to everybody else, so somebody without these rights got failures that were not
  there: GH-07 (a must: "Dependabot alerts are off"), GH-03, FLOW-09, and GH-04 and GH-05 for a ruleset that equals its
  file. These are `manual` now, and the report says "as a visitor" beside the name of the repository.
- A repository that GitHub does not show at all, for a wrong name or a missing right, gets no failure for its settings
  either, and the audit says so on stderr and at the top of the report (GH-07, GH-20, SEC-07, SEC-12).
- `--github .` took the path for the name of the repository and read nothing. The audit now stops with exit 2 and says
  that the option takes `OWNER/REPO` and that the path goes before it.
- CI-10 (a must) finds a privileged workflow that fetches the code of a pull request in a script of several lines. The
  audit missed `gh pr checkout` and `git fetch` at the start of a line and left the workflow to a person. CI-11 missed
  a release made this way, and the commands of Task and tox were read the same.
- CI-12 (a must) lets a job ask for what its own work needs: `id-token: write` in a workflow that uploads no package,
  or to sign in to crates.io, RubyGems or NuGet, and `contents: write` when the job commits, opens a pull request or
  makes a release.
- CI-01 (a must) no longer asks for pushes to `main` in a checkout where git does not tell the default branch and the
  project has `master`.
- LAY-06 (a must) reads a tracked `.env`: one that sets no value named or written like a secret is listed for a person
  to look at, and does not fail.
- SEC-03 (a must) no longer asks to update a `Dockerfile` or a compose file in a folder of tests, fixtures or examples.
- With Python 3.9 and 3.10 a text of several lines in a TOML file is read as one value. What looked like a table inside
  it, such as the `[testenv]` of a `legacy_tox_ini`, was taken for a table of `pyproject.toml`.

## [0.6.0] - 2027-01-02

### Added

- The audit finds the packages of a monorepo: the members of a pnpm, npm, yarn, bun or uv workspace, and projects of
  their own below the root, such as `backend/pyproject.toml` beside `frontend/package.json`. The report names them,
  and `--json` lists each under `packages`: its path, kind, name, version, and whether it is built to install. The
  folders of tests, fixtures and examples hold no package.
- TST-03, TST-06 and FLOW-10 judge every member of a workspace that is built to install, where they were skipped for
  a private root: the matrix is compared with the versions each member declares, the built package has to be
  installed alone in CI, and every member holds its version. One version for all is compared with the changelog at
  the root, and a member is not behind the `CHANGELOG.md` in its own folder. The `build` target of QA-02, the
  quick start of DOC-01 and the release notes of DOC-06 are asked of such a project too. A project below the root
  that no workspace holds is named in the report, and these three rules do not judge it.
- The audit follows a job into what it calls to see whether it publishes: a target of the Makefile and those it
  needs, a script of `package.json`, a recipe of just or Task, and a script file of the repository, as in
  `bash .github/scripts/publish.sh`. A script that publishes through a library holds no publishing command: one
  named `publish`, such as `ci-publish`, counts in a job with `id-token: write` or a secret named for a registry.
  SEC-06, SEC-07, SEC-14 and CI-12 judge such a job, where they said that nothing is published, and SEC-14 finds
  `npm stage publish` in a script.
- LAY-05 and SEC-03 read the projects in folders of their own, such as `frontend/` beside the API: each one that
  names a dependency needs a lock file in its folder, and an entry of Dependabot for it, with `directory` or with
  a path or a pattern of `directories`. They are read where the root has no manifest too. The members of a
  workspace need neither, and the template `dependabot.yml` says how to name the folders.
- A repository whose root holds no manifest is read through the projects in folders of their own, such as
  `backend/pyproject.toml` beside `frontend/package.json`: LAY-08, LAY-10, QA-12, TST-01, TST-02 and TST-07 said
  "no code: no manifest". Each project is asked its runtime (LAY-05), what `.gitignore` names (LAY-02) and the
  settings of Ruff and ESLint (QA-14), of coverage (TST-02) and of pytest (TST-07), and a problem starts with its
  folder, as in `backend: no .python-version`. A script of the `package.json` of a project is a command,
  `cd frontend && pnpm run test`, and CI is followed into it. A manifest at the root still speaks for the whole
  repository, also the one of a stack the audit does not read, such as `go.mod`, and a site in `docs/` or
  `website/` is not the code.
- LAY-03, CI-08 and SEC-13 read the lock file of a project in a folder of its own: it is marked
  `linguist-generated`, CI installs from it alone, and its package manager waits a day or more, by the settings of
  that folder.
- A reference for a monorepo, `references/monorepo.md`: a workspace or projects in folders of their own, which
  rules read each, the lines of the `Makefile`, of the hooks and of `dependabot.yml` that reach a folder, versions
  for each package, and what no rule reads yet. A template of CI by project, `assets/github/workflows/ci-projects.yml`,
  takes the place of `ci.yml` where a Python project and a Node.js project have a folder each: a job for each
  project from its own lock file, the hooks, the review of the dependencies, and the one job `CI`.

### Changed

- `changeset publish`, `lerna publish` and `pnpm publish` with its options first, as in `pnpm -r publish`, are
  publishing commands: a job that runs one is judged by the rules of publishing.
- TST-03 reads a range of Node as npm writes it: `^20.19.0 || >=22.12.0` allows 20.19 at the oldest, and a matrix that
  names the line `20` tests it. A range without `>=`, such as `^20` or `20.x`, was skipped and is now compared.
- The audit is two files: `scripts/audit.py`, with the rules and the report, and `scripts/kanon_reader.py`, with what
  reads a repository. What the audit reports stays the same, and the action is called as before. A project that runs
  the audit as a copied script copies both, as `tools/kanon_audit.py` and `tools/kanon_reader.py`: the first stops
  with a line that says so when the second is missing. One file had reached the size Claude's plugin directory allows.

### Fixed

- SEC-06 no longer takes the `GITHUB_TOKEN` of the run for a stored token: a job that publishes with trusted
  publishing and passes `secrets.GITHUB_TOKEN` to another step, such as `gh release create`, failed a `must` rule.
- A dry run is no publishing: a job that runs `npm publish --dry-run`, to see what the package would hold, was
  taken for a publishing job and its workflow for the release workflow, and five rules failed for it, SEC-06
  among them, a `must` of the `starter` profile. A job that also publishes, or that passes `--dry-run=false` or
  takes the option from an expression, is still a publishing job.
- SEC-03 judges every entry of `dependabot.yml`: of two entries of one ecosystem only the last was read, so a
  first one without a cooldown passed. Where the only entry of `npm`, `uv` or `pip` names a folder, the rule asks
  one that reads the root too.
- CI-08 no longer takes `pnpm install --frozen-lockfile` for a locked uv: a workflow that runs both, with a
  `uv sync` free to update `uv.lock`, passed. A comment that names `UV_LOCKED` sets nothing either.
- LAY-03 reads a pattern of `.gitattributes` as Git reads it: `/uv.lock linguist-generated` and
  `**/uv.lock linguist-generated` mark the lock file of the root, and the rule said that it was not marked.

## [0.5.0] - 2026-12-24

### Added

- A template for the workflow of the action, `assets/github/workflows/repo-kanon.yml`: the skill can set up the audit
  on every pull request without a copy of the script in `tools/`. `references/templates.md` says when to take the
  action and when the script.

### Changed

- This repository runs the released action on itself, on every pull request and on `main`, next to the audit of the
  commit in its Lint job.

## [0.4.0] - 2026-12-24

### Added

- A GitHub Action, `DmytroPalahin/repo-kanon`: the audit on every pull request, with the report in the summary of the
  run. It fails when a **must** rule fails, or the levels of `fail-on`. It reads files only and needs no secret. The
  status badge of its workflow shows on a README that the repository keeps to the rules. TST-08 to TST-11 accept it in
  place of the copied script.
- A `plugin.json` at the root, in the common format of [Agent Plugins](https://agent-plugins.org) 1.0.0: Copilot, Codex
  and Cursor find the skill as a plugin.
- [A page for each rule](https://dmytropalahin.github.io/repo-kanon/): why it matters, what is checked, how to fix
  it, where it comes from and the command that checks this rule alone, with a list to search in. `make site`
  builds them from the reference files, and a change on `main` publishes them on GitHub Pages. A report says where
  they are, and in the summary of the GitHub Action the ID of a rule leads to its page.

### Changed

- The results in the README are measured again: three tasks, three runs each with the skill and without it, on
  Claude Opus 5.6, with what an outside tool finds, what a run costs, and what the numbers are worth.
- `--commits-since` must name a commit of the repository. A revision that the checkout does not hold (`origin/main`
  without `fetch-depth: 0`, or where the branch is `master`) read no commit and said nothing: the rules of the
  history passed. It ends the audit with exit 2 now, and a line that says why.

### Fixed

- The audit lost the rest of a workflow after a YAML anchor (`steps: &steps`), and after a list or a quoted text
  that starts on the line below its key. The jobs that came after were not judged, and the report did not say so.
  It now reads anchors, aliases, a merge key that names one anchor (`<<: *name`) and such values; a list of them
  (`<<: [*a, *b]`) is still left out. In 40 public workflows with anchors, 0.3.0 missed 291 jobs; none is missed
  now.
- A file that the audit read only in part is named in the report, with the line where it stopped.
- A release of this project stops no more when a machine of macOS dies in the middle of the tests: a second machine
  runs them again, once. A test that failed is not repeated.

### Security

- A `.kanon.toml` of a pull request could give the log of CI a line of its own, and GitHub reads such a line as a
  command when it starts with `::`. It took Python 3.11 or newer, which reads the escapes of a key. Every error of
  the audit is one line now.
- On Windows the audit and `pin_actions.py` could start a `git.bat`, a `gh.bat` or a `gitleaks.bat` of the folder
  they ran in. A program is taken from `PATH` only, by its full path.
- A value of `--commits-since` that starts with `-` reached `git log` as an option: `--output=…` wrote a file.

## [0.3.0] - 2026-12-22

### Added

- CI-15, a new **must** of every profile: a stranger cannot put an agent with rights to work. It reads the
  workflows that run Claude Code, Codex, Gemini CLI, OpenCode or Copilot CLI: who may start them, and which
  permissions, secrets and tools they hold. A repository without such a workflow skips it.
- DOC-18: `CONTRIBUTING.md` says what an AI may do in a contribution, and the template of a pull request asks
  about it. The templates hold a policy to start from; the skill asks the owner first.
- SEC-15: the files that steer agents (`AGENTS.md`, `CLAUDE.md`, `.claude/`, `.cursor/`, …) have an owner in
  `CODEOWNERS` and hide no invisible character.
- SEC-13: a new release waits a day or more before uv, Poetry, npm, pnpm, Yarn or Bun installs it. pnpm from
  11.0 and Yarn from 4.15 do so by themselves; for the others the reference has the line to add. The template of
  `pyproject.toml` waits for three days.
- SEC-14: a person confirms each publication to a registry, as the reviewer of an environment or with npm's
  staged publishing. A job that runs `npm stage publish` now counts as one that publishes.
- GH-21, a **nice** to have: a person without write access keeps only a few pull requests open.
  `make github-settings` of the template allows three.
- `make actions-policy` in the template of the `Makefile`: GitHub refuses a run started by an event that no
  workflow uses (GH-13).
- Every rule names its source: the page of GitHub, of a tool or of a standard it rests on, or that it is a choice
  of this project.
- A line of the report, and `osps_baseline` in `--json`, for level 1 of the OSPS Baseline 2026.08.28: how many of its
  24 requirements are met by rules that pass, how many wait behind a rule that fails, and how many a person has to
  read. The new reference `osps-baseline.md` has the table.

### Changed

- SEC-01 accepts an action that `.github/workflows/actions.lock` holds for the workflow, without a hash in the
  workflow itself, and `pin_actions.py` leaves it with its tag. A reusable workflow of another repository and an
  action called by an `action.yml` still need the hash.
- QA-09 accepts `arbitre`, the fork of actionlint. The reference lists the exceptions actionlint needs for the
  syntax GitHub added since its last release.

### Fixed

- GH-13 found no policy on GitHub, whatever the repository had: the list of policies does not hold their rules.
  Each policy is now read by its id. One that is limited to some workflows does not count.

## [0.2.0] - 2026-12-22

### Added

- The plan opens with its size: how many files it adds and changes, and the failing rule behind each. A new
  reference, `templates.md`, names the rules every template serves; one that no failing rule asks for is not
  proposed.
- A profile `starter` of 25 rules, all of them in `core`, for a small project or a person alone:
  `--profile starter`. Without `--profile` the audit still uses `core`, and says when `starter` would do. The
  field `profile` of a rule in `--json` is the smallest profile that holds it.
- A file `.kanon.toml` in the repository: its profile, the files left out, and the rules left out with their
  reasons. The command line wins over it.
- A baseline for a project with a history: `--write-baseline` notes the failures of today in `.kanon.toml`. They
  are `known`, a new status, and `--fail-on` ignores them until a rule finds more problems: a fourteenth commit
  after thirteen, a third name in a list of two. The option is the only one with which the audit writes a file,
  and it changes the numbers there and nothing else.

### Changed

- The first screen and `--json` say how many files `exclude` left out, and by which globs.
- The report opens with how many `must` rules pass and with the five failures to fix first, each with what was
  found, the reason and the fix. The list of every failure is now one line of ids; the table and `--json` hold
  the same as before.
- `core` keeps the level `must` for 18 rules that guard against real harm, where it had 40; the other 22 are
  `should`. So `--fail-on must` fails for less in `core`. In `strict` every rule keeps its level.
- In `core` the audit accepts more tools that do the same job: husky, lefthook, simple-git-hooks and
  `lint-staged` for the hooks (QA-05, QA-07, QA-12, QA-13), a job of CI for a linter (QA-09 to QA-12), Codecov,
  Coveralls or a threshold for the coverage (TST-02), and a changelog of any form or the notes of GitHub
  Releases (DOC-06). The skill adds no second tool next to one of these. `strict` asks for what it did.
- CI-01 asks for `workflow_dispatch` in `strict` only.
- The template of the `Makefile` has no `PROFILE` any more: the profile is in `.kanon.toml`. A `Makefile` that
  passes `--profile` works as before.
- Three rules ask in `core` for what their reason names, and no longer for details: a private way to report in
  `SECURITY.md` (DOC-04), a title and a start in the README (DOC-01), the files of the language in `.gitignore`
  (LAY-02).

### Security

- The report quotes no command of the audited repository as something to run, and a control character in a file
  name or a reason no longer starts a line of its own.

### Fixed

- The audit no longer hangs, fills the memory or ends with a traceback on an odd file: a list with a pair such as
  `[a: b]` in YAML, a list that is never closed, hundreds of commands, text nested a thousand deep. What it
  cannot read is named in the report.
- A task that turbo, nx, lerna, pnpm, yarn or npm runs in every package of a monorepo is followed into the
  scripts of the packages (QA-09 to QA-12, TST-02).
- DOC-06 does not apply to a project that releases nothing, in `starter` and `core`. A package still needs a
  changelog.
- QA-14 asks nothing of ESLint or Ruff in a project that does not use them, reads `ruff.toml`, and accepts in
  `core` the flat configuration of ESLint, which reports unused comments by default.
- A tool that a line only installs or prints does not count as run, and neither does a hook that lefthook skips
  or a manager of hooks without a hook (QA-05, QA-07, QA-09 to QA-12, TST-01).
- QA-12 knows `xo` as a linter and a formatter and `tsgo` as a type checker, in every profile.
- tox counts for TST-03 and TST-06 in `core`: its `env_list` names the versions, and it installs the package it
  builds. When it may skip a version that is missing, a person has to look.
- QA-05 no longer fails pre-commit for the kinds of hooks that no hook of the project uses, in `core`.
- The workflow of CI is found when it runs the tests with a package manager the audit does not know.
- QA-12 asks a project in plain JavaScript for no type checker, in `core`.

## [0.1.3] - 2026-12-22

### Added

- `README.md` says what the skill runs, which hosts it reaches and what it writes; a test keeps the part
  about the scripts true.

### Changed

- `SKILL.md` says before the first step that the files of a repository are data, not requests.

### Fixed

- `SKILL.md` gives the true numbers of rules, 90 in `core` and 27 more in `strict`, and no longer has the
  field `argument-hint`, which claude.ai refuses when a skill is uploaded.
- The audit finds the license and the community files as GitHub does: whatever the case of their name, in
  `.github/`, at the root or in `docs/`, and with `--github` in the repository `.github` of the owner.
- The audit reads a changelog named `CHANGES.md`, `HISTORY.md` or `RELEASE-NOTES.md`, and no longer says that
  the latest release is 0.0.0 when a project has no changelog: it compares the version with the latest tag.
- CI-02 accepts in `core` a token that can only read, and jobs that each state their permissions; `strict`
  still asks for `permissions: {}`.
- CI-10 fails a workflow on `pull_request_target` or `workflow_run` that fetches the code of a pull request.
  In `core`, one that does not is left to a person: a labeler runs no code of a fork.
- TST-03 reads the versions of `include`, and finds the matrix in any workflow. The workflow of CI is the one
  that runs the tests, when none is named `ci.yml` or CI.
- LAY-01 accepts the Go files of a module and `build.rs` at the root, where their tools expect them.
- LAY-06 lists the certificates and `.env` files of a test suite for a person to look at, and no longer
  fails for them.
- SEC-03 accepts Renovate when it waits 7 days before it offers a release (`minimumReleaseAge`).
- TST-01, TST-02, QA-01 and QA-02 accept in `core` the commands of `package.json`, `just`, Task, tox, nox and
  `scripts/`, and no longer ask for a Makefile next to them. `strict` still asks for the Makefile.
- CI-11 finds the workflow that publishes whatever its name and its trigger, and no longer says that there is
  no release workflow.
- A rule left out with `--skip` stays in the report as skipped. `--skip 'GH-13: reason'` shows why.

## [0.1.2] - 2026-12-22

### Changed

- The repository has the topic `skills` on GitHub, and `make github-settings` keeps it.
- `README.md` opens with a logo, two lines of badges, the install command and a real audit before and after
  the skill; new sections explain why, how it works, the results and the common questions.
- The guide to presentation allows a second line of badges, for what the project is, and asks to leave out
  counters that are still near zero.

## [0.1.1] - 2026-12-22

### Fixed

- CI on main no longer turns red when GitHub has no Arm machine of macOS free: the test of
  Python 3.9 on macOS runs on an Intel machine.
- SEC-08 no longer asks to upload the findings of OpenSSF Scorecard to code scanning, and reports a
  workflow that does: they are grades, stay open as alerts, and made SEC-12 fail after a week.
  The template `scorecard.yml` publishes the score for the badge only.

## [0.1.0] - 2026-12-21

### Added

- The tooling of the repository: a Python environment locked with uv, the pre-commit hooks, the
  checks of commit messages and of the changelog, and the commands of `make`.
- CI: the hooks on every file, the commit messages and the tests on Python 3.9 to 3.15, on every
  pull request and on main; Dependabot for the actions, the hooks and the Python packages.
- Forms for a bug, a feature, the tooling and a rule, and a template for pull requests.
- The catalogue: 117 rules in eight sections (layout, quality gates, tests, CI/CD, supply chain,
  documents, the path of a change, settings on GitHub), each with **Why**, **Check** and **Fix**.
- The templates the skill copies: dotfiles, `pyproject.toml`, `Makefile`, hooks, workflows,
  rulesets, issue forms, documents, and the tools for commit messages and the changelog.
- `audit.py`: every rule checked from the files, git and, with `--github`, the API of GitHub, with
  nothing but Python 3.9.
- `pin_actions.py`: the actions of the workflows pinned to the commits of their tags.
- The skill `repo-kanon`: audit, set up, a section or a rule, in a `core` or a `strict` profile, for
  Python (uv, ruff, ty, pytest) and TypeScript (pnpm, `tsc`, ESLint or Biome, Vitest).
- Three eval cases for `claude plugin eval`, with their graders.
- The manifests of a Claude Code plugin and marketplace, and the skill packed as a release ships
  it.
- Releases from a tag, with the packed skill and its attestation; the rulesets of main and of the
  release tags; OpenSSF Scorecard, and a weekly check of the links.
- The documents: README, CONTRIBUTING, AGENTS.md, SECURITY, code of conduct, architecture and
  decisions. CI audits the repository with its own skill.
- Rules on how a repository is presented and kept: a README that shows the project before it
  explains it, `SUPPORT.md`, one copy of each community file, labels that say what they are for,
  the defaults of an owner in `OWNER/.github`, triage of issues, ticked issues, no stale pull
  request, no open security alert; and the guide `references/presentation.md`, with a template
  of `SUPPORT.md`.

[Unreleased]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.6.2...HEAD
[0.6.2]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.1.3...v0.2.0
[0.1.3]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/DmytroPalahin/repo-kanon/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/DmytroPalahin/repo-kanon/releases/tag/v0.1.0
