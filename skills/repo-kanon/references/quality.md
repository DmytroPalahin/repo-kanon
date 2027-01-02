# Quality gates on the developer's machine

The commands a contributor runs and the hooks git runs before a commit and a push. Read this file when an audit reaches the `Makefile` or `.pre-commit-config.yaml`, or when they are set up.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## QA-01 · One command per task, listed by `make help`

- **Level:** should (must in strict) · **Profile:** core
- **Why:** The command a contributor runs and the command CI runs must be the same one, or "it passes on my machine" comes back.
- **Check:** A `Makefile` exists, `make` with no argument prints the help, and every target has a description: each target named in `.PHONY` has a line `target: ... ## text`. In `core`, a project whose commands live in `package.json`, a `justfile`, a `Taskfile.yml`, tox, nox or `scripts/` passes: these list their commands too.
- **Fix:** Start from `assets/Makefile`. Keep the task runner the project already has, and do not add a Makefile next to it, unless the profile is `strict`.
- **Source:** [Scripts to rule them all](https://github.com/github/scripts-to-rule-them-all); Make in place of scripts is a choice of this project

## QA-02 · `make check` runs what CI runs

- **Level:** should (must in strict) · **Profile:** core
- **Why:** A push that fails in CI after it passed locally costs ten minutes each time.
- **Check:** These targets exist: `setup`, `lint`, `test`, `coverage`, `check`, `clean`, `update`, and `build` when the project builds something. `check` depends on `lint` and `test`, and the workflow of CI calls `make lint` and `make test` rather than its own commands. In `core`, a project with another runner has a command that lints and one that tests, and CI calls them.
- **Fix:** Move the commands of the workflow into targets, then call the targets from the workflow.
- **Source:** [Scripts to rule them all](https://github.com/github/scripts-to-rule-them-all)

## QA-03 · The maintenance commands are targets too

- **Level:** should · **Profile:** strict
- **Why:** What is done twice a year is forgotten in between: the command is the documentation.
- **Check:** These targets exist: `commits`, `changelog`, `notes`, `release-check`, `links`, `github-settings`, `rulesets`, `rulesets-check`, `audit`.
- **Fix:** Add them from `assets/Makefile`; each one is described in the reference of its topic.
- **Source:** a choice of this project

## QA-04 · A target named anywhere exists

- **Level:** should · **Profile:** strict
- **Why:** A renamed target breaks a document, a workflow or a hook without any error until someone runs it.
- **Check:** A test collects every `make <target>` written in the Markdown files, the workflows and the hooks, and fails when the `Makefile` has no such target.
- **Fix:** Add the test from the stack reference.
- **Source:** a choice of this project

## QA-05 · The Git hooks a project configures get installed

- **Level:** should (must in strict) · **Profile:** core
- **Why:** A hook that is configured and never installed checks nothing.
- **Check:** `.pre-commit-config.yaml` sets `default_install_hook_types: [pre-commit, commit-msg, pre-push]` and `minimum_pre_commit_version`, and `make setup` runs `pre-commit install --install-hooks`. In `core`, husky, lefthook and simple-git-hooks do as well when a script such as `prepare` installs them; with pre-commit, the kinds that a hook uses are enough, and a command or a document says `pre-commit install`.
- **Fix:** Start from `assets/pre-commit-config.yaml`. Keep the manager of hooks the project has: never add pre-commit next to husky or lefthook.
- **Source:** [default_install_hook_types](https://pre-commit.com/#top_level-default_install_hook_types)

## QA-06 · The basic hooks read every file

- **Level:** should (must in strict) · **Profile:** core
- **Why:** They stop the mistakes no review catches: a conflict marker, a file that differs only by case, a broken symlink, a 40 MB file.
- **Check:** The hooks of `pre-commit/pre-commit-hooks` are on: `check-yaml`, `check-toml`, `check-json`, `check-merge-conflict`, `check-case-conflict`, `check-illegal-windows-names`, `check-symlinks`, `destroyed-symlinks`, `check-executables-have-shebangs`, `check-shebang-scripts-are-executable`, `check-added-large-files` with `--maxkb=1024 --enforce-all`, `detect-private-key`, `fix-byte-order-marker`, `end-of-file-fixer`, `trailing-whitespace`, `mixed-line-ending` with `--fix=lf`.
- **Fix:** Copy the block from `assets/pre-commit-config.yaml`; its exclusions agree with `.editorconfig` and `.gitattributes`.
- **Source:** [Hooks of pre-commit](https://github.com/pre-commit/pre-commit-hooks)

## QA-07 · A hook looks for secrets before a commit is made

- **Level:** should (must in strict) · **Profile:** core
- **Why:** Push protection on GitHub reads what is pushed; a hook reads the commit before it exists, and knows more kinds of secret.
- **Check:** The `gitleaks` hook is in `.pre-commit-config.yaml`. In `core`, a hook of another manager may run it, or trufflehog, detect-secrets, ggshield or secretlint.
- **Fix:** Add `https://github.com/gitleaks/gitleaks` at its latest tag.
- **Source:** [Gitleaks](https://github.com/gitleaks/gitleaks)

## QA-08 · Configuration files are checked against their schema

- **Level:** should · **Profile:** core
- **Why:** A misspelled key in a workflow or in `dependabot.yml` is valid YAML: GitHub ignores it silently.
- **Check:** The hooks of `python-jsonschema/check-jsonschema` are on for the files the repository has: `check-github-workflows`, `check-dependabot`, `check-github-issue-forms`, `check-github-issue-config`, and `check-github-workflows-require-timeout`.
- **Fix:** Add the hooks; each one runs only when its file exists.
- **Source:** [Hooks of check-jsonschema](https://check-jsonschema.readthedocs.io/en/stable/precommit_usage.html)

## QA-09 · The workflows are linted like code

- **Level:** should (must in strict) · **Profile:** core · **Applies:** the repository has workflows
- **Why:** A workflow runs with a token of the repository. A wrong expression or an injectable `run` step is a hole, not a style issue.
- **Check:** The `actionlint` hook, or its fork `arbitre` (once called `jactionlint`), and the `zizmor` hook are in `.pre-commit-config.yaml`, and `shellcheck` is installed so that actionlint also reads the `run` steps. In `core`, a job of CI may run them instead.
- **Fix:** Add both hooks. An exception goes in `.github/actionlint.yaml` or `.github/zizmor.yml` with a comment that says why and when to remove it.
- **New syntax:** the last release of actionlint, 1.7.12, is of 30 March 2026 and refuses what GitHub added later. In `.github/actionlint.yaml`, the first three go under `paths: <workflow>: ignore:`

  | The workflow has | The exception |
  | --- | --- |
  | `uses: $/…` for a workflow | `'reusable workflow call "\$/.+" at "uses" is not following the format'` |
  | `uses: $/…` for an action | `'specifying action "\$/.+" in invalid format because ref is missing'` |
  | `cache-mode` | `'unexpected key "cache-mode" for ".+" section'` |
  | a new runner, as `ubuntu-26.04` | `self-hosted-runner: {labels: [ubuntu-26.04]}`, at the top of the file |
  | a step with `background`, `wait`, `wait-all`, `cancel` or `parallel` | none: it would also hide a step with neither `run` nor `uses`. Use `arbitre`, which reads them, in a `repo: local` hook |

- **Source:** [Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), [releases of actionlint](https://github.com/rhysd/actionlint/releases), [arbitre](https://github.com/jdx/arbitre)

## QA-10 · Shell scripts pass shellcheck

- **Level:** should · **Profile:** core · **Applies:** the repository has shell scripts
- **Why:** Unquoted variables and unchecked `cd` are the classic way a script deletes the wrong folder.
- **Check:** The `shellcheck` hook is on and `pre-commit run shellcheck --all-files` passes. In `core`, a job of CI may run it instead. Samples in a folder of test data (`fixtures/`, `testdata/`, `snapshots/`) are left out, since nobody runs them.
- **Fix:** Add `shellcheck-py/shellcheck-py` and fix the findings rather than disabling them.
- **Source:** [ShellCheck SC2086](https://www.shellcheck.net/wiki/SC2086), [SC2164](https://www.shellcheck.net/wiki/SC2164)

## QA-11 · Markdown is linted with a committed configuration

- **Level:** should · **Profile:** core
- **Why:** The documents are what a visitor reads first; one style keeps their diffs small.
- **Check:** `.markdownlint-cli2.yaml` exists and the `markdownlint-cli2` hook passes on every file. In `core`, a job of CI may run it instead.
- **Fix:** Start from `assets/markdownlint-cli2.yaml`.
- **Source:** [markdownlint-cli2](https://github.com/DavidAnson/markdownlint-cli2)

## QA-12 · Formatting, linting and types run from the locked versions

- **Level:** should (must in strict) · **Profile:** core · **Applies:** the repository holds code
- **Why:** The editor, the hook and CI must give the same verdict: three versions of a linter give three.
- **Check:** The hooks for the language are `repo: local` and start the tools through the package manager (`uv run ruff`, `pnpm exec eslint`), so their versions come from the lock file. A formatter, a linter and a type checker are all present. In `core`, another manager of hooks (`lint-staged` included) or a job of CI may run them, and plain JavaScript needs no type checker.
- **Fix:** Follow the stack reference (`python.md`, `typescript.md`).
- **Source:** [Local hooks of pre-commit](https://pre-commit.com/#repository-local-hooks)

## QA-13 · The tests run before a push, not before every commit

- **Level:** should · **Profile:** core
- **Why:** A hook that takes a minute is skipped with `--no-verify` within a week.
- **Check:** The hook that runs the test suite has `stages: [pre-push]`; in `core`, `.husky/pre-push` or `pre-push` of lefthook is the same.
- **Fix:** Move the hook to the pre-push stage; CI runs the tests again.
- **Source:** [Stages of pre-commit](https://pre-commit.com/#confining-hooks-to-run-at-certain-stages)

## QA-14 · No rule is switched off without its name and a reason

- **Level:** should · **Profile:** core
- **Why:** A blanket `# noqa`, `# type: ignore` or `eslint-disable` hides the next mistake on that line too.
- **Check:** `git grep -nE '#\s*noqa\s*$|#\s*type:\s*ignore\s*$|eslint-disable(-next-line)?\s*$'` prints nothing outside the documents (`*.md`, `*.mdx`, `*.rst`), and the linter is set to refuse blanket ignores (Ruff `PGH`, ESLint `--report-unused-disable-directives`), when the project uses it. In `core` the flat configuration of ESLint is enough: it warns by default. Where the root has no manifest, the configuration of each project in a folder of its own is read: the one of its folder, else the one of the root.
- **Fix:** Name the rule in the comment, or fix the code. With the strict profile, a new entry in the ignore list of the linter needs a line of explanation in the pull request.
- **Source:** [blanket-noqa of ruff](https://docs.astral.sh/ruff/rules/blanket-noqa/), [no-unlimited-disable of ESLint](https://eslint-community.github.io/eslint-plugin-eslint-comments/rules/no-unlimited-disable.html)
