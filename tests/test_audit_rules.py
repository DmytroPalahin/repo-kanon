"""The rules of audit.py, a passing and a failing case each, on synthetic repositories.

The model of conftest.py follows every rule it can; each failing case changes a file
or two of it. Rules of the history and of GitHub have their own modules.
"""

from __future__ import annotations

import json
import textwrap

import pytest

import audit
import kanon_reader

PIN = "0123456789abcdef0123456789abcdef01234567"
# assembled, so that the hooks that look for keys do not stop at this file
PRIVATE_KEY = (
    "-----BEGIN " + "RSA PRIVATE KEY-----\nabc\n-----END " + "RSA PRIVATE KEY-----\n"
)

PASSING_IN_THE_MODEL = [
    *("LAY-01", "LAY-02", "LAY-03", "LAY-04", "LAY-05", "LAY-06", "LAY-08"),
    *("LAY-09", "LAY-11", "LAY-12"),
    *("QA-01", "QA-02", "QA-03", "QA-04", "QA-05", "QA-06", "QA-07", "QA-08"),
    *("QA-09", "QA-11", "QA-12", "QA-13", "QA-14"),
    *("TST-01", "TST-02", "TST-04", "TST-07", "TST-08", "TST-09", "TST-10"),
    *("TST-11", "TST-12"),
    *("DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-07"),
    *("DOC-08", "DOC-09", "DOC-10", "DOC-11", "DOC-12", "DOC-13", "DOC-15"),
    *("DOC-16", "DOC-17", "DOC-18"),
    *("FLOW-01", "FLOW-04", "FLOW-05", "FLOW-08", "FLOW-09", "FLOW-13"),
    *("CI-01", "CI-02", "CI-03", "CI-04", "CI-05", "CI-06", "CI-07", "CI-08"),
    *("CI-09", "CI-10"),
    *("SEC-01", "SEC-02", "SEC-03", "SEC-04", "SEC-10", "SEC-13"),
    "SEC-15",
    *("GH-04", "GH-18"),
]


@pytest.mark.parametrize("rule", PASSING_IN_THE_MODEL)
def test_the_model_passes(outcome, model_root, rule):
    status, detail = outcome(model_root, rule, profile="strict")
    assert status == "pass", detail


SKIPPED_IN_THE_MODEL = [
    ("LAY-07", "the code reads no environment variable"),
    ("QA-10", "no shell script"),
    ("TST-03", "not a package"),
    ("TST-06", "the project builds no package"),
    ("DOC-14", "the README exists in one language"),
    ("FLOW-10", "the project makes no release"),
    ("FLOW-11", "the project makes no release"),
    ("FLOW-12", "the project makes no release"),
    ("CI-11", "the project makes no release"),
    ("CI-12", "the project makes no release and publishes nothing"),
    ("CI-13", "no workflow calls an action of its own repository"),
    ("CI-14", "no container, service or docker:// action"),
    ("CI-15", "no workflow runs an agent"),
    ("SEC-05", "the project publishes no file"),
    ("SEC-06", "nothing is published to PyPI or npm"),
    ("SEC-07", "no job publishes to a registry from an environment"),
    ("SEC-09", "no workflow uses a secret"),
    ("SEC-11", "the project publishes no file"),
    ("SEC-14", "nothing is published to PyPI or npm"),
    ("GH-05", "the project makes no release"),
    ("GH-14", "the project makes no release"),
]


@pytest.mark.parametrize(("rule", "reason"), SKIPPED_IN_THE_MODEL)
def test_the_model_skips_what_does_not_apply(outcome, model_root, rule, reason):
    status, detail = outcome(model_root, rule, profile="strict")
    assert status == "skip"
    assert reason in detail


def unpin(text: str) -> tuple[str, str]:
    """The change that turns the first pinned checkout into a tag."""
    return (f"actions/checkout@{PIN} # v5.0.0", "actions/checkout@v5")


FAILING = [
    # structure
    pytest.param(
        "LAY-01", {"main.py": "print()\n"}, "code at the root: main.py", id="LAY-01"
    ),
    pytest.param(
        "LAY-02",
        {".gitignore": "__pycache__/\n.venv/\n"},
        "nothing for the operating system",
        id="LAY-02 os",
    ),
    pytest.param(
        "LAY-02", {".gitignore": None}, ".gitignore is missing", id="LAY-02 missing"
    ),
    pytest.param(
        "LAY-03",
        {".gitattributes": "uv.lock linguist-generated\n"},
        "no line '* text=auto eol=lf'",
        id="LAY-03 eol",
    ),
    pytest.param(
        "LAY-03",
        {".gitattributes": "* text=auto eol=lf\n"},
        "uv.lock is not marked linguist-generated",
        id="LAY-03 lock",
    ),
    pytest.param(
        "LAY-03",
        {".gitattributes": None},
        ".gitattributes is missing",
        id="LAY-03 missing",
    ),
    pytest.param(
        "LAY-04",
        {".editorconfig": "[*]\nend_of_line = lf\n"},
        "no 'root = true'",
        id="LAY-04 root",
    ),
    pytest.param(
        "LAY-04",
        {
            ".editorconfig": "root = true\n[*]\nindent_size = 4\n[*.md]\nend_of_line = lf\n"
        },
        "the [*] section does not set end_of_line = lf",
        id="LAY-04 lf",
    ),
    pytest.param(
        "LAY-05", {".python-version": None}, "no .python-version", id="LAY-05 runtime"
    ),
    pytest.param("LAY-05", {"uv.lock": None}, "no lock file", id="LAY-05 lock"),
    pytest.param(
        "LAY-06",
        {"deploy/.env.production": "SITE_PASSWORD=hunter2\n"},
        "named like a secret: deploy/.env.production",
        id="LAY-06 name",
    ),
    pytest.param(
        "LAY-06",
        {"deploy/id_ed25519": "key\n"},
        "named like a secret: deploy/id_ed25519",
        id="LAY-06 ssh key",
    ),
    pytest.param(
        "LAY-06",
        {"src/demo/key.txt": PRIVATE_KEY},
        "a private key in: src/demo/key.txt",
        id="LAY-06 private key",
    ),
    pytest.param(
        "LAY-06",
        {"data/big.bin": b"\0" * (kanon_reader.MAX_FILE + 1)},
        "over 1 MB: data/big.bin (1024 KB)",
        id="LAY-06 large",
    ),
    pytest.param(
        "LAY-08",
        {"docs/ARCHITECTURE.md": None},
        "docs/ARCHITECTURE.md is missing",
        id="LAY-08 missing",
    ),
    pytest.param(
        "LAY-08",
        {"docs/ARCHITECTURE.md": ("## Non-goals", "## Limits")},
        "no section about non-goals",
        id="LAY-08 part",
    ),
    pytest.param(
        "LAY-09",
        {"docs/adr/0001-use-make.md": None},
        "docs/adr/ holds no record",
        id="LAY-09 none",
    ),
    pytest.param(
        "LAY-09",
        {
            "docs/adr/0003-later.md": "Status: x\nDate: y\n## Context\n## Decision\n## Consequences\n"
        },
        "not numbered from 0001 without a gap",
        id="LAY-09 gap",
    ),
    pytest.param(
        "LAY-09",
        {"docs/adr/0001-use-make.md": ("## Consequences", "## Then")},
        "0001-use-make.md has no Consequences",
        id="LAY-09 part",
    ),
    pytest.param(
        "LAY-09",
        {"docs/adr/README.md": "# Decisions\n"},
        "the index does not list 0001-use-make.md",
        id="LAY-09 index",
    ),
    pytest.param(
        "LAY-11",
        {
            ".editorconfig": "root = true\n\n[*]\nend_of_line = lf\n\n[vendor/**]\nindent_style = unset\n"
        },
        ".gitattributes does not name vendor",
        id="LAY-11",
    ),
    pytest.param(
        "LAY-12", {"AGENTS.md": None}, "AGENTS.md is missing", id="LAY-12 missing"
    ),
    pytest.param(
        "LAY-12",
        {"AGENTS.md": "# Agents\n\nBe careful.\n"},
        "names no command that runs the checks",
        id="LAY-12 commands",
    ),
    # quality
    pytest.param(
        "QA-01",
        {"Makefile": (".DEFAULT_GOAL := help\n", ".DEFAULT_GOAL := check\n")},
        "`make` alone does not print the help",
        id="QA-01 default",
    ),
    pytest.param(
        "QA-01",
        {"Makefile": ("clean: ## Remove what the tools leave behind", "clean:")},
        "targets without '## description': clean",
        id="QA-01 description",
    ),
    pytest.param("QA-01", {"Makefile": None}, "no Makefile", id="QA-01 missing"),
    pytest.param(
        "QA-02",
        {"Makefile": ("check: lint commits test", "check: lint commits")},
        "`make check` does not run `make test`",
        id="QA-02 check",
    ),
    pytest.param(
        "QA-02",
        {"Makefile": ("update: ##", "upgrade: ##")},
        "no target update",
        id="QA-02 target",
    ),
    pytest.param(
        "QA-02",
        {
            ".github/workflows/ci.yml": [
                ("make lint", "uv run pre-commit run --all-files"),
                ("make coverage", "uv run pytest"),
            ]
        },
        "CI does not call `make lint`; CI does not call `make test`",
        id="QA-02 CI",
    ),
    pytest.param(
        "QA-03", {"Makefile": ("audit: ##", "kanon: ##")}, "no target audit", id="QA-03"
    ),
    pytest.param(
        "QA-04",
        {"README.md": ("make setup", "make setup deploy")},
        "make deploy (README.md)",
        id="QA-04",
    ),
    pytest.param(
        "QA-05",
        {
            ".pre-commit-config.yaml": (
                "[pre-commit, commit-msg, pre-push]",
                "[pre-commit]",
            )
        },
        "default_install_hook_types lacks commit-msg; default_install_hook_types lacks pre-push",
        id="QA-05 kinds",
    ),
    pytest.param(
        "QA-05",
        {".pre-commit-config.yaml": None},
        ".pre-commit-config.yaml is missing",
        id="QA-05 missing",
    ),
    pytest.param(
        "QA-06",
        {".pre-commit-config.yaml": ("args: [--fix=lf]", "args: []")},
        "mixed-line-ending lacks --fix=lf",
        id="QA-06 args",
    ),
    pytest.param(
        "QA-06",
        {".pre-commit-config.yaml": ("      - id: check-json\n", "")},
        "no hook check-json",
        id="QA-06 hook",
    ),
    pytest.param(
        "QA-06",
        {".pre-commit-config.yaml": ("--maxkb=1024, ", "")},
        "check-added-large-files lacks --maxkb=1024 --enforce-all",
        id="QA-06 size",
    ),
    pytest.param(
        "QA-07",
        {".pre-commit-config.yaml": ("- id: gitleaks", "- id: leaks")},
        "no hook searches for secrets",
        id="QA-07",
    ),
    pytest.param(
        "QA-08",
        {".pre-commit-config.yaml": ("      - id: check-dependabot\n", "")},
        "no hook check-dependabot",
        id="QA-08",
    ),
    pytest.param(
        "QA-09",
        {".pre-commit-config.yaml": ("- id: zizmor", "- id: other")},
        "no zizmor hook",
        id="QA-09",
    ),
    pytest.param(
        "QA-10",
        {"scripts/deploy.sh": "#!/bin/sh\necho\n"},
        "no shellcheck hook for scripts/deploy.sh",
        id="QA-10 suffix",
    ),
    pytest.param(
        "QA-10",
        {"scripts/deploy": "#!/usr/bin/env bash\necho\n"},
        "no shellcheck hook for scripts/deploy",
        id="QA-10 shebang",
    ),
    pytest.param(
        "QA-11",
        {".markdownlint-cli2.yaml": None},
        "no .markdownlint-cli2.yaml",
        id="QA-11",
    ),
    pytest.param(
        "QA-12",
        {
            ".pre-commit-config.yaml": (
                "  - repo: local\n    hooks:\n      - id: ruff-format\n        name: ruff format\n        entry: uv run ruff format\n",
                f"  - repo: https://github.com/astral-sh/ruff-pre-commit\n    rev: {PIN} # v0.14.0\n    hooks:\n      - id: ruff-format\n  - repo: local\n    hooks:\n",
            )
        },
        "ruff-format runs from https://github.com/astral-sh/ruff-pre-commit, not from the lock file",
        id="QA-12 remote",
    ),
    pytest.param(
        "QA-12",
        {".pre-commit-config.yaml": ("entry: uv run ty check", "entry: ty check")},
        "ty runs from local, not from the lock file",
        id="QA-12 not locked",
    ),
    pytest.param(
        "QA-12",
        {
            ".pre-commit-config.yaml": (
                "- id: ty\n        name: ty\n        entry: uv run ty check",
                "- id: types\n        name: types\n        entry: uv run echo",
            )
        },
        "no type checker hook (python)",
        id="QA-12 missing",
    ),
    pytest.param(
        "QA-13",
        {".pre-commit-config.yaml": ("stages: [pre-push]", "stages: [pre-commit]")},
        "pytest does not have stages: [pre-push]",
        id="QA-13 stage",
    ),
    pytest.param(
        "QA-13",
        {
            ".pre-commit-config.yaml": (
                "id: pytest\n        name: pytest\n        entry: uv run pytest",
                "id: unit\n        name: unit\n        entry: uv run echo",
            )
        },
        "no hook runs the tests before a push",
        id="QA-13 missing",
    ),
    pytest.param(
        "QA-14",
        {"pyproject.toml": ('select = ["E", "F", "PGH"]', 'select = ["E", "F"]')},
        "Ruff does not select PGH",
        id="QA-14 ruff",
    ),
    # tests
    pytest.param(
        "TST-01",
        {"tests/test_demo.py": None},
        "no test file (tests/)",
        id="TST-01 file",
    ),
    pytest.param(
        "TST-01",
        {
            "Makefile": [
                ("test: ##", "tests: ##"),
                ("check: lint commits test", "check: lint commits tests"),
            ]
        },
        "no target test",
        id="TST-01 target",
    ),
    pytest.param(
        "TST-02",
        {"pyproject.toml": ("branch = true", "branch = false")},
        "[tool.coverage.run] does not set branch = true",
        id="TST-02 branch",
    ),
    pytest.param(
        "TST-02",
        {
            ".github/workflows/ci.yml": (
                ' COVERAGE_ARGS="--cov-report=markdown-append:$GITHUB_STEP_SUMMARY"',
                "",
            )
        },
        "CI does not write the coverage into the summary of the run",
        id="TST-02 summary",
    ),
    pytest.param(
        "TST-04",
        {".github/PULL_REQUEST_TEMPLATE.md": ("- [ ] A fixed bug has its test\n", "")},
        "the template has no checklist line about tests",
        id="TST-04 line",
    ),
    pytest.param(
        "TST-04",
        {".github/PULL_REQUEST_TEMPLATE.md": None},
        "no template of a pull request",
        id="TST-04 missing",
    ),
    pytest.param(
        "TST-07",
        {
            "pyproject.toml": (
                'filterwarnings = ["error"]',
                'filterwarnings = ["default"]',
            )
        },
        'filterwarnings does not start with "error"',
        id="TST-07 warnings",
    ),
    pytest.param(
        "TST-07",
        {"pyproject.toml": ('"--strict-config", ', "")},
        "pytest is not strict",
        id="TST-07 strict",
    ),
    pytest.param(
        "TST-08",
        {".github/rulesets/main.json": ('"context": "CI"', '"context": "Build"')},
        "requires 'Build', which no job of CI is named",
        id="TST-08 job",
    ),
    pytest.param(
        "TST-08",
        {
            ".github/workflows/ci.yml": (
                "  pull_request:\n",
                "  pull_request:\n    paths: [src/**]\n",
            )
        },
        "CI does not run on every pull request",
        id="TST-08 paths",
    ),
    pytest.param(
        "TST-08",
        {".github/workflows/ci.yml": ("      - run: make audit\n", "")},
        "true today, but nothing keeps it",
        id="TST-08 kept",
    ),
    pytest.param(
        "TST-08",
        {
            ".github/rulesets/main.json": (
                '"enforcement": "active"',
                '"enforcement": "evaluate"',
            )
        },
        ".github/rulesets/main.json is not active",
        id="TST-08 active",
    ),
    pytest.param(
        "TST-09",
        {".github/workflows/links.yml": unpin("")},
        ".github/workflows/links.yml:20 actions/checkout@v5",
        id="TST-09",
    ),
    pytest.param(
        "TST-10",
        {".github/PULL_REQUEST_TEMPLATE.md": ("## What no check covers", "## Gaps")},
        "the template has no part what no check covers",
        id="TST-10",
    ),
    pytest.param(
        "TST-11",
        {"README.md": ("[LICENSE](LICENSE)", "[LICENSE](LICENCE.txt)")},
        "README.md:22 links to LICENCE.txt, which does not exist",
        id="TST-11 file",
    ),
    pytest.param(
        "TST-11",
        {"README.md": ("(CONTRIBUTING.md)", "(CONTRIBUTING.md#nowhere)")},
        "links to #nowhere, which is no heading of CONTRIBUTING.md",
        id="TST-11 anchor",
    ),
    pytest.param(
        "TST-12",
        {"tools/changelog.py": "print()\n"},
        "no test of the tool of the changelog; no test of the tool of the commit messages",
        id="TST-12",
    ),
    # documents
    pytest.param(
        "DOC-01", {"README.md": None}, "README.md is missing", id="DOC-01 missing"
    ),
    pytest.param(
        "DOC-01",
        {"README.md": "Nothing here.\n"},
        "no title; no link to CONTRIBUTING.md; does not name the license",
        id="DOC-01 parts",
    ),
    pytest.param(
        "DOC-01",
        {
            "pyproject.toml": (
                "dependencies = []",
                'dependencies = []\n[project.scripts]\ndemo = "demo:main"',
            ),
            "README.md": ("## Quick start", "## Overview"),
        },
        "no quick start",
        id="DOC-01 runnable",
    ),
    pytest.param("DOC-02", {"LICENSE": None}, "no LICENSE file", id="DOC-02"),
    pytest.param(
        "DOC-15",
        {"README.md": ("![The demo at work](docs/assets/demo.svg)", "")},
        "no picture before the first ## heading",
        id="DOC-15 picture",
    ),
    pytest.param(
        "DOC-15",
        {"README.md": ("![The demo at work]", "![]")},
        "a picture without alt text: docs/assets/demo.svg",
        id="DOC-15 alt",
    ),
    pytest.param(
        "DOC-15",
        {
            "README.md": (
                "actions/workflows/ci.yml/badge.svg",
                "actions/workflows/old.yml/badge.svg",
            )
        },
        "no badge of a workflow before the first ## heading",
        id="DOC-15 badge",
    ),
    pytest.param(
        "DOC-15",
        {"README.md": ("# demo\n", "# demo\n\n## Intro\n")},
        "no picture before the first ## heading",
        id="DOC-15 below a section",
    ),
    pytest.param(
        "DOC-16",
        {"SUPPORT.md": None},
        "no SUPPORT.md in .github/, at the root or in docs/",
        id="DOC-16 missing",
    ),
    pytest.param(
        "DOC-16",
        {"SUPPORT.md": "# Support\n\nNone.\n"},
        "SUPPORT.md does not say where a question goes",
        id="DOC-16 no answer",
    ),
    pytest.param(
        "DOC-17",
        {".github/contributing.md": "# Contributing\n"},
        "more than one copy: .github/contributing.md and CONTRIBUTING.md",
        id="DOC-17",
    ),
    pytest.param(
        "DOC-03",
        {"CONTRIBUTING.md": ("## Troubleshooting", "## Help")},
        "says nothing of troubleshooting",
        id="DOC-03",
    ),
    pytest.param(
        "DOC-04",
        {"SECURITY.md": ("within 3 business days", "soon")},
        "does not give the delay of the first answer",
        id="DOC-04",
    ),
    pytest.param(
        "DOC-05",
        {"CODE_OF_CONDUCT.md": "# Code of conduct\n\nBe kind.\n"},
        "the code of conduct names no contact",
        id="DOC-05 contact",
    ),
    pytest.param(
        "DOC-05",
        {"CODE_OF_CONDUCT.md": None},
        "CODE_OF_CONDUCT.md is missing",
        id="DOC-05 missing",
    ),
    pytest.param(
        "DOC-06",
        {"CHANGELOG.md": ("## [Unreleased]", "## Unreleased")},
        "'## Unreleased' is not a section heading",
        id="DOC-06 format",
    ),
    pytest.param(
        "DOC-06",
        {
            ".pre-commit-config.yaml": (
                "- id: changelog\n        name: changelog\n        entry: python3 tools/changelog.py check",
                "- id: notes\n        name: notes\n        entry: python3 tools/notes.py",
            )
        },
        "no hook and no CI job validates it",
        id="DOC-06 checked",
    ),
    pytest.param(
        "DOC-07",
        {".github/ISSUE_TEMPLATE/config.yml": "blank_issues_enabled: true\n"},
        "blank issues are enabled; no contact link sends a security report",
        id="DOC-07 config",
    ),
    pytest.param(
        "DOC-07",
        {
            ".github/ISSUE_TEMPLATE/feature.yml": None,
            ".github/ISSUE_TEMPLATE/config.yml": None,
        },
        "no issue form (.github/ISSUE_TEMPLATE/*.yml); no .github/ISSUE_TEMPLATE/config.yml",
        id="DOC-07 none",
    ),
    pytest.param(
        "DOC-08",
        {
            ".github/ISSUE_TEMPLATE/feature.yml": (
                "      label: Done when\n",
                "      label: Done when\n    validations:\n      required: true\n",
            )
        },
        "feature.yml requires done when; of the three, only Problem is required",
        id="DOC-08 required",
    ),
    pytest.param(
        "DOC-08",
        {
            ".github/ISSUE_TEMPLATE/feature.yml": (
                "      required: true\n",
                "      required: false\n",
            )
        },
        "feature.yml does not require Problem",
        id="DOC-08 problem",
    ),
    pytest.param(
        "DOC-08",
        {".github/ISSUE_TEMPLATE/feature.yml": ("label: Proposal", "label: Idea")},
        "feature.yml has no proposal",
        id="DOC-08 missing",
    ),
    pytest.param(
        "DOC-09",
        {".github/PULL_REQUEST_TEMPLATE.md": ("Closes #", "Fixes")},
        "no 'Closes #' line",
        id="DOC-09",
    ),
    pytest.param(
        "DOC-11",
        {".github/CODEOWNERS": "/docs/ @owner\n"},
        ".github/CODEOWNERS has no rule '* @owner'",
        id="DOC-11 rule",
    ),
    pytest.param(
        "DOC-11", {".github/CODEOWNERS": None}, "no CODEOWNERS", id="DOC-11 missing"
    ),
    pytest.param(
        "DOC-12",
        {".github/workflows/links.yml": ('  schedule:\n    - cron: "0 6 * * 1"\n', "")},
        "links.yml does not run on pull requests and on a schedule",
        id="DOC-12 schedule",
    ),
    pytest.param(
        "DOC-12",
        {".lychee.toml": None, ".github/workflows/links.yml": None},
        "no .lychee.toml; no workflow runs lychee",
        id="DOC-12 missing",
    ),
    pytest.param(
        "DOC-13",
        {"docs/ARCHITECTURE.md": ("## Goals", "## \u2699\ufe0f Goals")},
        "U+FE0F in the headings of docs/ARCHITECTURE.md:3",
        id="DOC-13",
    ),
    pytest.param(
        "DOC-14",
        {"README.fr.md": "# demo\n\n[English](README.md)\n"},
        "README.fr.md does not have the headings of README.md",
        id="DOC-14 headings",
    ),
    # workflow
    pytest.param(
        "FLOW-08",
        {".github/PULL_REQUEST_TEMPLATE.md": ("- [ ] The changelog has a line\n", "")},
        "the template does not ask for the changelog line",
        id="FLOW-08",
    ),
    pytest.param(
        "FLOW-09",
        {
            ".github/rulesets/main.json": (
                '"strict_required_status_checks_policy": true',
                '"strict_required_status_checks_policy": false',
            )
        },
        "main.json does not require an up-to-date branch",
        id="FLOW-09 strict",
    ),
    pytest.param(
        "FLOW-09",
        {".github/rulesets/main.json": None},
        "no .github/rulesets/main.json",
        id="FLOW-09 missing",
    ),
    pytest.param(
        "FLOW-09",
        {
            ".github/rulesets/main.json": (
                '"type": "required_status_checks"',
                '"type": "required_linear_history"',
            )
        },
        "main.json requires no status check",
        id="FLOW-09 no check",
    ),
    pytest.param(
        "FLOW-13",
        {"AGENTS.md": ("never bypass\na hook with --no-verify", "never forget")},
        "AGENTS.md says nothing of not bypassing a check",
        id="FLOW-13",
    ),
    pytest.param(
        "FLOW-13", {"AGENTS.md": None}, "AGENTS.md is missing", id="FLOW-13 missing"
    ),
    # CI
    pytest.param(
        "CI-01",
        {
            ".github/workflows/ci.yml": (
                "  pull_request:\n",
                "  pull_request:\n    paths-ignore: [docs/**]\n",
            )
        },
        "ci.yml filters the paths of pull requests",
        id="CI-01 paths",
    ),
    pytest.param(
        "CI-01",
        {
            ".github/workflows/ci.yml": [
                ("branches: [main]", "branches: [develop]"),
                ("  workflow_dispatch:\n", ""),
            ]
        },
        "does not run on pushes to main; .github/workflows/ci.yml cannot be started by hand",
        id="CI-01 push",
    ),
    pytest.param(
        "CI-01",
        {".github/workflows/ci.yml": ("  pull_request:\n", "")},
        "ci.yml does not run on pull requests",
        id="CI-01 pull requests",
    ),
    pytest.param(
        "CI-02",
        {".github/workflows/links.yml": ("permissions: {}\n", "")},
        "links.yml does not start with permissions: {}",
        id="CI-02",
    ),
    pytest.param(
        "CI-03",
        {
            ".github/workflows/ci.yml": (
                "    timeout-minutes: 5\n    steps:\n      - run: test",
                "    steps:\n      - run: test",
            )
        },
        "ci.yml: job ci has no timeout-minutes",
        id="CI-03",
    ),
    pytest.param(
        "CI-04",
        {
            ".github/workflows/links.yml": (
                "          persist-credentials: false\n",
                "          fetch-depth: 1\n",
            )
        },
        "checkout keeps the token: .github/workflows/links.yml: links: actions/checkout@",
        id="CI-04",
    ),
    pytest.param(
        "CI-05",
        {
            ".github/workflows/ci.yml": (
                "needs: [lint, test, dependencies]",
                "needs: [lint, test]",
            )
        },
        "the job CI does not need dependencies",
        id="CI-05 needs",
    ),
    pytest.param(
        "CI-05",
        {
            ".github/workflows/ci.yml": [
                ("    if: always()\n", ""),
                ("contains(needs.*.result, 'failure')", "true"),
            ]
        },
        "the job CI does not run with if: always(); the job CI does not read needs.*.result",
        id="CI-05 always",
    ),
    pytest.param(
        "CI-05",
        {
            ".github/workflows/ci.yml": (
                "    name: CI\n    if",
                "    name: Gate\n    if",
            )
        },
        "no job named CI gathers the others",
        id="CI-05 gate",
    ),
    pytest.param(
        "CI-06",
        {
            ".github/workflows/ci.yml": (
                "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n",
                "  cancel-in-progress: true\n",
            )
        },
        "cancel-in-progress is not limited to pull requests",
        id="CI-06 cancel",
    ),
    pytest.param(
        "CI-06",
        {
            ".github/workflows/ci.yml": (
                "group: ${{ github.workflow }}-${{ github.ref }}",
                "group: ci",
            )
        },
        "CI has no concurrency group of github.workflow and github.ref",
        id="CI-06 group",
    ),
    pytest.param(
        "CI-07",
        {".github/workflows/ci.yml": ("      - run: make commits\n", "")},
        "CI does not check the commit messages (make commits)",
        id="CI-07 commits",
    ),
    pytest.param(
        "CI-07",
        {"Makefile": ("\t$(PRECOMMIT) run --all-files", "\t$(PRECOMMIT) run")},
        "CI does not run pre-commit run --all-files",
        id="CI-07 all files",
    ),
    pytest.param(
        "CI-08",
        {".github/workflows/ci.yml": ("  UV_LOCKED: 1\n", "  UV_PYTHON: 3.13\n")},
        "ci.yml runs uv without UV_LOCKED=1",
        id="CI-08",
    ),
    pytest.param(
        "CI-09",
        {
            ".github/workflows/ci.yml": (
                "      - run: make commits\n",
                '      - run: echo "${{ github.event.pull_request.title }}"\n',
            )
        },
        "a value of the event in a script: .github/workflows/ci.yml: lint: a step",
        id="CI-09 run",
    ),
    pytest.param(
        "CI-09",
        {
            ".github/workflows/ci.yml": (
                "      - run: make commits\n",
                f"      - uses: actions/github-script@{PIN} # v8.0.0\n        with:\n          script: console.log('${{{{ github.head_ref }}}}')\n",
            )
        },
        "lint: actions/github-script@",
        id="CI-09 script",
    ),
    pytest.param(
        "CI-10",
        {".github/workflows/ci.yml": ("  pull_request:\n", "  pull_request_target:\n")},
        "ci.yml runs on pull_request_target",
        id="CI-10 target",
    ),
    pytest.param(
        "CI-10",
        {
            ".github/workflows/links.yml": (
                "          args: --offline .\n",
                "          args: --offline .\n          allow-unsafe-pr-checkout: true\n",
            )
        },
        "links.yml sets allow-unsafe-pr-checkout",
        id="CI-10 unsafe",
    ),
    pytest.param(
        "CI-13",
        {
            ".github/workflows/links.yml": (
                "      - uses: lycheeverse",
                "      - uses: ./.github/actions/setup\n      - uses: lycheeverse",
            )
        },
        "called with ./ instead of $/: .github/workflows/links.yml:23",
        id="CI-13",
    ),
    pytest.param(
        "CI-14",
        {
            ".github/workflows/links.yml": (
                "    timeout-minutes: 10\n",
                "    timeout-minutes: 10\n    container: python:3.13\n    services:\n      db:\n        image: postgres:17@sha256:abc\n      cache: redis:7\n",
            )
        },
        "not pinned by digest: .github/workflows/links.yml: links (python:3.13); .github/workflows/links.yml: links.cache (redis:7)",
        id="CI-14",
    ),
    pytest.param(
        "CI-14",
        {
            ".github/workflows/links.yml": (
                "      - uses: lycheeverse",
                "      - uses: docker://alpine:3\n      - uses: lycheeverse",
            )
        },
        "links: docker://alpine:3 (docker://alpine:3)",
        id="CI-14 docker",
    ),
    pytest.param(
        "DOC-18",
        {"CONTRIBUTING.md": ("those written with an AI too", "their own too")},
        "CONTRIBUTING.md says nothing of AI",
        id="DOC-18 manual",
    ),
    pytest.param(
        "DOC-18",
        {
            ".github/PULL_REQUEST_TEMPLATE.md": (
                "- [ ] I can explain every line; if an AI helped, I say where\n",
                "",
            )
        },
        "the template of a pull request does not ask about AI",
        id="DOC-18 template",
    ),
    # security
    pytest.param(
        "SEC-01",
        {".github/workflows/links.yml": unpin("")},
        "not pinned to a commit: .github/workflows/links.yml:20 actions/checkout@v5; run scripts/pin_actions.py",
        id="SEC-01 tag",
    ),
    pytest.param(
        "SEC-01",
        {
            ".github/workflows/links.yml": (
                f"actions/checkout@{PIN} # v5.0.0",
                f"actions/checkout@{PIN}",
            )
        },
        ".github/workflows/links.yml:20 has no version comment (# vX.Y.Z)",
        id="SEC-01 comment",
    ),
    pytest.param(
        "SEC-01",
        {
            ".github/actions/setup/action.yml": "runs:\n  using: composite\n  steps:\n    - uses: astral-sh/setup-uv@main\n"
        },
        ".github/actions/setup/action.yml:4 astral-sh/setup-uv@main",
        id="SEC-01 action",
    ),
    pytest.param(
        "SEC-02",
        {".github/workflows/actions.lock": None},
        "no .github/workflows/actions.lock",
        id="SEC-02",
    ),
    pytest.param(
        "SEC-03",
        {".github/dependabot.yml": None},
        "no .github/dependabot.yml",
        id="SEC-03 missing",
    ),
    pytest.param(
        "SEC-03",
        {
            ".github/dependabot.yml": (
                "default-days: 7\n    groups:\n      python",
                "default-days: 3\n    groups:\n      python",
            )
        },
        "uv has no cooldown.default-days of 7 or more",
        id="SEC-03 cooldown",
    ),
    pytest.param(
        "SEC-03",
        {
            ".github/dependabot.yml": (
                "      default-days: 7\n    groups:\n      hooks",
                "      default-days: 7\n      semver-major-days: 30\n    groups:\n      hooks",
            )
        },
        "pre-commit sets semver-*-days, which it does not support",
        id="SEC-03 semver",
    ),
    pytest.param(
        "SEC-03",
        {".github/dependabot.yml": ("package-ecosystem: uv", "package-ecosystem: pip")},
        "no entry for uv",
        id="SEC-03 ecosystem",
    ),
    pytest.param(
        "SEC-03",
        {
            ".github/dependabot.yml": [
                (
                    '    schedule:\n      interval: weekly\n    cooldown:\n      default-days: 7\n    groups:\n      actions:\n        patterns: ["*"]\n',
                    "",
                )
            ]
        },
        "github-actions has no schedule; github-actions has no cooldown.default-days of 7 or more; github-actions has no group",
        id="SEC-03 entry",
    ),
    pytest.param(
        "SEC-04",
        {
            ".github/workflows/ci.yml": (
                "          fail-on-severity: low\n",
                "          comment-summary-in-pr: always\n",
            )
        },
        "dependencies does not set fail-on-severity",
        id="SEC-04 severity",
    ),
    pytest.param(
        "SEC-04",
        {
            ".github/workflows/ci.yml": (
                "needs: [lint, test, dependencies]",
                "needs: [lint, test]",
            )
        },
        "the job CI does not wait for dependencies",
        id="SEC-04 gate",
    ),
    pytest.param(
        "SEC-04",
        {
            ".github/workflows/ci.yml": (
                "actions/dependency-review-action",
                "actions/review",
            )
        },
        "CI does not run actions/dependency-review-action",
        id="SEC-04 missing",
    ),
    pytest.param("SEC-08", {}, "no workflow runs ossf/scorecard-action", id="SEC-08"),
    pytest.param(
        "SEC-09",
        {
            ".github/workflows/links.yml": (
                "permissions: {}\n",
                "permissions: {}\n\nenv:\n  TOKEN: ${{ secrets.LYCHEE_TOKEN }}\n",
            )
        },
        "links.yml: the workflow gives a secret to every step",
        id="SEC-09 workflow env",
    ),
    pytest.param(
        "SEC-09",
        {
            ".github/workflows/links.yml": (
                "    timeout-minutes: 10\n",
                "    timeout-minutes: 10\n    env:\n      TOKEN: ${{ secrets.LYCHEE_TOKEN }}\n",
            )
        },
        "links.yml: job links gives a secret to every step",
        id="SEC-09 job env",
    ),
    pytest.param(
        "SEC-09",
        {
            ".github/workflows/links.yml": (
                "          args: --offline .\n",
                "          args: --offline .\n          password: hunter2\n          token: ${{ secrets.LYCHEE_TOKEN }}\n",
            )
        },
        "links.yml writes a password",
        id="SEC-09 password",
    ),
    pytest.param(
        "SEC-10",
        {".pre-commit-config.yaml": (f"rev: {PIN} # v8.28.0", "rev: v8.28.0")},
        "not frozen: rev v8.28.0",
        id="SEC-10 tag",
    ),
    pytest.param(
        "SEC-10",
        {".pre-commit-config.yaml": (f"rev: {PIN} # v8.28.0", f"rev: {PIN}")},
        f"not frozen: rev {PIN}",
        id="SEC-10 comment",
    ),
    pytest.param(
        "SEC-10",
        {".pre-commit-config.yaml": None},
        ".pre-commit-config.yaml is missing",
        id="SEC-10 missing",
    ),
    # GitHub settings kept in files
    pytest.param(
        "GH-04",
        {".github/rulesets/main.json": ('"squash"', '"rebase"')},
        "main.json allows rebase merges",
        id="GH-04 rebase",
    ),
    pytest.param(
        "GH-04",
        {".github/rulesets/main.json": ('"actor_id": 5', '"actor_id": 1')},
        "main.json lets someone bypass it beyond the admin role",
        id="GH-04 bypass",
    ),
    pytest.param(
        "GH-04",
        {
            ".github/rulesets/main.json": [
                ('"integration_id": 15368', '"integration_id": 1'),
                ('"~DEFAULT_BRANCH"', '"refs/heads/dev"'),
            ]
        },
        "main.json does not target the default branch; main.json does not require the check CI from GitHub Actions (15368)",
        id="GH-04 check",
    ),
    pytest.param(
        "GH-04",
        {
            ".github/rulesets/main.json": (
                '{\n      "type": "required_signatures"\n    },\n    ',
                "",
            )
        },
        "main.json lacks the rule required_signatures",
        id="GH-04 strict",
    ),
    pytest.param(
        "GH-04",
        {".github/rulesets/main.json": None},
        "no .github/rulesets/main.json",
        id="GH-04 missing",
    ),
]


@pytest.mark.parametrize(("rule", "changes", "detail"), FAILING)
def test_a_change_to_the_model_fails_the_rule(
    model_with, outcome, rule, changes, detail
):
    status, found = outcome(model_with(changes), rule, profile="strict")
    assert status == "fail"
    assert detail in found


# --------------------------------------------------------------------------- passing variants


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(
            {"conftest.py": "", "vite.config.ts": "", "setup.py": ""},
            id="LAY-01 allowed at the root",
        ),
        pytest.param(
            {".env.example": "X=\n", "certs/README.md": "none\n"},
            id="LAY-06 an example of .env",
        ),
    ],
)
def test_files_that_look_out_of_place_but_are_allowed(model_with, outcome, changes):
    root = model_with(changes)
    assert outcome(root, "LAY-01")[0] == "pass"
    assert outcome(root, "LAY-06")[0] == "pass"


@pytest.mark.parametrize(
    ("files", "status"),
    [
        pytest.param(
            {"go.mod": "module demo\n", "args.go": ""}, "pass", id="Go module"
        ),
        pytest.param({"args.go": ""}, "fail", id="Go without a module"),
        pytest.param({"Cargo.toml": "[package]\n", "build.rs": ""}, "pass", id="Cargo"),
        pytest.param({"Cargo.toml": "[package]\n", "main.rs": ""}, "fail", id="Rust"),
        pytest.param({"go.mod": "module demo\n", "run.py": ""}, "fail", id="another"),
        pytest.param({"vitest.config.e2e.ts": ""}, "pass", id="a longer config name"),
        pytest.param({"vitest.setup.ts": ""}, "pass", id="a file of the test runner"),
        pytest.param({"config.ts": ""}, "fail", id="not a configuration file"),
    ],
)
def test_lay_01_knows_the_code_a_language_keeps_at_the_root(
    make_repo, outcome, files, status
):
    found, detail = outcome(make_repo(files), "LAY-01")
    assert found == status, detail


def test_lay_06_leaves_the_secrets_of_the_tests_to_a_person(make_repo, outcome):
    samples = {
        "tests/certs/server.key": PRIVATE_KEY,
        "src/__tests__/env/.env": "X=1\n",
    }
    status, detail = outcome(make_repo(samples), "LAY-06")
    assert status == "pass"
    assert detail.startswith(
        "look once that these open nothing real: src/__tests__/env/.env; tests/certs/server.key"
    )
    status, detail = outcome(make_repo({**samples, ".env": "TOKEN=x1\n"}), "LAY-06")
    assert status == "fail"
    assert detail == "named like a secret: .env"


MB = kanon_reader.MAX_FILE


@pytest.mark.parametrize(
    ("profile", "sizes", "status", "detail"),
    [
        ("core", {"a.bin": MB}, "pass", ""),
        ("core", {"a.bin": MB + 1}, "pass", "files over 1 MB: a.bin (1024 KB); "),
        ("core", {"a.bin": 10 * MB}, "pass", "files over 1 MB: a.bin (10240 KB); "),
        ("core", {"a.bin": 10 * MB + 1}, "fail", "over 10 MB: a.bin (10240 KB)"),
        ("starter", {"a.bin": 2 * MB, "b.bin": 11 * MB}, "fail", "over 10 MB: b.bin"),
        ("strict", {"a.bin": MB + 1}, "fail", "over 1 MB: a.bin (1024 KB)"),
    ],
)
def test_lay_06_names_a_file_over_1_mb_and_refuses_one_over_10(
    make_repo, outcome, profile, sizes, status, detail
):
    root = make_repo({name: b"\0" * size for name, size in sizes.items()})
    found, said = outcome(root, "LAY-06", profile=profile)
    assert found == status
    assert detail in said
    assert ("over" in said) == bool(detail)


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("# for the tests\nTERMINAL_WIDTH=3000\n", "pass"),
        ("API_TOKEN=\nDB_PASSWORD=''\nexport AUTH_KEY= # fill in\n", "pass"),
        ("# TOKEN=old\nURL=https://example.com/a@b\n", "pass"),
        ("PYTHON=python3.13\nIMAGE=ghcr.io/acme/app-server:1.20.3\n", "pass"),
        ("API_TOKEN=abc\n", "fail"),
        ("STRIPE='a1b2c3d4e5f6a7b8c9d0'\n", "fail"),
        ("WIDTH=1\nexport client_secret = 'abc'\n", "fail"),
        ("DB=postgres://app:hunter2@db.example.com/app\n", "fail"),
        ("\0binary", "fail"),
    ],
)
def test_lay_06_reads_what_a_tracked_env_file_sets(make_repo, outcome, text, status):
    found, detail = outcome(make_repo({".env": text}), "LAY-06")
    assert found == status
    sentence = "named like a secret" if status == "fail" else "look once that these"
    assert detail.startswith(sentence)
    assert ".env" in detail


CI_ON = "on:\n  pull_request:\n  push:\n    branches: [{}]\njobs: {{}}\n"


@pytest.mark.parametrize(
    ("branch", "detached", "pushed", "status"),
    [
        ("master", False, "master", "pass"),
        ("master", False, "main", "fail"),
        ("main", False, "master", "fail"),
        # no branch of a usual name: git does not tell which one is the default
        ("stable", False, "stable", "pass"),
        ("stable", False, "release", "fail"),
        # a checkout of one commit, as in CI or after a shallow clone
        ("main", True, "master", "pass"),
        ("main", True, "release", "fail"),
    ],
)
def test_ci_01_asks_for_the_branch_the_project_has(
    make_repo, git, outcome, branch, detached, pushed, status
):
    files = {".github/workflows/ci.yml": CI_ON.format(pushed)}
    root = make_repo(files, message="✨ feat: start")
    git(root, "branch", "-m", branch)
    if detached:
        git(root, "switch", "-q", "--detach")
        git(root, "branch", "-D", branch)
    assert outcome(root, "CI-01")[0] == status


@pytest.mark.parametrize(
    ("pushed", "status"), [("main", "pass"), ("trunk", "pass"), ("master", "fail")]
)
def test_ci_01_before_the_first_commit(make_repo, git, outcome, pushed, status):
    root = make_repo({".github/workflows/ci.yml": CI_ON.format(pushed)})
    git(root, "symbolic-ref", "HEAD", "refs/heads/trunk")
    assert outcome(root, "CI-01")[0] == status


@pytest.mark.parametrize(
    ("pattern", "status"),
    [
        ("uv.lock", "pass"),
        ("*.lock", "pass"),
        ("/uv.lock", "pass"),
        ("**/uv.lock", "pass"),
        ("locks/uv.lock", "fail"),
        ("uv.lock/", "fail"),
    ],
)
def test_lay_03_reads_the_pattern_that_marks_the_lock_file(
    model_with, outcome, pattern, status
):
    attributes = f"* text=auto eol=lf\n{pattern} linguist-generated=true\n"
    assert outcome(model_with({".gitattributes": attributes}), "LAY-03")[0] == status


LOCKS = ["uv.lock", "a/uv.lock", "a/b/uv.lock", "a/yarn.lock", "b/uv.lock"]


@pytest.mark.parametrize(
    ("pattern", "marked"),
    [
        # without a slash: the file in any folder
        ("uv.lock", {"uv.lock", "a/uv.lock", "a/b/uv.lock", "b/uv.lock"}),
        ("*.lock", set(LOCKS)),
        ("yarn.*", {"a/yarn.lock"}),
        ("uv.lock.md", set()),
        # a slash at the start or in the middle: from the root
        ("/uv.lock", {"uv.lock"}),
        ("/*.lock", {"uv.lock"}),
        ("a/uv.lock", {"a/uv.lock"}),
        ("/a/uv.lock", {"a/uv.lock"}),
        ("a/*.lock", {"a/uv.lock", "a/yarn.lock"}),
        ("*/uv.lock", {"a/uv.lock", "b/uv.lock"}),
        ("a/**", {"a/uv.lock", "a/b/uv.lock", "a/yarn.lock"}),
        ("**/uv.lock", {"uv.lock", "a/uv.lock", "a/b/uv.lock", "b/uv.lock"}),
        ("a/**/uv.lock", {"a/uv.lock", "a/b/uv.lock"}),
        # a slash at the end: a folder, which gives no file an attribute
        ("a/", set()),
        ("a/b/", set()),
        ("*/", set()),
        ("a/*/", set()),
        # the wildcards of a pattern with a folder
        ("a/uv.loc?", {"a/uv.lock"}),
        ("a/[uy]*.lock", {"a/uv.lock", "a/yarn.lock"}),
    ],
)
def test_a_pattern_of_gitattributes_is_read_as_git_reads_it(pattern, marked):
    rules = [(pattern, f"{pattern} linguist-generated=true")]
    assert audit.generated(LOCKS, rules) == marked


def test_a_pattern_marks_a_lock_file_with_the_attribute_alone():
    rules = [("uv.lock", "uv.lock text eol=lf"), ("a/*.lock", "a/*.lock -diff")]
    assert audit.generated(LOCKS, rules) == set()


def test_the_patterns_of_gitattributes_add_up():
    rules = [
        ("/uv.lock", "/uv.lock linguist-generated"),
        ("b/*", "b/* linguist-generated"),
        ("yarn.lock", "yarn.lock linguist-generated"),
    ]
    assert audit.generated(LOCKS, rules) == {"uv.lock", "b/uv.lock", "a/yarn.lock"}


def test_a_few_patterns_with_a_folder_and_a_wildcard_are_compared():
    # each is compared with every lock file: the first 50 are, a file of strangers has thousands
    rules = [
        (f"p{number}/*.lock", f"p{number}/*.lock linguist-generated")
        for number in range(60)
    ]
    locks = ["p49/uv.lock", "p50/uv.lock"]
    assert audit.generated(locks, rules) == {"p49/uv.lock"}
    # a path written whole is looked up, however many there are
    rules = [
        (f"p{number}/uv.lock", f"p{number}/uv.lock linguist-generated")
        for number in range(60)
    ]
    assert audit.generated(locks, rules) == set(locks)


def test_lay_05_node_project_needs_a_version_of_node(make_repo, outcome):
    root = make_repo({"package.json": "{}", "pnpm-lock.yaml": ""})
    assert outcome(root, "LAY-05") == (
        "fail",
        "no .nvmrc and no packageManager in package.json",
    )
    root = make_repo(
        {"package.json": '{"packageManager": "pnpm@10.0.0"}', "pnpm-lock.yaml": ""}
    )
    assert outcome(root, "LAY-05")[0] == "pass"


@pytest.mark.parametrize(
    "rule", ["LAY-05", "LAY-08", "LAY-10", "QA-12", "TST-01", "TST-02"]
)
def test_rules_of_code_skip_a_repository_without_a_manifest(make_repo, outcome, rule):
    assert outcome(make_repo({"README.md": "# x\n"}), rule)[0] == "skip"


def test_lay_10_a_test_that_reads_the_imports(model_with, outcome):
    root = model_with({"tests/test_layers.py": "import ast\nast.ImportFrom\n"})
    assert outcome(root, "LAY-10") == ("pass", "layers checked by tests/test_layers.py")


def test_lay_11_every_file_names_the_same_third_party_folders(make_repo, outcome):
    files = {
        ".editorconfig": "[vendor/**]\n",
        ".gitattributes": "vendor/** linguist-vendored\n",
        ".pre-commit-config.yaml": "exclude: ^vendor/\nrepos: []\n",
        ".markdownlint-cli2.yaml": 'ignores: ["vendor/**"]\n',
        ".lychee.toml": 'exclude_path = ["vendor"]\n',
    }
    assert outcome(make_repo(files), "LAY-11") == ("pass", "vendor in 5 files")
    files[".lychee.toml"] = 'exclude_path = ["third_party"]\n'
    status, detail = outcome(make_repo(files), "LAY-11")
    assert status == "fail"
    assert ".lychee.toml does not name vendor" in detail


def test_qa_10_passes_with_a_shellcheck_hook(model_with, outcome):
    root = model_with(
        {
            "scripts/deploy.sh": "#!/bin/sh\necho\n",
            ".pre-commit-config.yaml": (
                "  - repo: local\n",
                f"  - repo: https://github.com/koalaman/shellcheck-precommit\n    rev: {PIN} # v0.11.0\n    hooks:\n      - id: shellcheck\n  - repo: local\n",
            ),
        }
    )
    assert outcome(root, "QA-10") == ("pass", "1 script(s)")
    assert outcome(root, "QA-09") == ("pass", "")


def test_qa_12_node_tools_through_the_package_manager(make_repo, outcome):
    hooks = textwrap.dedent("""\
        repos:
          - repo: local
            hooks:
              - {id: prettier, entry: pnpm exec prettier --check, language: system}
              - {id: eslint, entry: pnpm exec eslint, language: system}
              - {id: tsc, entry: pnpm exec tsc --noEmit, language: system}
    """)
    files = {"package.json": "{}", ".pre-commit-config.yaml": hooks}
    assert outcome(make_repo(files), "QA-12") == ("pass", "")
    files[".pre-commit-config.yaml"] = hooks.replace("pnpm exec tsc", "tsc")
    assert outcome(make_repo(files), "QA-12") == (
        "fail",
        "tsc runs from local, not from the lock file",
    )


def test_qa_14_node_needs_eslint_to_report_unused_directives(make_repo, outcome):
    root = make_repo({"package.json": '{"devDependencies": {"eslint": "^10"}}'})
    assert outcome(root, "QA-14") == (
        "fail",
        "ESLint does not report unused disable directives",
    )
    root = make_repo(
        {
            "package.json": "{}",
            "eslint.config.js": "export default [{linterOptions: {reportUnusedDisableDirectives: 'error'}}];\n",
        }
    )
    assert outcome(root, "QA-14") == ("pass", "")


def test_qa_14_finds_a_blanket_noqa_in_a_tracked_file(model_with, outcome):
    blanket = "import os  #" + "noqa\n"  # no space: see the test below
    root = model_with({"src/demo/bad.py": blanket}, message="✨ feat: x")
    status, detail = outcome(root, "QA-14")
    assert status == "fail"
    assert "blanket ignores: src/demo/bad.py:1:" in detail


@pytest.mark.parametrize("comment", ["# " + "noqa", "# type: " + "ignore"])
def test_qa_14_finds_a_blanket_ignore_written_with_a_space(
    model_with, outcome, comment
):
    root = model_with(
        {"src/demo/bad.py": f"import os  {comment}\n"}, message="✨ feat: x"
    )
    assert outcome(root, "QA-14")[0] == "fail"


def test_qa_14_leaves_out_the_excluded_files(model_with, outcome):
    root = model_with(
        {"fixtures/bad.py": "import os  # " + "noqa\n"}, message="✨ feat: x"
    )
    assert "blanket" in outcome(root, "QA-14")[1]
    assert "blanket" not in outcome(root, "QA-14", exclude=("fixtures/*",))[1]


def test_tst_03_the_matrix_tests_the_oldest_version(make_repo, outcome):
    pyproject = textwrap.dedent("""\
        [build-system]
        requires = ["uv_build"]
        build-backend = "uv_build"
        [project]
        name = "demo"
        requires-python = ">=3.10"
        classifiers = [
            "Programming Language :: Python :: 3.10",
            "Programming Language :: Python :: 3.13",
        ]
    """)
    ci = textwrap.dedent("""\
        name: CI
        on: pull_request
        jobs:
          test:
            strategy:
              fail-fast: false
              matrix:
                python-version: ["3.10", "3.13"]
    """)
    files = {"pyproject.toml": pyproject, ".github/workflows/ci.yml": ci}
    assert outcome(make_repo(files), "TST-03") == ("pass", "tests 3.10, 3.13")
    files[".github/workflows/ci.yml"] = ci.replace('"3.10", ', "").replace(
        "fail-fast: false", "fail-fast: true"
    )
    status, detail = outcome(make_repo(files), "TST-03")
    assert status == "fail"
    assert detail == (
        "the matrix (3.13) does not test 3.10, the oldest allowed; "
        "the matrix does not set fail-fast: false; "
        "the classifiers name 3.10, 3.13, the matrix tests 3.13"
    )
    files[".github/workflows/ci.yml"] = "name: CI\non: pull_request\njobs: {}\n"
    assert outcome(make_repo(files), "TST-03") == (
        "fail",
        "the manifest allows >=3.10, and CI has no matrix of versions",
    )
    files["pyproject.toml"] = pyproject.replace('requires-python = ">=3.10"\n', "")
    assert outcome(make_repo(files), "TST-03") == (
        "skip",
        "the manifest declares no oldest version",
    )


def test_tst_03_node_engines(make_repo, outcome):
    ci = "name: CI\non: pull_request\njobs:\n  test:\n    strategy:\n      fail-fast: false\n      matrix:\n        node: [20, 24]\n"
    files = {
        "package.json": json.dumps({"name": "x", "engines": {"node": ">=20"}}),
        ".github/workflows/ci.yml": ci,
    }
    assert outcome(make_repo(files), "TST-03") == ("pass", "tests 20, 24")


def test_tst_07_node_and_no_code(make_repo, outcome):
    assert outcome(make_repo({"package.json": "{}"}), "TST-07")[0] == "manual"
    assert outcome(make_repo({"README.md": "# x\n"}), "TST-07")[0] == "skip"


def test_tst_07_reads_the_native_pytest_table(make_repo, outcome):
    pyproject = '[project]\nname = "x"\n[tool.pytest]\nstrict = true\nfilterwarnings = ["error"]\n'
    assert outcome(make_repo({"pyproject.toml": pyproject}), "TST-07") == ("pass", "")


def test_tst_08_release_tags_forbid_moving_a_tag(
    model_with, outcome, release_tags_ruleset
):
    tags = release_tags_ruleset.replace('{"type": "update"}', '{"type": "creation"}')
    changes = {
        ".github/rulesets/release-tags.json": tags.replace(
            '{\n      "type": "update"\n    }', '{\n      "type": "creation"\n    }'
        ),
        "CHANGELOG.md": (
            "[Unreleased]: ",
            "## [1.0.0] - 2026-01-01\n\n- One.\n\n[1.0.0]: x\n[Unreleased]: ",
        ),
    }
    status, detail = outcome(model_with(changes), "TST-08", profile="strict")
    assert status == "fail"
    assert "release-tags.json does not forbid update" in detail


def test_tst_11_links_to_folders_and_pages_outside_the_repository(model_with, outcome):
    root = model_with(
        {
            "docs/guide.md": "[up](../README.md#quick-start) [src](../src/demo) [issues](../../issues) [root](/LICENSE) [here](#guide) [web](https://example.com/x.md)\n\n# Guide\n",
        }
    )
    assert outcome(root, "TST-11", profile="strict") == (
        "pass",
        "kept by the audit in CI",
    )


@pytest.mark.parametrize(
    ("step", "status"),
    [
        ("uses: DmytroPalahin/repo-kanon@v0.4.0", "pass"),
        ("run: python3 tools/kanon_audit.py", "pass"),
        ("uses: DmytroPalahin/repo-kanon-viewer@v1", "fail"),
        ("run: echo repo-kanon", "fail"),
    ],
)
def test_tst_11_the_audit_in_ci_is_the_script_or_the_action(
    make_repo, outcome, step, status
):
    workflow = f"on: pull_request\njobs:\n  a:\n    steps:\n      - {step}\n"
    root = make_repo({".github/workflows/ci.yml": workflow, "README.md": "# demo\n"})
    assert outcome(root, "TST-11", profile="strict")[0] == status


def test_tst_11_skips_without_markdown(make_repo, outcome):
    assert outcome(make_repo({"a.txt": "x"}), "TST-11")[0] == "skip"


def test_tst_12_tests_of_the_tools(make_repo, outcome):
    files = {
        "tools/changelog.py": "",
        "tests/test_tools.py": "import changelog\nimport commit_msg\n",
    }
    assert outcome(make_repo(files), "TST-12") == ("pass", "")


def test_doc_14_translations_in_step(model_with, outcome):
    readme = "# demo\n\n[Français](README.fr.md)\n\n## Quick start\n\n## Documents\n\n## License\n\nCONTRIBUTING\n"
    french = (
        "# demo\n\n[English](README.md)\n\n## Démarrage\n\n## Documents\n\n## Licence\n"
    )
    root = model_with({"README.md": readme, "README.fr.md": french})
    assert outcome(root, "DOC-14", profile="strict") == ("pass", "")


def test_doc_04_a_release_needs_the_way_to_verify_it(model_with, outcome):
    release = "on:\n  push:\n    tags: [v*]\njobs: {}\n"
    root = model_with({".github/workflows/release.yml": release})
    status, detail = outcome(root, "DOC-04", profile="strict")
    assert status == "fail"
    assert "how to verify a release" in detail


def test_ci_03_a_reusable_workflow_call_needs_no_time_limit(model_with, outcome):
    root = model_with(
        {
            ".github/workflows/release.yml": "on:\n  push:\n    tags: [v*]\npermissions: {}\njobs:\n  ci:\n    uses: ./.github/workflows/ci.yml\n",
        }
    )
    assert outcome(root, "CI-03") == ("pass", "")


def test_ci_06_the_release_has_its_own_group_and_never_cancels(model_with, outcome):
    release = (
        "on:\n  push:\n    tags: [v*]\n"
        "concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n  cancel-in-progress: true\n"
        "jobs: {}\n"
    )
    root = model_with({".github/workflows/release.yml": release})
    status, detail = outcome(root, "CI-06")
    assert status == "fail"
    assert detail == (
        "the release shares the concurrency group of CI; "
        "a new tag cancels a release in progress"
    )


def test_ci_10_workflow_run_is_read_by_hand(model_with, outcome):
    root = model_with(
        {
            ".github/workflows/after.yml": "on:\n  workflow_run:\n    workflows: [CI]\njobs: {}\n"
        }
    )
    assert outcome(root, "CI-10") == (
        "pass",
        "read .github/workflows/after.yml by hand: a workflow_run treats artifacts as data",
    )


@pytest.mark.parametrize(
    ("rule", "detail"),
    [
        ("CI-01", "no workflow in .github/workflows/"),
        ("CI-05", "no CI workflow"),
        ("CI-06", "no CI workflow"),
        ("CI-07", "no workflow"),
    ],
)
def test_ci_rules_fail_without_ci(make_repo, outcome, rule, detail):
    assert outcome(make_repo({"README.md": "# x\n"}), rule) == ("fail", detail)


@pytest.mark.parametrize(
    "rule",
    ["CI-02", "CI-03", "CI-04", "CI-09", "CI-10", "SEC-01", "SEC-02", "QA-09", "GH-11"],
)
def test_rules_of_workflows_skip_without_a_workflow(make_repo, outcome, rule):
    assert outcome(make_repo({"README.md": "# x\n"}), rule) == ("skip", "no workflow")


def test_ci_01_without_a_workflow_on_pull_requests(make_repo, outcome):
    root = make_repo(
        {".github/workflows/nightly.yml": "on:\n  schedule: []\njobs: {}\n"}
    )
    assert outcome(root, "CI-01") == ("fail", "no workflow runs on pull requests")


def test_ci_workflow_is_the_one_named_ci(make_repo, repo_of):
    root = make_repo(
        {
            ".github/workflows/a.yml": "name: Other\non: pull_request\n",
            ".github/workflows/b.yml": "name: CI\non: push\n",
        }
    )
    assert repo_of(root).ci_workflow == ".github/workflows/b.yml"
    root = make_repo({".github/workflows/checks.yaml": "on: [pull_request]\n"})
    assert repo_of(root).ci_workflow == ".github/workflows/checks.yaml"


def test_ci_14_images_pinned_by_digest(model_with, outcome):
    root = model_with(
        {
            ".github/workflows/links.yml": (
                "    timeout-minutes: 10\n",
                "    timeout-minutes: 10\n    container:\n      image: python:3.13@sha256:abc\n",
            )
        }
    )
    assert outcome(root, "CI-14") == ("pass", "1 image(s)")


# --------------------------------------------------------------------------- releases

RELEASE = f"""\
name: Release
on:
  push:
    tags: ["v*"]
permissions: {{}}
concurrency:
  group: release-${{{{ github.ref }}}}
  cancel-in-progress: false
jobs:
  ci:
    uses: ./.github/workflows/ci.yml
  release:
    needs: [ci]
    runs-on: ubuntu-latest
    timeout-minutes: 10
    environment: release
    permissions:
      contents: write
      id-token: write
      attestations: write
      artifact-metadata: write
    steps:
      - uses: actions/checkout@{PIN} # v5.0.0
        with:
          persist-credentials: false
      - run: make release-check VERSION=${{GITHUB_REF_NAME#v}}
      - run: uv build
      - uses: anchore/sbom-action@{PIN} # v0.20.0
      - uses: actions/attest@{PIN} # v3.0.0
        with:
          subject-path: dist/*
      - run: gh release create "$GITHUB_REF_NAME" dist/*
      - uses: pypa/gh-action-pypi-publish@{PIN} # v1.13.0
"""

RELEASED_CHANGELOG = (
    "## [Unreleased]\n",
    "## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n\n### Added\n\n- The demo.\n",
)
RELEASED_LINKS = (
    "[Unreleased]: https://github.com/owner/demo/commits/main\n",
    (
        "[Unreleased]: https://github.com/owner/demo/compare/v0.1.0...HEAD\n"
        "[0.1.0]: https://github.com/owner/demo/releases/tag/v0.1.0\n"
    ),
)


@pytest.fixture
def released(model_with, release_tags_ruleset):
    """released(changes): the model with a release workflow and a released version."""

    def make(changes: dict[str, object] | None = None):
        base: dict[str, object] = {
            ".github/workflows/release.yml": RELEASE,
            ".github/rulesets/release-tags.json": release_tags_ruleset,
            "CHANGELOG.md": [RELEASED_CHANGELOG, RELEASED_LINKS],
            "SECURITY.md": (
                "## How the repository is protected",
                "## Verify a release\n\nRun gh attestation verify on a file.\n\n## How the repository is protected",
            ),
        }
        return model_with({**base, **(changes or {})})

    return make


RELEASE_RULES = [
    "FLOW-10",
    "FLOW-11",
    "FLOW-12",
    "CI-03",
    "CI-06",
    "CI-11",
    "CI-12",
    "DOC-04",
    "SEC-05",
    "SEC-06",
    "SEC-11",
    "GH-05",
]


def test_a_complete_release_passes_the_rules_of_releases(released, outcome):
    root = released()
    for rule in RELEASE_RULES:
        status, detail = outcome(root, rule, profile="strict")
        assert status == "pass", (rule, detail)
    assert outcome(root, "SEC-07")[0] == "manual"
    assert outcome(root, "GH-14")[0] == "manual"


RELEASE_FAILING = [
    pytest.param(
        "FLOW-11",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                "make release-check", "make check"
            )
        },
        ".github/workflows/release.yml does not run release-check",
        id="FLOW-11",
    ),
    pytest.param(
        "FLOW-12",
        {".github/rulesets/release-tags.json": None},
        "no .github/rulesets/release-tags.json",
        id="FLOW-12 missing",
    ),
    pytest.param(
        "FLOW-12",
        {
            ".github/rulesets/release-tags.json": json.dumps(
                {
                    "target": "branch",
                    "enforcement": "disabled",
                    "bypass_actors": [{"actor_id": 1}],
                    "rules": [{"type": "creation"}],
                }
            )
        },
        "release-tags.json does not target tags; release-tags.json does not include refs/tags/v*; release-tags.json is not active; release-tags.json lets someone bypass it; release-tags.json does not forbid deletion, non_fast_forward, update; release-tags.json forbids creating a tag",
        id="FLOW-12 everything",
    ),
    pytest.param(
        "CI-12",
        {
            ".github/workflows/links.yml": (
                "    permissions:\n      contents: read\n",
                "    permissions:\n      contents: write\n",
            )
        },
        ".github/workflows/links.yml: links asks for contents: write",
        id="CI-12 write",
    ),
    pytest.param(
        "CI-12",
        {
            ".github/workflows/links.yml": (
                "permissions: {}\n",
                "permissions: write-all\n",
            )
        },
        ".github/workflows/links.yml: the workflow asks for contents: write",
        id="CI-12 write-all",
    ),
    pytest.param(
        "CI-12",
        {
            ".github/workflows/npm.yml": "on: workflow_dispatch\njobs:\n  publish:\n    permissions:\n      id-token: write\n    steps:\n      - run: npm publish --provenance\n"
        },
        ".github/workflows/npm.yml: publish asks for id-token: write; .github/workflows/npm.yml: publish uploads without an environment",
        id="CI-12 environment",
    ),
    pytest.param(
        "SEC-05",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                "      artifact-metadata: write\n", ""
            )
        },
        "release lacks artifact-metadata: write",
        id="SEC-05 scope",
    ),
    pytest.param(
        "SEC-05",
        {"SECURITY.md": None},
        "SECURITY.md does not show gh attestation verify",
        id="SEC-05 verify",
    ),
    pytest.param(
        "SEC-05",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                f"      - uses: actions/attest@{PIN} # v3.0.0\n        with:\n          subject-path: dist/*\n",
                "",
            )
        },
        ".github/workflows/release.yml does not run actions/attest",
        id="SEC-05 attest",
    ),
    pytest.param(
        "SEC-06",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                "      id-token: write\n", ""
            ).replace(
                "pypi-publish@" + PIN + " # v1.13.0\n",
                "pypi-publish@"
                + PIN
                + " # v1.13.0\n        with:\n          password: ${{ secrets.PYPI_API_TOKEN }}\n",
            )
        },
        "release.yml: release lacks id-token: write; .github/workflows/release.yml: release uses a stored token",
        id="SEC-06",
    ),
    pytest.param(
        "SEC-07",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                "    environment: release\n", ""
            )
        },
        "the publishing jobs run in no environment",
        id="SEC-07",
    ),
    pytest.param(
        "SEC-11",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                f"      - uses: anchore/sbom-action@{PIN} # v0.20.0\n", ""
            )
        },
        ".github/workflows/release.yml publishes no SBOM",
        id="SEC-11",
    ),
    pytest.param(
        "CI-11",
        {
            ".github/workflows/release.yml": RELEASE.replace(
                "  ci:\n    uses: ./.github/workflows/ci.yml\n", ""
            )
        },
        "does not run the jobs of CI first",
        id="CI-11",
    ),
]


@pytest.mark.parametrize(("rule", "changes", "detail"), RELEASE_FAILING)
def test_a_change_to_the_release_fails_the_rule(
    released, outcome, rule, changes, detail
):
    status, found = outcome(released(changes), rule, profile="strict")
    assert status == "fail"
    assert detail in found


def test_ci_11_fails_without_a_release_workflow(model_with, outcome):
    root = model_with({"CHANGELOG.md": [RELEASED_CHANGELOG, RELEASED_LINKS]})
    assert outcome(root, "CI-11") == ("fail", "no release workflow")


def test_flow_10_a_package_carries_its_version_in_the_manifest(released, outcome):
    package = {
        "pyproject.toml": [
            ('version = "0.1.0"', 'version = "0.2.0"'),
            (
                "[project]",
                '[build-system]\nrequires = ["uv_build"]\nbuild-backend = "uv_build"\n\n[project]',
            ),
        ],
        "src/demo/__init__.py": '__version__ = "0.2.0"\n',
    }
    status, detail = outcome(released(package), "FLOW-10")
    assert status == "fail"
    assert detail == (
        "the manifest says 0.2.0, the latest release of CHANGELOG.md is 0.1.0; "
        "the version is written again in src/demo/__init__.py"
    )
    dynamic = {
        "pyproject.toml": ('version = "0.1.0"', 'dynamic = ["version"]\n[build-system]')
    }
    assert outcome(released(dynamic), "FLOW-10")[0] == "manual"
    missing = {"pyproject.toml": ('version = "0.1.0"', "[build-system]")}
    assert outcome(released(missing), "FLOW-10") == (
        "fail",
        "the manifest has no version",
    )


def test_flow_10_a_release_that_is_no_semantic_version(released, outcome):
    changes = {
        "CHANGELOG.md": [
            RELEASED_CHANGELOG,
            RELEASED_LINKS,
            ("[0.1.0] - 2026", "[v1] - 2026"),
        ]
    }
    status, detail = outcome(released(changes), "FLOW-10")
    assert status == "fail"
    assert "CHANGELOG.md names the release [v1]" in detail


def test_sec_06_publishes_with_trusted_publishing(make_repo, outcome):
    workflow = "on: workflow_dispatch\njobs:\n  publish:\n    environment: npm\n    permissions:\n      id-token: write\n    steps:\n      - run: npm publish --provenance\n"
    root = make_repo({".github/workflows/npm.yml": workflow})
    assert outcome(root, "SEC-06") == ("pass", "")
    assert outcome(root, "SEC-07") == (
        "manual",
        "environments npm: their tag policy is a setting of GitHub (--github)",
    )


@pytest.mark.parametrize(
    ("secret", "status"),
    [
        ("GITHUB_TOKEN", "pass"),
        ("github_token", "pass"),
        ("NPM_TOKEN", "fail"),
        ("PYPI_API_TOKEN", "fail"),
        # a secret somebody stored, whatever its name starts with
        ("GITHUB_TOKEN_OF_A_BOT", "fail"),
    ],
)
def test_sec_06_the_token_of_the_run_is_no_stored_token(
    make_repo, outcome, secret, status
):
    workflow = (
        "on:\n  push:\n    tags: ['v*']\njobs:\n  publish:\n    environment: pypi\n"
        "    permissions:\n      contents: write\n      id-token: write\n    steps:\n"
        "      - uses: pypa/gh-action-pypi-publish@release/v1\n"
        '      - run: gh release create "$GITHUB_REF_NAME" dist/*\n'
        "        env:\n          GH_TOKEN: ${{ secrets.%s }}\n"
    )
    root = make_repo({".github/workflows/release.yml": workflow % secret})
    detail = ".github/workflows/release.yml: publish uses a stored token"
    assert outcome(root, "SEC-06") == (status, "" if status == "pass" else detail)


def test_sec_08_scorecard_with_its_badge(model_with, outcome):
    scorecard = "on:\n  schedule: []\n  push:\n    branches: [main]\njobs:\n  analysis:\n    steps:\n      - uses: ossf/scorecard-action@v2\n        with:\n          publish_results: true\n"
    root = model_with(
        {
            ".github/workflows/scorecard.yml": scorecard,
            "README.md": (
                "# demo\n",
                "# demo\n\n![Scorecard](https://api.scorecard.dev/projects/github.com/owner/demo/badge)\n",
            ),
        }
    )
    assert outcome(root, "SEC-08") == ("pass", "")
    root = model_with(
        {
            ".github/workflows/scorecard.yml": "on: push\njobs:\n  a:\n    steps:\n      - uses: ossf/scorecard-action@v2\n      - uses: github/codeql-action/upload-sarif@v4\n"
        }
    )
    status, detail = outcome(root, "SEC-08")
    assert detail == (
        ".github/workflows/scorecard.yml does not run weekly and on main; "
        "publish_results is not true; .github/workflows/scorecard.yml uploads its grades to "
        "code scanning, where they stay open as alerts; "
        "the README has no Scorecard badge"
    )
    assert status == "fail"


def test_sec_09_a_secret_given_to_one_step_passes(model_with, outcome):
    root = model_with(
        {
            ".github/workflows/links.yml": (
                "          args: --offline .\n",
                "          args: --offline .\n        env:\n          GITHUB_TOKEN: ${{ secrets.LYCHEE_TOKEN }}\n",
            )
        }
    )
    assert outcome(root, "SEC-09") == ("pass", "")


def test_sec_09_secrets_inherit(model_with, outcome):
    root = model_with(
        {
            ".github/workflows/call.yml": "on: push\njobs:\n  call:\n    uses: o/r/.github/workflows/x.yml@v1\n    secrets: inherit\n"
        }
    )
    assert outcome(root, "SEC-09") == (
        "fail",
        ".github/workflows/call.yml passes secrets: inherit",
    )


def test_sec_03_ecosystems_of_docker_and_npm(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "package.json": "{}",
                "requirements.txt": "",
                "app/Dockerfile": "FROM x\n",
                "compose.yaml": "services: {}\n",
            }
        )
    )
    assert repo.ecosystems == {"npm", "pip", "docker", "docker-compose"}


@pytest.mark.parametrize(
    ("name", "ecosystems"),
    [
        ("Dockerfile", {"docker"}),
        ("docker/api.Dockerfile", {"docker"}),
        (".devcontainer/Dockerfile", {"docker"}),
        ("deploy/docker-compose.prod.yml", {"docker-compose"}),
        ("latest/Dockerfile", {"docker"}),
        ("tests/syntax/source/Dockerfile", set()),
        ("examples/shop/Dockerfile", set()),
        ("pkg/fixtures/compose.yaml", set()),
    ],
)
def test_sec_03_asks_no_update_of_a_sample_of_docker(
    make_repo, repo_of, name, ecosystems
):
    assert repo_of(make_repo({name: "x\n"})).ecosystems == ecosystems


def test_rules_that_need_github_are_manual_without_it(outcome, model_root):
    for rule in (
        "GH-01",
        "GH-02",
        "GH-03",
        "GH-06",
        "GH-07",
        "GH-08",
        "GH-09",
        "GH-10",
        "GH-11",
        "GH-12",
        "GH-13",
        "GH-15",
        "GH-16",
        "FLOW-02",
    ):
        assert outcome(model_root, rule) == (
            "manual",
            "a setting of GitHub: run with --github",
        ), rule
    assert outcome(model_root, "GH-17") == (
        "manual",
        "the labels enhancement must exist on GitHub (--github)",
    )


def test_gh_17_skips_forms_without_labels(make_repo, outcome):
    root = make_repo({".github/ISSUE_TEMPLATE/bug.yml": "name: Bug\nbody: []\n"})
    assert outcome(root, "GH-17") == ("skip", "the forms set no label")


LOCK = """\
# This file is machine-generated by `gh actions-lock`.
version: 'v0.0.3'
workflows:
    '.github/workflows/ci.yml':
        - 'actions/checkout@v7.0.1'
        - 'github/codeql-action@v4.39.5'
        - 'owner/shared@v1'
    '.github/workflows/links.yml':
        - 'lycheeverse/lychee-action@v2.8.0'
dependencies:
    'actions/checkout@v7.0.1':
        ref: 'v7.0.1'
        commit: 'sha1-0000000000000000000000000000000000000001'
"""


def using(*refs: str) -> str:
    """A workflow with a step for each action."""
    steps = "".join(f"      - uses: {ref}\n" for ref in refs)
    return f"on: push\njobs:\n  test:\n    steps:\n{steps}"


@pytest.mark.parametrize(
    ("name", "workflow", "problem"),
    [
        ("ci.yml", using("actions/checkout@v7.0.1"), ""),
        ("ci.yml", using("Actions/Checkout@v7.0.1"), ""),
        ("ci.yml", using("github/codeql-action/init@v4.39.5"), ""),
        # another version, another workflow, and a workflow the file does not name
        ("ci.yml", using("actions/checkout@v7"), "ci.yml:5 actions/checkout@v7"),
        ("links.yml", using("actions/checkout@v7.0.1"), "links.yml:5 actions/checkout"),
        ("new.yml", using("actions/checkout@v7.0.1"), "new.yml:5 actions/checkout"),
        # a lock file holds no reusable workflow
        (
            "ci.yml",
            "on: push\njobs:\n  call:\n    uses: owner/shared/.github/workflows/a.yml@v1\n",
            "ci.yml:4 owner/shared/.github/workflows/a.yml@v1",
        ),
    ],
)
def test_sec_01_reads_the_lock_file(make_repo, outcome, name, workflow, problem):
    root = make_repo(
        {
            f".github/workflows/{name}": workflow,
            ".github/workflows/actions.lock": LOCK,
        }
    )
    status, detail = outcome(root, "SEC-01")
    assert (status, problem in detail) == ("fail" if problem else "pass", True)


def test_sec_01_wants_the_hash_in_an_action_of_the_repository(make_repo, outcome):
    """An action.yml has no lock file of its own."""
    root = make_repo(
        {
            ".github/workflows/ci.yml": using("$/.github/actions/setup"),
            ".github/workflows/actions.lock": LOCK,
            ".github/actions/setup/action.yml": (
                "runs:\n  using: composite\n  steps:\n"
                "    - uses: actions/checkout@v7.0.1\n"
            ),
        }
    )
    status, detail = outcome(root, "SEC-01")
    assert (status, "action.yml:4 actions/checkout@v7.0.1" in detail) == ("fail", True)


@pytest.mark.parametrize("tool", ["actionlint", "arbitre", "jactionlint"])
def test_qa_09_accepts_the_fork_of_actionlint(make_repo, outcome, tool):
    root = make_repo(
        {
            ".github/workflows/ci.yml": using("actions/checkout@v7.0.1"),
            ".pre-commit-config.yaml": (
                "repos:\n  - repo: local\n    hooks:\n"
                f"      - id: {tool}\n        entry: {tool}\n        language: system\n"
                "      - id: zizmor\n        entry: zizmor\n        language: system\n"
            ),
        }
    )
    assert outcome(root, "QA-09")[0] == "pass"
