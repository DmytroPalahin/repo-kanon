"""Well-kept projects of other people's making: the audit finds what they do in their own way.

Each project here is written for the test. It keeps the layouts that once fooled the audit: the
names of the files and the lines that matter, and nothing copied from a real repository. No rule
of the profile starter fails for any of them, and the rules of core that do are named one by one:
a new name in such a list is a false failure until somebody has looked at it.
"""

from __future__ import annotations

import json
from textwrap import dedent

import pytest

import audit

PIN = "0123456789abcdef0123456789abcdef01234567"  # a commit hash, for pinned actions

MIT = """\
MIT License

Copyright (c) 2026 The authors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions: the above copyright notice and this
permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""


def readme(name: str, start: str) -> str:
    return f"# {name}\n\nIt does one thing.\n\n```sh\n{start}\n```\n\nMIT licensed.\n"


def dependabot(*ecosystems: str) -> str:
    head = "version: 2\nupdates:\n"
    return head + "".join(
        f"  - package-ecosystem: {name}\n"
        "    directory: /\n"
        "    schedule:\n      interval: weekly\n"
        "    cooldown:\n      default-days: 7\n"
        '    groups:\n      all:\n        patterns: ["*"]\n'
        for name in ecosystems
    )


def workflow(*jobs: str, on: str = "[push, pull_request]") -> str:
    return f"name: CI\non: {on}\npermissions: {{}}\njobs:\n" + "".join(jobs)


def job(name: str, *steps: str, runs_on: str = "ubuntu-26.04") -> str:
    lines = [
        f"  {name}:",
        f"    runs-on: {runs_on}",
        "    timeout-minutes: 15",
        "    permissions:",
        "      contents: read",
        "    steps:",
        f"      - uses: actions/checkout@{PIN} # v7.0.1",
        "        with:",
        "          persist-credentials: false",
        *(f"      - {step}" for step in steps),
    ]
    return "\n".join(lines) + "\n"


def uses(action: str, version: str) -> str:
    return f"uses: {action}@{PIN} # {version}"


COMMON = {
    "LICENSE": MIT,
    "SECURITY.md": "# Security\n\nWrite to security@demo.test, not in an issue.\n",
}

# a library tested by tox, with a version that its build reads from the code
PYTHON = {
    **COMMON,
    "README.md": readme("demo", "pip install demo"),
    "CHANGELOG.md": "Changes\n=======\n\n1.2.0 (2026-11-02)\n------------------\n\n* A fix.\n",
    "pyproject.toml": dedent("""\
        [build-system]
        requires = ["hatchling"]
        build-backend = "hatchling.build"

        [project]
        name = "demo"
        dynamic = ["version"]
        requires-python = ">=3.10"

        [tool.hatch.version]
        path = "src/demo/__init__.py"
        """),
    "tox.ini": dedent("""\
        [tox]
        env_list = py310, py314, lint

        [testenv]
        deps = -r requirements/tests.txt
        commands = pytest {posargs}

        [testenv:lint]
        commands = pre-commit run --all-files
        """),
    "requirements/tests.txt": "pytest==9.1.0 --hash=sha256:00\n",
    "uv.lock": "version = 1\n",
    ".python-version": "3.14\n",
    ".gitignore": "__pycache__/\n.venv/\ndist/\n",
    "src/demo/__init__.py": '__version__ = "1.2.0"\n',
    "tests/test_demo.py": "def test_demo():\n    assert True\n",
    ".github/dependabot.yml": dependabot("uv", "pip", "github-actions"),
    ".github/workflows/tests.yml": workflow(
        job(
            "tests",
            uses("astral-sh/setup-uv", "v8.0.0"),
            "run: uv run --locked tox run",
        )
    ),
}

# a package with husky, changesets and pnpm
TYPESCRIPT = {
    **COMMON,
    "README.md": readme("demo", "npm install demo"),
    "CHANGELOG.md": "# demo\n\n## 1.2.0\n\n### Minor Changes\n\n- 1234567: A new option\n",
    "package.json": json.dumps(
        {
            "name": "demo",
            "version": "1.2.0",
            "license": "MIT",
            "packageManager": "pnpm@11.2.0",
            "scripts": {
                "test": "vitest run",
                "lint": "eslint . && prettier --check .",
                "typecheck": "tsc --noEmit",
                "build": "tsdown",
                "prepare": "husky",
            },
            "devDependencies": {"husky": "^9", "typescript": "^6", "vitest": "^4"},
        }
    ),
    "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
    ".nvmrc": "24\n",
    ".gitignore": "node_modules\ndist\n",
    ".husky/pre-commit": "pnpm lint\n",
    ".changeset/config.json": "{}\n",
    "eslint.config.js": "export default [];\n",
    "tsconfig.json": "{}\n",
    "src/index.ts": "export const demo = 1;\n",
    "test/index.test.ts": 'import { test } from "vitest";\ntest("demo", () => {});\n',
    ".github/dependabot.yml": dependabot("npm", "github-actions"),
    ".github/workflows/ci.yml": workflow(
        job(
            "test",
            uses("pnpm/action-setup", "v6.0.0"),
            "run: pnpm install --frozen-lockfile",
            "run: pnpm lint",
            "run: pnpm typecheck",
            "run: pnpm test",
        )
    ),
}

# a command line tool with goreleaser; its notes are the releases of GitHub
GO = {
    **COMMON,
    "README.md": readme("demo", "go install example.test/demo@latest"),
    "CHANGELOG.md": "# Changelog\n\n## v1.2.0\n\nA fix.\n",
    "go.mod": "module example.test/demo\n\ngo 1.26\n",
    "go.sum": "",
    ".gitignore": "/demo\ndist/\n",
    "main.go": "package main\n\nfunc main() {}\n",
    "main_test.go": 'package main\n\nimport "testing"\n\nfunc TestMain(t *testing.T) {}\n',
    ".golangci.yml": 'version: "2"\n',
    ".github/dependabot.yml": dependabot("gomod", "github-actions"),
    ".github/workflows/build.yml": workflow(
        job(
            "build",
            uses("actions/setup-go", "v7.0.0"),
            "run: go vet ./...",
            "run: go test -race ./...",
        )
    ),
}

# a library whose tests live beside the code and in tests/
RUST = {
    **COMMON,
    "README.md": readme("demo", "cargo add demo"),
    "CHANGELOG.md": "# Changelog\n\n1.2.0 (2026-11-02)\n===\n\nA fix.\n",
    "Cargo.toml": '[package]\nname = "demo"\nversion = "1.2.0"\nedition = "2024"\n',
    "Cargo.lock": "version = 4\n",
    "rust-toolchain.toml": '[toolchain]\nchannel = "1.95"\n',
    ".gitignore": "/target\n",
    "src/lib.rs": "#[cfg(test)]\nmod tests {\n    #[test]\n    fn demo() {}\n}\n",
    "tests/demo.rs": "#[test]\nfn demo() {}\n",
    ".github/dependabot.yml": dependabot("cargo", "github-actions"),
    ".github/workflows/ci.yml": workflow(
        job(
            "test",
            "run: cargo fmt --all --check",
            "run: cargo clippy --locked -- -D warnings",
            "run: cargo test --locked",
        )
    ),
}

# two packages in one repository, each with its own manifest and changelog
MONOREPO = {
    **COMMON,
    "README.md": readme("demo", "npm install @demo/core"),
    "package.json": json.dumps(
        {
            "private": True,
            "packageManager": "pnpm@11.2.0",
            "scripts": {"test": "turbo run test", "lint": "turbo run lint"},
        }
    ),
    "pnpm-workspace.yaml": "packages:\n  - packages/*\n",
    "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
    ".node-version": "24\n",
    ".gitignore": "node_modules\ndist\n",
    **{
        f"packages/{name}/{path}": text
        for name in ("core", "cli")
        for path, text in {
            "package.json": json.dumps(
                {
                    "name": f"@demo/{name}",
                    "version": "1.2.0",
                    "scripts": {"test": "vitest run", "lint": "eslint ."},
                }
            ),
            "README.md": f"# {name}\n",
            "CHANGELOG.md": f"# {name}\n\n## 1.2.0\n\nA fix.\n",
            "src/index.ts": "export const demo = 1;\n",
            "src/index.test.ts": 'import { test } from "vitest";\n',
        }.items()
    },
    ".github/dependabot.yml": dependabot("npm", "github-actions"),
    ".github/workflows/ci.yml": workflow(
        job(
            "test",
            uses("pnpm/action-setup", "v6.0.0"),
            "run: pnpm install --frozen-lockfile",
            "run: pnpm lint",
            "run: pnpm test",
        )
    ),
}

# a site that is deployed and never released: no version, no tag, no changelog
WITHOUT_RELEASES = {
    **COMMON,
    "README.md": readme("site", "npm start"),
    "package.json": json.dumps(
        {
            "name": "site",
            "private": True,
            "scripts": {"start": "node src/server.js", "test": "node --test"},
        }
    ),
    "package-lock.json": '{"lockfileVersion": 3}\n',
    ".nvmrc": "24\n",
    ".gitignore": "node_modules\n",
    "src/server.js": "console.log('hello');\n",
    "test/server.test.js": "import test from 'node:test';\ntest('demo', () => {});\n",
    ".github/dependabot.yml": dependabot("npm", "github-actions"),
    ".github/workflows/test.yml": workflow(job("test", "run: npm ci", "run: npm test")),
}

PROJECTS = {
    "python": PYTHON,
    "typescript": TYPESCRIPT,
    "go": GO,
    "rust": RUST,
    "monorepo": MONOREPO,
    "without releases": WITHOUT_RELEASES,
}

# files that a project without repo-kanon seldom has, and what else they do not do: true for all
SELDOM = {
    *("LAY-03", "LAY-04", "LAY-12", "QA-07", "QA-08", "QA-09", "QA-11"),
    *(
        "TST-04",
        "DOC-03",
        "DOC-05",
        "DOC-07",
        "DOC-09",
        "DOC-11",
        "DOC-12",
        "DOC-15",
        "DOC-16",
        "DOC-18",
    ),
    *("FLOW-04", "FLOW-08", "FLOW-09", "FLOW-13", "CI-05", "CI-06", "CI-07"),
    *("SEC-02", "SEC-04", "SEC-08", "GH-04"),
}
RELEASES = {"FLOW-11", "FLOW-12", "CI-11", "GH-05"}  # it has releases, made by hand
NO_HOOKS = {"QA-05", "QA-06"}

# what else is true for one project
OWN = {
    # hooks and linters are missing, and nothing measures the coverage
    "python": {"LAY-08", "QA-12", "QA-13", "SEC-13", "TST-02"} | RELEASES | NO_HOOKS,
    # nobody installs the tarball that npm would publish
    "typescript": {"LAY-08", "QA-13", "TST-02", "TST-06"} | RELEASES,
    # no command: go test and go vet are written in the workflow
    "go": {"QA-01", "QA-02"} | RELEASES | NO_HOOKS,
    "rust": {"QA-01", "QA-02", "QA-13"} | RELEASES | NO_HOOKS,
    # no formatter and no type checker, and nobody installs the tarballs of its packages;
    # its releases are those of the packages
    "monorepo": {"LAY-08", "QA-12", "QA-13", "QA-14", "TST-02", "TST-06"} | NO_HOOKS,
    # no linter at all
    "without releases": {"LAY-08", "QA-02", "QA-12", "QA-13", "SEC-13", "TST-02"}
    | NO_HOOKS,
}


@pytest.mark.parametrize("name", PROJECTS)
def test_a_well_kept_project_fails_for_what_it_lacks_and_nothing_else(
    make_repo, repo_of, name
):
    repo = repo_of(make_repo(PROJECTS[name]))
    rules = [rule for rule in audit.RULES if rule.profile != "strict"]
    results = audit.run_checks(repo, rules)
    failed = {
        result.rule.rule_id: result.detail
        for result in results
        if result.status == "fail"
    }
    starter = {rule.rule_id for rule in rules if rule.profile == "starter"}
    assert {key: failed[key] for key in failed if key in starter} == {}
    assert set(failed) == SELDOM | OWN[name], failed
    assert repo.unreadable == {}
