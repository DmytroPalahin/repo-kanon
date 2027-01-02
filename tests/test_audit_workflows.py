"""The rules of the workflows judge what a workflow can do, not how it is written."""

from __future__ import annotations

import textwrap

import pytest

PYPROJECT = textwrap.dedent("""\
    [build-system]
    requires = ["uv_build"]
    build-backend = "uv_build"
    [project]
    name = "demo"
    requires-python = ">=3.11"
""")
CHECKOUT_OF_THE_HEAD = textwrap.dedent("""\
    on: {event}
    permissions: {{}}
    jobs:
      build:
        if: {condition}
        steps:
          - uses: actions/checkout@v7
            with:
              ref: {ref}
          - run: make test
""")


def workflow(top: str, job: str = "") -> str:
    """A workflow with these lines at the top and in its only job."""
    body = textwrap.indent(f"{job}\n", "    ") if job else ""
    return f"on: push\n{top}\njobs:\n  build:\n{body}    steps:\n      - run: make\n"


# --------------------------------------------------------------------------- CI-02


@pytest.mark.parametrize(
    ("text", "core"),
    [
        pytest.param(workflow("permissions: {}"), "pass", id="nothing"),
        pytest.param(workflow("permissions:\n  contents: read"), "pass", id="reads"),
        pytest.param(workflow("permissions: read-all"), "pass", id="read-all"),
        pytest.param(
            workflow("", "permissions:\n  contents: write"), "pass", id="each job says"
        ),
        pytest.param(workflow(""), "fail", id="silent"),
        pytest.param(workflow("permissions: write-all"), "fail", id="write-all"),
        pytest.param(
            workflow("permissions:\n  contents: write"), "fail", id="writes for all"
        ),
    ],
)
def test_ci_02_core_accepts_a_token_that_cannot_write(make_repo, outcome, text, core):
    root = make_repo({".github/workflows/ci.yml": text})
    status, detail = outcome(root, "CI-02")
    assert status == core, detail
    strict = "pass" if "permissions: {}" in text else "fail"
    assert outcome(root, "CI-02", profile="strict")[0] == strict


def test_ci_02_names_the_jobs_that_say_nothing(make_repo, outcome):
    root = make_repo({".github/workflows/ci.yml": workflow("")})
    assert outcome(root, "CI-02") == (
        "fail",
        ".github/workflows/ci.yml does not start with permissions: {}, and build states none",
    )


# --------------------------------------------------------------------------- CI-10


def test_ci_10_a_labeler_runs_no_code_of_the_pull_request(make_repo, outcome):
    text = "on: pull_request_target\njobs:\n  label:\n    steps:\n      - uses: actions/labeler@v6\n"
    root = make_repo({".github/workflows/labeler.yml": text})
    status, detail = outcome(root, "CI-10")
    assert status == "manual"
    assert detail.startswith(
        ".github/workflows/labeler.yml runs on pull_request_target"
    )
    assert outcome(root, "CI-10", profile="strict") == (
        "fail",
        ".github/workflows/labeler.yml runs on pull_request_target",
    )


@pytest.mark.parametrize(
    ("event", "ref"),
    [
        ("pull_request_target", "${{ github.event.pull_request.head.sha }}"),
        ("pull_request_target", "${{ github.head_ref }}"),
        ("pull_request_target", "refs/pull/${{ github.event.number }}/merge"),
        ("workflow_run", "${{ github.event.workflow_run.head_sha }}"),
        ("workflow_run", "${{ github.event.workflow_run.head_branch }}"),
    ],
)
def test_ci_10_fails_a_privileged_checkout_of_a_pull_request(
    make_repo, outcome, event, ref
):
    text = CHECKOUT_OF_THE_HEAD.format(event=event, ref=ref, condition="always()")
    root = make_repo({".github/workflows/bad.yml": text})
    status, detail = outcome(root, "CI-10")
    assert status == "fail"
    assert f"runs on {event} and fetches the code of a pull request (build: " in detail


@pytest.mark.parametrize(
    "command",
    [
        "gh pr checkout ${{ github.event.number }}",
        "git fetch origin pull/${{ github.event.number }}/head",
        "|\n          set -e\n          gh pr checkout ${{ github.event.number }}",
        "|\n          set -e\n          git fetch origin pull/${{ github.event.number }}/head",
    ],
)
def test_ci_10_fails_a_privileged_fetch_by_command(make_repo, outcome, command):
    text = f"on: pull_request_target\njobs:\n  build:\n    steps:\n      - run: {command}\n"
    root = make_repo({".github/workflows/bad.yml": text})
    assert outcome(root, "CI-10")[0] == "fail"


def test_ci_10_a_condition_that_keeps_forks_out_leaves_it_to_a_person(
    make_repo, outcome
):
    text = CHECKOUT_OF_THE_HEAD.format(
        event="workflow_run",
        ref="${{ github.event.workflow_run.head_sha }}",
        condition="github.event.workflow_run.event == 'push'",
    )
    root = make_repo({".github/workflows/deploy.yml": text})
    status, detail = outcome(root, "CI-10")
    assert status == "pass"
    assert detail.startswith("read .github/workflows/deploy.yml by hand")


def test_ci_10_the_same_checkout_on_pull_request_is_fine(make_repo, outcome):
    text = CHECKOUT_OF_THE_HEAD.format(
        event="pull_request",
        ref="${{ github.event.pull_request.head.sha }}",
        condition="always()",
    )
    root = make_repo({".github/workflows/ci.yml": text})
    assert outcome(root, "CI-10") == ("pass", "")


# --------------------------------------------------------------------------- TST-03


def matrix(lines: str, name: str = "Tests") -> str:
    """A workflow whose job has this matrix."""
    body = textwrap.indent(textwrap.dedent(lines), "        ")
    return (
        f"name: {name}\non: pull_request\njobs:\n  test:\n    strategy:\n"
        f"      fail-fast: false\n      matrix:\n{body}    steps:\n      - run: pytest\n"
    )


def test_tst_03_reads_the_entries_of_include(make_repo, outcome):
    include = "include:\n  - {python: '3.12'}\n  - {name: Mac, python: '3.12', os: macos-latest}\n  - {python: '3.11'}\n"
    root = make_repo(
        {"pyproject.toml": PYPROJECT, ".github/workflows/tests.yaml": matrix(include)}
    )
    assert outcome(root, "TST-03") == ("pass", "tests 3.12, 3.11")


def test_tst_03_finds_the_matrix_in_another_workflow(make_repo, outcome):
    root = make_repo(
        {
            "pyproject.toml": PYPROJECT,
            ".github/workflows/ci.yml": "name: CI\non: pull_request\njobs: {}\n",
            ".github/workflows/tests.yml": matrix("python-version: ['3.11', '3.12']\n"),
        }
    )
    assert outcome(root, "TST-03") == ("pass", "tests 3.11, 3.12")


def test_tst_03_compares_the_classifiers_with_the_stable_versions(make_repo, outcome):
    classifiers = (
        'classifiers = ["Programming Language :: Python :: 3.11", '
        '"Programming Language :: Python :: 3.12", '
        '"Programming Language :: Python :: 3.15"]\n'
    )
    versions = "python-version: ['3.11', '3.12', 3.12t, 3.15-dev, pypy-3.11]\n"
    root = make_repo(
        {
            "pyproject.toml": PYPROJECT + classifiers,
            ".github/workflows/ci.yml": matrix(versions),
        }
    )
    status, detail = outcome(root, "TST-03")
    assert status == "pass", detail


def test_tst_03_a_computed_matrix_is_read_by_a_person(make_repo, outcome):
    computed = "python-version: ${{ fromJSON(needs.plan.outputs.versions) }}\n"
    root = make_repo(
        {"pyproject.toml": PYPROJECT, ".github/workflows/ci.yml": matrix(computed)}
    )
    assert outcome(root, "TST-03") == (
        "manual",
        "the matrix is computed: read which versions it tests",
    )


# --------------------------------------------------------------------------- the workflow of releases


PUBLISH = "jobs:\n  upload:\n    steps:\n      - run: uv publish\n"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(
            {"publish.yml": f"on:\n  release:\n    types: [published]\n{PUBLISH}"},
            "publish.yml",
            id="a published release",
        ),
        pytest.param(
            {"publish.yml": f"on:\n  push:\n    branches: [main]\n{PUBLISH}"},
            "publish.yml",
            id="a push",
        ),
        pytest.param(
            {
                "docs.yml": "on: release\njobs: {}\n",
                "publish.yml": f"on: workflow_dispatch\n{PUBLISH}",
            },
            "publish.yml",
            id="publishing goes before a trigger",
        ),
        pytest.param(
            {
                "draft.yml": f"on: push\n{PUBLISH}".replace(
                    "uv publish", "gh release create"
                ),
                "publish.yml": f"on: release\n{PUBLISH}",
            },
            "publish.yml",
            id="a registry goes before a draft",
        ),
        pytest.param(
            {
                "a.yml": f"on: push\n{PUBLISH}",
                "tag.yml": "on:\n  push:\n    tags: ['v*']\njobs: {}\n",
            },
            "tag.yml",
            id="a tag goes first",
        ),
        pytest.param({"ci.yml": "on: push\njobs: {}\n"}, None, id="none"),
    ],
)
def test_the_release_workflow_is_found_whatever_starts_it(
    make_repo, repo_of, files, expected
):
    folder = ".github/workflows"
    root = make_repo({f"{folder}/{name}": text for name, text in files.items()})
    assert repo_of(root).release_workflow == (expected and f"{folder}/{expected}")


# --------------------------------------------------------------------------- the workflow of CI


def test_the_workflow_of_ci_is_the_one_that_runs_the_tests(make_repo, repo_of):
    lint = "on: pull_request\njobs:\n  lint:\n    steps:\n      - run: pre-commit run\n"
    root = make_repo(
        {
            ".github/workflows/pre-commit.yaml": lint,
            ".github/workflows/tests.yaml": lint.replace(
                "pre-commit run", "uv run --locked tox run"
            ),
        }
    )
    assert repo_of(root).ci_workflow == ".github/workflows/tests.yaml"
