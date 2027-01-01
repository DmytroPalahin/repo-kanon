# Monorepo

How the rules apply to a repository that holds more than one project: what the audit takes for a package, which rules read each one, and the lines of the templates that change. Read this file when the report has a "Packages" section, before you plan.

## Contents

- [The two layouts](#the-two-layouts)
- [What the audit reads](#what-the-audit-reads)
- [Files of the root, files of a project](#files-of-the-root-files-of-a-project)
- [Makefile](#makefile)
- [Hooks](#hooks)
- [CI](#ci)
- [Dependabot](#dependabot)
- [Versions and releases](#versions-and-releases)
- [What no rule reads yet](#what-no-rule-reads-yet)

## The two layouts

| Layout | Declared by | Fits |
| --- | --- | --- |
| A workspace | `pnpm-workspace.yaml`, the `workspaces` of `package.json` (npm, yarn, bun), `[tool.uv.workspace]` of `pyproject.toml` | packages of one language that depend on each other: one install, one lock file at the root |
| Projects in folders of their own | nothing: a manifest in `backend/`, another in `frontend/`, three folders down at most | projects of different stacks, or installed and shipped apart: each has its own lock file |

The two mix: a pnpm workspace under `packages/` beside a Python project in `api/`. A manifest in a folder of tests, fixtures, examples, templates or vendored code is no package. Keep the layout the repository has: neither is the better one, and no rule asks to change it.

## What the audit reads

| | The root | A member of a workspace | A project in a folder of its own |
| --- | --- | --- | --- |
| The lock file (LAY-05, LAY-03, CI-08, SEC-13) | at the root | the one of the root | in its folder, when it names a dependency |
| The entry of Dependabot (SEC-03) | for `/` | none of its own | for its folder |
| The versions tested, the built package, the version (TST-03, TST-06, FLOW-10) | when it is built to install | when it is built to install | not yet |
| The runtime and the settings of the tools (LAY-02, LAY-05, LAY-10, QA-14, TST-02, TST-07) | yes | the root speaks for it | where the root has no manifest |
| The scripts of `package.json` as commands (TST-01, QA-02, QA-12) | yes | the root speaks for it | where the root has no manifest, run from its folder |

A manifest at the root speaks for the whole repository, also the one of a stack the audit does not read, such as `go.mod` or `Cargo.toml`: a project below it is asked its lock file and its entry of Dependabot, and is not read as code. Where the root has no manifest, the projects in folders of their own are the code, and a problem starts with the folder: `backend: no .python-version`. A site in `docs/`, `documentation/`, `website/`, `site/` or `www/` is never what a repository is written in.

Compare the "Packages" of the report with the repository before you plan, and tell the user which project no rule has read.

## Files of the root, files of a project

One of each at the root, for the whole repository: `.gitignore`, `.gitattributes`, `.editorconfig`, `.pre-commit-config.yaml`, the `Makefile`, the workflows, `dependabot.yml`, `AGENTS.md` and the documents.

In the folder of a project: its manifest, its lock file, the file of its runtime (`.python-version`, `.nvmrc`), the configuration of its tools (`[tool.ruff]`, `[tool.pytest]`, `eslint.config.js`, `tsconfig.json`) and its tests. The tools look for these files in the folder of the code first, so the audit does too. A project may keep a `.gitignore` of its own for the files of its language (LAY-02).

`.gitattributes` marks every lock file (LAY-03). A pattern without a slash names the file in each folder:

```gitattributes
uv.lock linguist-generated=true
pnpm-lock.yaml linguist-generated=true
```

## Makefile

One `Makefile` at the root, with the targets QA-02 asks for. Each target goes into the folders, so that people and CI run the same commands (TST-01). For a Python project in `backend/` and a Node.js project in `frontend/`, these lines of `assets/Makefile` change:

```make
PYTHON := $(UV) run --project backend python

setup: ## Install the environment of each project and the Git hooks
	$(UV) sync --locked --project backend
	cd frontend && pnpm install --frozen-lockfile
	$(UV) run --project backend pre-commit install --install-hooks

lint: ## Run every pre-commit hook on every file; the tests run with make test
	$(UV) run --project backend pre-commit run --all-files --show-diff-on-failure

test: test-backend test-frontend ## Run the test suite of every project

test-backend: ## Run the test suite of backend
	cd backend && $(UV) run pytest

test-frontend: ## Run the test suite of frontend
	cd frontend && pnpm test

coverage: coverage-backend test-frontend ## Run the test suites, and list the lines the tests of backend do not reach

coverage-backend: ## Run the test suite of backend and list the lines it does not reach
	cd backend && $(UV) run pytest --cov $(COVERAGE_ARGS)
```

Add the new targets to `.PHONY`, and give `update` and `clean` a line for each folder. pre-commit and the tools of the repository (`tools/commit_msg.py`, `tools/changelog.py`) run in the environment of the Python project: `uv add --dev pre-commit` there. `--project` chooses the environment and stays at the root; a command that reads the folder it runs in starts with `cd`.

A `Makefile` inside the folder of a project is not followed: `make -C backend test` names nothing the audit can read.

## Hooks

One `.pre-commit-config.yaml` at the root. A hook takes its tool from the lock file of its project (QA-12): its entry starts with the package manager and names the folder. The local hooks of `assets/pre-commit-config.yaml` become:

```yaml
  - repo: local
    hooks:
      - id: ruff-format
        name: ruff format (backend)
        entry: uv run --quiet --project backend ruff format
        language: unsupported
        types_or: [python, pyi]
      - id: ty
        name: ty check (backend)
        entry: uv run --quiet --directory backend ty check
        language: unsupported
        files: ^backend/
        pass_filenames: false
      - id: pytest
        name: pytest (backend)
        entry: uv run --quiet --directory backend pytest -q
        language: unsupported
        files: ^backend/
        pass_filenames: false
        stages: [pre-push]
      - id: eslint
        name: eslint (frontend)
        entry: pnpm --dir frontend run lint
        language: unsupported
        files: ^frontend/
        pass_filenames: false
```

- A hook that gets the names of the files (Ruff) stays at the root with `--project`: pre-commit passes the names from the root, and Ruff reads the configuration nearest to each file.
- A hook that takes no names (ty, pytest, a script of `package.json`) moves into the folder with `--directory` or `--dir`, where the tool finds its configuration, and sets `pass_filenames: false`.
- Prettier and `tsc` get a hook each in the same form as ESLint: `pnpm --dir frontend run format`, `pnpm --dir frontend run typecheck`. The name of the hook says the tool, since the entry names a script.
- An entry such as `bash -c 'cd backend && ruff check'` does not pass QA-12: the rule reads the first word of the entry.

## CI

**Projects in folders of their own.** `assets/github/workflows/ci-projects.yml` takes the place of `ci.yml`: a job for each project, which installs from its lock file (CI-08) and calls the target of the `Makefile` for it, the hooks in a job that installs both environments (CI-07), the review of the dependencies (SEC-04), and one last job `CI` (CI-05). Replace `backend` and `frontend` by the folders of the projects. One more project is one more job, added to the `needs` of the last one: the ruleset still requires `CI` alone.

A step of CI is followed into the script of a project (TST-01, TST-02, QA-12): the target `test-frontend` above leads to `cd frontend && pnpm test`, and that to the `test` script of `frontend/package.json`. So are `pnpm test` under `working-directory: frontend`, `pnpm --dir frontend test` and `npm --prefix frontend run test`.

**A workspace.** Keep `ci.yml`. One install at the root serves every member (`uv sync --all-packages`, `pnpm install --frozen-lockfile`), and a command names the member it runs for: `uv run --package <name> pytest`, `pnpm --filter <name> test`, or `pnpm -r test` for all. The matrix of the Test job lists every version that a member built to install allows (TST-03), and the Build job installs each built package alone (TST-06).

**No path filter on the workflow** (CI-01), and no `if:` on the job of a project: the last job asks `success` of every job (CI-05). A pull request that touches none of the paths would never get the required check, and could not be merged. To spare the work of a project that a pull request leaves alone, skip the steps inside its job: a first step lists the folders that changed (`git diff --name-only origin/main...HEAD`, after a checkout with `fetch-depth: 0`), and the steps after it carry an `if:`. The job still ends with `success`. Do this when the runs are slow, not before.

## Dependabot

One entry for each ecosystem at the root, and one for each project in a folder of its own that names a dependency (SEC-03). The members of a workspace need none: Dependabot reads them from the root.

```yaml
  - package-ecosystem: uv
    directory: /backend
  - package-ecosystem: npm
    directories: ["/frontend", "/services/*"]
```

Each entry keeps the schedule, the group and the `cooldown` of `assets/github/dependabot.yml`. The package manager of each lock file waits before it takes a release, by a setting in the folder of that lock file (SEC-13): `[tool.uv] exclude-newer` in `backend/pyproject.toml`, `minimumReleaseAge` in `frontend/pnpm-workspace.yaml`.

## Versions and releases

- **One version for all.** The root builds no package and the members move together: the tag `vX.Y.Z` carries the version, every member that is built to install holds it in its manifest, and the newest section of the `CHANGELOG.md` at the root names it (FLOW-10). This is the simplest to keep, and the one the templates of the release serve.
- **A version for each package.** Each member holds its own in its manifest, and keeps a `CHANGELOG.md` in its folder that is not behind it (FLOW-10). No rule reads a tag of one package, such as `api-v1.2.0`.
- **Publishing.** A job publishes one package, with trusted publishing and no stored token (SEC-06), from an environment limited to release tags (SEC-07). The audit follows a job into what it calls, so `pnpm -r publish` or `changeset publish` behind a target of the `Makefile` or a script of `package.json` makes it a publishing job.

## What no rule reads yet

Say so in the report of the audit, and check these by hand:

- the package that a project in a folder of its own builds to install: TST-03, TST-06 and FLOW-10 judge the root and the members of a workspace;
- whether `make test` reaches every project: TST-01 passes with the tests of one;
- a `Makefile`, tox, nox or just inside the folder of a project;
- a manager of Git hooks (husky, lefthook) installed from the `package.json` of a project: QA-05 reads the one at the root;
- the members of a pnpm workspace that has no `package.json` at the root;
- a project beside a manifest at the root: its code is not judged, only its lock file and its entry of Dependabot;
- any stack but Python and Node.js.
