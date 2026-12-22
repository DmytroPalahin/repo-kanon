"""The audit accepts another manager of Git hooks, and a tool that CI runs instead of a hook."""

from __future__ import annotations

import json

import pytest

PRE_COMMIT = """\
default_install_hook_types: {kinds}
repos:
  - repo: local
    hooks:
      - {{id: tests, name: tests, entry: pytest, language: system, stages: [{stage}]}}
"""


def package(scripts: dict[str, str] | None = None, **fields: object) -> str:
    """A package.json with these scripts and fields."""
    return json.dumps({"name": "demo", "scripts": scripts or {}, **fields})


def workflow(*steps: str) -> str:
    """A workflow with these steps."""
    lines = "".join(f"      - {step}\n" for step in steps)
    return f"on: pull_request\npermissions: {{}}\njobs:\n  ci:\n    steps:\n{lines}"


HUSKY = {
    "package.json": package(
        {"prepare": "husky", "test": "vitest run"},
        **{"lint-staged": {"*.ts": ["prettier --write", "eslint --fix"]}},
    ),
    ".husky/pre-commit": "npx lint-staged\n",
    ".husky/pre-push": "# the whole suite\nnpm test\n",
}
LEFTHOOK = {
    "package.json": package(devDependencies={"lefthook": "^2.0.0"}),
    "lefthook.yml": (
        "pre-commit:\n  commands:\n    secrets:\n      run: gitleaks git --staged\n"
        "pre-push:\n  jobs:\n    - run: npx vitest run\n"
    ),
}
SIMPLE = {
    "package.json": package(
        {"postinstall": "simple-git-hooks"},
        **{"simple-git-hooks": {"pre-commit": "npx secretlint"}},
    )
}


@pytest.mark.parametrize(
    ("files", "detail"),
    [
        pytest.param(HUSKY, "husky: pre-commit, pre-push", id="husky"),
        pytest.param(LEFTHOOK, "lefthook: pre-commit, pre-push", id="lefthook"),
        pytest.param(SIMPLE, "simple-git-hooks: pre-commit", id="simple-git-hooks"),
        pytest.param(
            {
                "lefthook.yml": "pre-push:\n  commands:\n    t:\n      run: go test ./...\n",
                "CONTRIBUTING.md": "Run `lefthook install` once.\n",
            },
            "lefthook: pre-push",
            id="a document says how",
        ),
    ],
)
def test_qa_05_accepts_another_manager_of_hooks(make_repo, outcome, files, detail):
    root = make_repo(files)
    assert outcome(root, "QA-05") == ("pass", detail)
    assert outcome(root, "QA-06")[0] == "manual"
    for rule in ("QA-05", "QA-06"):
        assert outcome(root, rule, profile="strict") == (
            "fail",
            ".pre-commit-config.yaml is missing",
        )


def test_qa_05_fails_when_nothing_installs_the_hooks(make_repo, outcome):
    root = make_repo({**HUSKY, "package.json": package({"test": "vitest run"})})
    assert outcome(root, "QA-05") == (
        "fail",
        "nothing installs the hooks of husky (a prepare script)",
    )


@pytest.mark.parametrize(
    ("kinds", "stage", "expected"),
    [
        pytest.param("[]", "pre-commit", ("pass", ""), id="the default is enough"),
        pytest.param(
            "[pre-commit, pre-push]", "pre-push", ("pass", ""), id="what is used"
        ),
        pytest.param(
            "[pre-commit]",
            "pre-push",
            (
                "fail",
                "default_install_hook_types lacks pre-push, and a hook runs then",
            ),
            id="a hook that never runs",
        ),
    ],
)
def test_qa_05_asks_for_the_kinds_that_a_hook_uses(
    make_repo, outcome, kinds, stage, expected
):
    root = make_repo(
        {
            ".pre-commit-config.yaml": PRE_COMMIT.format(kinds=kinds, stage=stage),
            "CONTRIBUTING.md": "Run `pre-commit install`.\n",
        }
    )
    assert outcome(root, "QA-05") == expected


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(LEFTHOOK, ("pass", "lefthook"), id="gitleaks"),
        pytest.param(SIMPLE, ("pass", "simple-git-hooks"), id="secretlint"),
        pytest.param(
            HUSKY, ("fail", "no hook searches for secrets (gitleaks)"), id="none"
        ),
    ],
)
def test_qa_07_reads_the_commands_of_the_hooks(make_repo, outcome, files, expected):
    root = make_repo(files)
    assert outcome(root, "QA-07") == expected
    assert outcome(root, "QA-07", profile="strict")[0] == "fail"


def test_qa_12_follows_lint_staged_and_the_scripts_that_ci_calls(make_repo, outcome):
    typed = {**HUSKY, "src/one.ts": "export const one = 1;\n"}
    assert outcome(make_repo(typed), "QA-12") == ("fail", "no type checker hook (node)")
    typed["package.json"] = package(
        {"types": "tsc --noEmit"},
        **{"lint-staged": {"*.ts": "biome check --write"}},
    )
    typed[".github/workflows/ci.yml"] = workflow("run: npm run types")
    root = make_repo(typed)
    assert outcome(root, "QA-12") == ("pass", "")
    assert outcome(root, "QA-12", profile="strict")[0] == "fail"


def test_qa_12_asks_plain_javascript_for_no_type_checker(make_repo, outcome):
    assert outcome(make_repo({**HUSKY, "index.js": ""}), "QA-12") == ("pass", "")


@pytest.mark.parametrize(
    ("command", "status"),
    [
        ("uv run ruff format --check && uv run ruff check && uv run ty check", "pass"),
        ("ruff format --check && ruff check && ty check", "fail"),
    ],
)
def test_qa_12_asks_a_python_tool_of_ci_to_come_from_the_lock_file(
    make_repo, outcome, command, status
):
    root = make_repo(
        {
            "pyproject.toml": '[project]\nname = "demo"\n',
            ".github/workflows/ci.yml": workflow(f"run: {command}"),
        }
    )
    result, detail = outcome(root, "QA-12")
    assert result == status, detail
    if status == "fail":
        assert "the linter does not run from the lock file" in detail


@pytest.mark.parametrize(
    ("stage", "command", "status"),
    [
        ("pre-push", "npm test", "pass"),
        ("pre-commit", "npm test", "fail"),
        ("pre-commit", "npx vitest related --run", "fail"),
    ],
)
def test_qa_13_reads_the_scripts_a_hook_calls(
    make_repo, outcome, stage, command, status
):
    root = make_repo(
        {"package.json": HUSKY["package.json"], f".husky/{stage}": command}
    )
    result, detail = outcome(root, "QA-13")
    assert result == status
    if (
        "related" in command
    ):  # quick tests of the commit are fine, and are not the suite
        assert detail == "no hook runs the tests before a push"


@pytest.mark.parametrize(
    ("rule", "step"),
    [
        ("QA-10", "run: shellcheck scripts/*.sh"),
        ("QA-10", "uses: ludeeus/action-shellcheck@v2"),
        ("QA-11", "run: npx markdownlint-cli2 '**/*.md'"),
    ],
)
def test_a_linter_that_ci_runs_needs_no_hook_in_core(make_repo, outcome, rule, step):
    files = {"scripts/go.sh": "#!/bin/sh\n", ".markdownlint.yaml": "MD013: false\n"}
    assert outcome(make_repo(files), rule)[0] == "fail"
    root = make_repo({**files, ".github/workflows/ci.yml": workflow(step)})
    assert outcome(root, rule)[0] == "pass"
    assert outcome(root, rule, profile="strict")[0] == "fail"


def test_qa_09_accepts_the_linters_of_the_workflows_in_ci(make_repo, outcome):
    path = ".github/workflows/ci.yml"
    one = make_repo({path: workflow("uses: zizmorcore/zizmor-action@v0")})
    assert outcome(one, "QA-09") == ("fail", "no actionlint hook")
    both = make_repo(
        {path: workflow("uses: zizmorcore/zizmor-action@v0", "run: actionlint")}
    )
    assert outcome(both, "QA-09")[0] == "pass"
    note = make_repo({path: workflow("run: make # zizmor: ignore[artipacked]")})
    assert "no zizmor hook" in outcome(note, "QA-09")[1]


COVERED = "run: uv run pytest --cov --cov-branch"


@pytest.mark.parametrize(
    ("files", "steps", "expected"),
    [
        pytest.param(
            {}, (COVERED, "uses: codecov/codecov-action@v5"), "", id="Codecov"
        ),
        pytest.param({}, (f"{COVERED} --cov-fail-under=90",), "", id="a threshold"),
        pytest.param(
            {".coveragerc": "[run]\nbranch = True\n"},
            ("run: pytest --cov", "uses: coverallsapp/github-action@v2"),
            "",
            id=".coveragerc",
        ),
        pytest.param(
            {"setup.cfg": "[coverage:run]\nbranch = no\n"},
            ("run: pytest --cov", "uses: codecov/codecov-action@v5"),
            "the coverage does not count branches (branch = true)",
            id="no branches",
        ),
        pytest.param(
            {},
            (COVERED,),
            "CI does not show the coverage: a summary of the run, Codecov, a threshold",
            id="nobody sees it",
        ),
        pytest.param(
            {}, ("run: pytest",), "no command measures the coverage", id="none"
        ),
    ],
)
def test_tst_02_accepts_a_service_and_a_threshold(
    make_repo, outcome, files, steps, expected
):
    root = make_repo(
        {
            "pyproject.toml": '[project]\nname = "demo"\n',
            ".github/workflows/ci.yml": workflow(*steps),
            **files,
        }
    )
    assert outcome(root, "TST-02") == ("fail" if expected else "pass", expected)
    assert outcome(root, "TST-02", profile="strict")[0] == "fail"


def test_ci_01_needs_no_start_by_hand_in_core(make_repo, outcome):
    text = "on:\n  push:\n  pull_request:\njobs: {}\n"
    root = make_repo({".github/workflows/ci.yml": text})
    assert outcome(root, "CI-01") == ("pass", ".github/workflows/ci.yml")
    assert "cannot be started by hand" in outcome(root, "CI-01", profile="strict")[1]


def test_the_workflow_that_tests_is_found_with_an_unknown_runner(make_repo, repo_of):
    folder = ".github/workflows"
    root = make_repo(
        {
            f"{folder}/a-review.yml": workflow("uses: acme/review@v1"),
            f"{folder}/test.yml": workflow("run: nub run test"),
        }
    )
    assert repo_of(root).ci_workflow == f"{folder}/test.yml"
