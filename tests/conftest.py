"""Fixtures of the tests: synthetic Git repositories, a model repository, a fake GitHub.

The scripts are files, not a package: pytest imports them from their folders
(pythonpath in pyproject.toml), and test modules import no helper from here, they ask
for fixtures.
"""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

import audit
import kanon_reader

PROJECT = Path(__file__).resolve().parent.parent
EVALS = PROJECT / "evals"
REFERENCES = PROJECT / "skills" / "repo-kanon" / "references"

# the variables Git sets for a hook: a test run from a hook must not reach that repository
GIT_LOCATION = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_PREFIX",
)
IDENTITY = (
    "-c",
    "user.name=t",
    "-c",
    "user.email=t@example.com",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "tag.gpgsign=false",
)
HIDDEN_TOOLS = frozenset({"gh", "gitleaks"})
REAL_WHICH = shutil.which

PIN = "0123456789abcdef0123456789abcdef01234567"  # a commit hash, for pinned actions
FIRST_COMMIT = "✨ feat: start the demo"


def hidden_which(cmd, mode=os.F_OK | os.X_OK, path=None):
    """shutil.which without gh and gitleaks: no test reaches GitHub or scans a history."""
    if Path(cmd).name in HIDDEN_TOOLS:
        return None
    return REAL_WHICH(cmd, mode, path)


@pytest.fixture(autouse=True, scope="session")
def hermetic(tmp_path_factory):
    """Git without the configuration of the machine, and neither gh nor gitleaks."""
    base: Path = tmp_path_factory.getbasetemp().resolve()
    with pytest.MonkeyPatch.context() as patch:
        for name in GIT_LOCATION:
            patch.delenv(name, raising=False)
        patch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        # ~/.config/git/ignore counts even without a configuration
        patch.setenv("XDG_CONFIG_HOME", str(base / "no-config"))
        # a folder of a test that is not a repository is not part of one above it
        patch.setenv("GIT_CEILING_DIRECTORIES", str(base))
        patch.setattr(shutil, "which", hidden_which)
        yield


def run_git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """The output of a git command in a repository of a test; AssertionError when it fails."""
    result = subprocess.run(
        ["git", *IDENTITY, *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env={**os.environ, **(env or {})},
    )
    if result.returncode != 0:
        message = f"git {' '.join(args)} failed: {result.stderr}"
        raise AssertionError(message)
    return result.stdout


def write_files(root: Path, files: dict[str, str | bytes]) -> None:
    """Write the files of a repository; bytes are written as they are."""
    for name, content in files.items():
        path: Path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # bytes: the line endings stay as written (write_text has no newline= before 3.10)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())


def build_repo(
    root: Path,
    files: dict[str, str | bytes],
    *,
    template: Path,
    message: str | None = None,
    git: bool = True,
) -> Path:
    """A folder with these files: a Git repository on main, with a commit of this message.

    Without a message the files stay untracked: the audit lists them all the same, and a
    repository without a commit takes 2 ms instead of 60. The repository is a copy of an
    empty one, which is faster than `git init`.
    """
    root.mkdir(parents=True, exist_ok=True)
    write_files(root=root, files=files)
    if git:
        shutil.copytree(template, root / ".git")
        if message is not None:
            run_git(root, "add", "-A")
            run_git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)
    return root


@pytest.fixture(scope="session")
def git_template(tmp_path_factory):
    """The .git folder of an empty repository on main, without hooks, to copy."""
    root: Path = tmp_path_factory.mktemp("template")
    run_git(root, "init", "-q", "-b", "main", "--template=")
    return root / ".git"


@pytest.fixture
def git():
    """run_git(root, *args): git in a repository of a test."""
    return run_git


@pytest.fixture
def make_repo(tmp_path, git_template):
    """make_repo(files, message=None, git=True): a new repository under tmp_path.

    With a message, the files are committed (tests of the history, of the index or of
    `git grep`); without, they stay untracked.
    """
    numbers = itertools.count()

    def make(
        files: dict[str, str | bytes],
        *,
        message: str | None = None,
        git: bool = True,
    ) -> Path:
        return build_repo(
            tmp_path / f"repo{next(numbers)}",
            files,
            template=git_template,
            message=message,
            git=git,
        )

    return make


@pytest.fixture
def repo_of():
    """repo_of(root, profile=..., github=..., since=...): what the checks of audit read."""

    def make(
        root: Path,
        *,
        profile: str = "core",
        github: kanon_reader.GitHub | None = None,
        since: str | None = None,
        exclude: tuple[str, ...] = (),
    ) -> kanon_reader.Repo:
        return kanon_reader.Repo(
            root=root, profile=profile, github=github, since=since, exclude=exclude
        )

    return make


@pytest.fixture
def outcome(repo_of):
    """outcome(root, rule_id, ...): (status, detail) of one rule of audit."""

    def check(root: Path, rule_id: str, **options: object) -> tuple[str, str]:
        return audit.CHECKS[rule_id](repo_of(root, **options))

    return check


class FakeGitHub(kanon_reader.GitHub):
    """GitHub answering from a table: {suffix of repos/OWNER/REPO: (status, data)}.

    "" is the repository itself; a command that is not `gh api GET` is looked up by
    its first two words ("pr list", "api graphql"), with its --state when the table
    has it ("issue list open").
    """

    def __init__(
        self, answers: dict[str, tuple[int, object]], name: str = "owner/demo"
    ) -> None:
        super().__init__(name=name, root=Path())
        self.answers: dict[str, tuple[int, object]] = answers
        self.calls: list[tuple[str, ...]] = []

    def run(self, *args: str) -> tuple[int, object]:
        self.calls.append(args)
        if args[:3] == ("api", "--method", "GET"):
            key: str = args[3].removeprefix(f"repos/{self.name}").lstrip("/")
        else:
            key = " ".join(args[:2])
            if "--state" in args:
                state: str = args[args.index("--state") + 1]
                key = f"{key} {state}" if f"{key} {state}" in self.answers else key
        return self.answers.get(key, (404, "gh: Not Found (HTTP 404)"))


@pytest.fixture
def fake_github():
    """fake_github(answers): a GitHub that answers from a table, without gh."""
    return FakeGitHub


# --------------------------------------------------------------------------- the model

MAKEFILE = """\
.DEFAULT_GOAL := help
UV ?= uv
PRECOMMIT := $(UV) run pre-commit

.PHONY: help setup lint commits test coverage check clean update changelog notes \\
	release-check links github-settings rulesets rulesets-check audit

help: ## Show the targets
\t@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST)

setup: ## Install the tools and the hooks
\t$(UV) sync
\t$(PRECOMMIT) install --install-hooks

lint: ## Run every hook on every file
\t$(PRECOMMIT) run --all-files

commits: ## Check the commit messages of the branch
\tpython3 tools/commit_msg.py --range origin/main..HEAD

test: ## Run the tests
\t$(UV) run pytest

coverage: ## Run the tests and measure their coverage
\t$(UV) run pytest --cov $(COVERAGE_ARGS)

check: lint commits test ## Run what CI runs

clean: ## Remove what the tools leave behind
\trm -rf .pytest_cache .ruff_cache

update: ## Update the locked versions
\t$(UV) lock --upgrade

changelog: ## Check the changelog
\tpython3 tools/changelog.py check

notes: ## Print the notes of a release
\tpython3 tools/changelog.py notes $(VERSION)

release-check: ## Check that HEAD can be tagged
\tpython3 tools/changelog.py release-check $(VERSION)

links: ## Check the links of the documents
\tlychee --offline .

github-settings: ## Apply the settings of GitHub
\tgh api -X PATCH repos/{owner}/{repo} -F allow_rebase_merge=false -F allow_update_branch=true -F delete_branch_on_merge=true
\tgh api -X PATCH repos/{owner}/{repo} -f 'security_and_analysis[secret_scanning][status]=enabled'
\tgh api -X PUT repos/{owner}/{repo}/vulnerability-alerts
\tgh api -X PUT repos/{owner}/{repo}/automated-security-fixes
\tgh api -X PUT repos/{owner}/{repo}/private-vulnerability-reporting
\tgh api -X PATCH repos/{owner}/{repo}/code-scanning/default-setup -f state=configured
\tgh api -X PUT repos/{owner}/{repo}/actions/permissions/workflow -f default_workflow_permissions=read
\tgh api -X PUT repos/{owner}/{repo}/actions/permissions -F enabled=true -F sha_pinning_required=true
\tgh api -X PUT repos/{owner}/{repo}/actions/permissions/fork-pr-contributor-approval -f approval_policy=all_external_contributors

rulesets: ## Apply the rulesets of .github/rulesets
\tgh api -X POST repos/{owner}/{repo}/rulesets --input .github/rulesets/main.json

rulesets-check: ## Compare the rulesets with GitHub
\tpython3 tools/kanon_audit.py --only GH-04 --github

audit: ## Check the repository against the rules of repo-kanon
\tpython3 tools/kanon_audit.py --fail-on must
"""

PRECOMMIT = f"""\
minimum_pre_commit_version: "4.0.0"
default_install_hook_types: [pre-commit, commit-msg, pre-push]
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: {PIN} # v6.0.0
    hooks:
      - id: check-yaml
      - id: check-toml
      - id: check-json
      - id: check-merge-conflict
      - id: check-case-conflict
      - id: check-illegal-windows-names
      - id: check-symlinks
      - id: destroyed-symlinks
      - id: check-executables-have-shebangs
      - id: check-shebang-scripts-are-executable
      - id: check-added-large-files
        args: [--maxkb=1024, --enforce-all]
      - id: detect-private-key
      - id: fix-byte-order-marker
      - id: end-of-file-fixer
      - id: trailing-whitespace
      - id: mixed-line-ending
        args: [--fix=lf]
  - repo: https://github.com/gitleaks/gitleaks
    rev: {PIN} # v8.28.0
    hooks:
      - id: gitleaks
  - repo: https://github.com/python-jsonschema/check-jsonschema
    rev: {PIN} # 0.34.0
    hooks:
      - id: check-github-workflows
      - id: check-github-workflows-require-timeout
      - id: check-dependabot
      - id: check-github-issue-forms
      - id: check-github-issue-config
  - repo: https://github.com/rhysd/actionlint
    rev: {PIN} # v1.7.7
    hooks:
      - id: actionlint
  - repo: https://github.com/zizmorcore/zizmor-pre-commit
    rev: {PIN} # v1.14.0
    hooks:
      - id: zizmor
  - repo: https://github.com/DavidAnson/markdownlint-cli2
    rev: {PIN} # v0.18.1
    hooks:
      - id: markdownlint-cli2
  - repo: local
    hooks:
      - id: ruff-format
        name: ruff format
        entry: uv run ruff format
        language: system
        types: [python]
      - id: ruff-check
        name: ruff check
        entry: uv run ruff check --fix
        language: system
        types: [python]
      - id: ty
        name: ty
        entry: uv run ty check
        language: system
        pass_filenames: false
      - id: changelog
        name: changelog
        entry: python3 tools/changelog.py check
        language: system
        pass_filenames: false
      - id: commit-msg
        name: commit message
        entry: python3 tools/commit_msg.py
        language: system
        stages: [commit-msg]
      - id: pytest
        name: pytest
        entry: uv run pytest
        language: system
        pass_filenames: false
        stages: [pre-push]
"""

CI = f"""\
name: CI

on:
  pull_request:
  push:
    branches: [main]
  workflow_dispatch:

permissions: {{}}

concurrency:
  group: ${{{{ github.workflow }}}}-${{{{ github.ref }}}}
  cancel-in-progress: ${{{{ github.event_name == 'pull_request' }}}}

env:
  UV_LOCKED: 1

jobs:
  lint:
    name: Lint
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@{PIN} # v5.0.0
        with:
          persist-credentials: false
          fetch-depth: 0
      - uses: astral-sh/setup-uv@{PIN} # v7.1.0
      - run: make lint
      - run: make commits
      - run: make audit
  test:
    name: Test
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@{PIN} # v5.0.0
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@{PIN} # v7.1.0
      - run: make coverage COVERAGE_ARGS="--cov-report=markdown-append:$GITHUB_STEP_SUMMARY"
  dependencies:
    name: Dependencies
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions:
      contents: read
    steps:
      - uses: actions/dependency-review-action@{PIN} # v4.8.0
        with:
          fail-on-severity: low
  ci:
    name: CI
    if: always()
    needs: [lint, test, dependencies]
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - run: test "${{{{ contains(needs.*.result, 'failure') }}}}" = false
"""

LINKS = f"""\
name: Links

on:
  pull_request:
    paths: ["**/*.md"]
  schedule:
    - cron: "0 6 * * 1"
  workflow_dispatch:

permissions: {{}}

jobs:
  links:
    name: Links
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@{PIN} # v5.0.0
        with:
          persist-credentials: false
      - uses: lycheeverse/lychee-action@{PIN} # v2.6.1
        with:
          args: --offline .
"""

DEPENDABOT = """\
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule:
      interval: weekly
    cooldown:
      default-days: 7
    groups:
      actions:
        patterns: ["*"]
  - package-ecosystem: uv
    directory: /
    schedule:
      interval: weekly
    cooldown:
      default-days: 7
    groups:
      python:
        patterns: ["*"]
  - package-ecosystem: pre-commit
    directory: /
    schedule:
      interval: weekly
    cooldown:
      default-days: 7
    groups:
      hooks:
        patterns: ["*"]
"""

MAIN_RULESET = {
    "name": "main",
    "target": "branch",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
    "bypass_actors": [
        {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}
    ],
    "rules": [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "required_signatures"},
        {
            "type": "pull_request",
            "parameters": {"allowed_merge_methods": ["merge", "squash"]},
        },
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [{"context": "CI", "integration_id": 15368}],
            },
        },
    ],
}

RELEASE_TAGS_RULESET = {
    "name": "release tags",
    "target": "tag",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
    "bypass_actors": [],
    "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "update"}],
}

MODEL: dict[str, str] = {
    ".gitignore": ".DS_Store\nThumbs.db\n.idea/\n.vscode/\n*.swp\n.env\n.venv/\n__pycache__/\n",
    ".gitattributes": "* text=auto eol=lf\nuv.lock linguist-generated=true\n",
    ".editorconfig": "root = true\n\n[*]\nend_of_line = lf\ninsert_final_newline = true\n",
    ".python-version": "3.13\n",
    "pyproject.toml": """\
[project]
name = "demo"
version = "0.1.0"
description = "A demo project for the tests of repo-kanon"
requires-python = ">=3.13"
dependencies = []

[dependency-groups]
dev = ["pytest>=8"]

[tool.uv]
exclude-newer = "3 days"

[tool.ruff.lint]
select = ["E", "F", "PGH"]

[tool.pytest.ini_options]
addopts = ["--strict-config", "--strict-markers"]
filterwarnings = ["error"]

[tool.coverage.run]
branch = true
""",
    "uv.lock": "version = 1\n",
    "src/demo/__init__.py": '"""A demo."""\n',
    "tests/test_demo.py": "def test_demo():\n    assert True\n",
    "tools/changelog.py": '"""Copied from repo-kanon (rule DOC-06)."""\n',
    "tools/commit_msg.py": '"""Copied from repo-kanon (rule FLOW-04)."""\n',
    "Makefile": MAKEFILE,
    ".pre-commit-config.yaml": PRECOMMIT,
    ".markdownlint-cli2.yaml": "config:\n  default: true\n",
    ".lychee.toml": "exclude_path = []\n",
    "README.md": """\
# demo

[![CI](https://github.com/owner/demo/actions/workflows/ci.yml/badge.svg)](https://github.com/owner/demo/actions/workflows/ci.yml)

A demo project.

![The demo at work](docs/assets/demo.svg)

## Quick start

```sh
make setup
```

## Documents

- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)

## License

MIT, see [LICENSE](LICENSE).
""",
    "LICENSE": "MIT License\n",
    "docs/assets/demo.svg": '<svg xmlns="http://www.w3.org/2000/svg"/>\n',
    "SUPPORT.md": "# Support\n\nAsk a question in the Discussions of the repository.\n",
    "CONTRIBUTING.md": """\
# Contributing

## Set up a machine

Install uv, then run `make setup`: it installs the pre-commit hooks.

## Commands

`make help` lists the commands; `make check` runs what CI runs.

## The path of a change

Open an issue, then a branch `feat/<what>`, then a pull request that closes the issue.
A person answers for every line, those written with an AI too.

## Commit messages

Commit messages follow Conventional Commits.

## Rulesets

The rulesets of `.github/rulesets/` protect the main branch.

## Security settings

Secret scanning is on.

## Dependencies

Dependabot updates the dependencies every week.

## Changelog and release

Each pull request adds a line to the changelog; a release is a tag.

## Troubleshooting

Run `make clean`.
""",
    "SECURITY.md": """\
# Security

## Scope

This policy covers the code of this repository.

## Supported versions

Only the latest release is supported.

## Report a weakness

Report it privately: https://github.com/owner/demo/security/advisories/new.
You get an answer within 3 business days.

## How the repository is protected

Rulesets protect the main branch, and every action is pinned.
""",
    "CODE_OF_CONDUCT.md": "# Code of conduct\n\nBe kind. Contact: conduct@example.com\n",
    "CHANGELOG.md": """\
# Changelog

## [Unreleased]

### Added

- The demo.

[Unreleased]: https://github.com/owner/demo/commits/main
""",
    "AGENTS.md": """\
# Agents

Run `make check` before you push. Every change starts with an issue, goes on a branch
`feat/<what>` and reaches main through a pull request that CI checks.
Commit messages follow Conventional Commits.

Ask before you merge, release, move a tag or change a setting or a ruleset; never bypass
a hook with --no-verify.
""",
    "CLAUDE.md": "@AGENTS.md\n",
    "docs/ARCHITECTURE.md": """\
# Architecture

## Goals

A demo.

## Non-goals

Nothing else.

## How it works

It does not.

## Repository layout

src/ and tests/.

## Quality gates

The hooks.

## CI/CD

GitHub Actions.

## Versions and releases

Tags.
""",
    "docs/adr/README.md": "# Decisions\n\n- [0001 Use make](0001-use-make.md)\n",
    "docs/adr/0001-use-make.md": """\
# 1. Use make

Status: accepted
Date: 2026-01-01

## Context

Many commands.

## Decision

One Makefile.

## Consequences

make help lists them.
""",
    ".github/CODEOWNERS": "* @owner\n",
    ".github/PULL_REQUEST_TEMPLATE.md": """\
## What changes

Closes #

## Checks

- [ ] `make check` passes
- [ ] A fixed bug has its test
- [ ] The changelog has a line
- [ ] I can explain every line; if an AI helped, I say where

## What no check covers

Nothing.

## Documentation

Nothing.
""",
    ".github/ISSUE_TEMPLATE/feature.yml": """\
name: Feature
description: Propose a change
labels: [enhancement]
body:
  - type: textarea
    attributes:
      label: Problem
    validations:
      required: true
  - type: textarea
    attributes:
      label: Proposal
  - type: textarea
    attributes:
      label: Done when
""",
    ".github/ISSUE_TEMPLATE/config.yml": """\
blank_issues_enabled: false
contact_links:
  - name: Security report
    url: https://github.com/owner/demo/security/advisories/new
    about: Report a weakness privately
""",
    ".github/dependabot.yml": DEPENDABOT,
    ".github/rulesets/main.json": json.dumps(MAIN_RULESET, indent=2) + "\n",
    ".github/workflows/ci.yml": CI,
    ".github/workflows/links.yml": LINKS,
    ".github/workflows/actions.lock": "{}\n",
}


@pytest.fixture
def model():
    """The files of a repository that follows every rule of the core profile it can.

    A Python project that builds no package and makes no release yet. The core rules it
    breaks: SEC-08 (nice, no Scorecard). Tests change a file or two to break one rule.
    """
    return dict(MODEL)


def changed(
    files: dict[str, str], changes: dict[str, object]
) -> dict[str, str | bytes]:
    """The files with these changes: a text replaces a file, None removes it, and
    (old, new) or a list of them replaces text inside it (old must be there)."""
    result: dict[str, str | bytes] = dict(files)
    for name, change in changes.items():
        if change is None:
            result.pop(name, None)
        elif isinstance(change, (str, bytes)):
            result[name] = change
        else:
            pairs = change if isinstance(change, list) else [change]
            text = result[name]
            for old, new in pairs:
                if not isinstance(text, str) or old not in text:
                    message = f"{old!r} is not in {name}"
                    raise AssertionError(message)
                text = text.replace(old, new)
            result[name] = text
    return result


@pytest.fixture
def model_with(make_repo, model):
    """model_with(changes, message=None): a repository of the model with a few changes.

    A text replaces a file, None removes it, (old, new) or a list of them changes it.
    """

    def make(changes: dict[str, object], *, message: str | None = None) -> Path:
        return make_repo(changed(model, changes), message=message)

    return make


@pytest.fixture(scope="session")
def model_root(tmp_path_factory, git_template):
    """The model, committed once for the tests that only read it."""
    return build_repo(
        tmp_path_factory.mktemp("model") / "demo",
        dict(MODEL),
        template=git_template,
        message=FIRST_COMMIT,
    )


@pytest.fixture
def release_tags_ruleset():
    """The ruleset of the release tags, as text."""
    return json.dumps(RELEASE_TAGS_RULESET, indent=2) + "\n"


@pytest.fixture
def pin():
    """A commit hash to pin actions to."""
    return PIN


@pytest.fixture(scope="session")
def project():
    """The root of this repository."""
    return PROJECT


@pytest.fixture(scope="session")
def evals():
    """The folder of the eval cases."""
    return EVALS
