"""The audit finds what a project has in another form than the templates of the skill."""

from __future__ import annotations

import json
import time

import pytest

import audit

WORKFLOW = ".github/workflows/tests.yml"
TESTS = (
    "name: Test Suite\non: pull_request\njobs:\n  a:\n    steps:\n      - run: pytest\n"
)
LOGO = "![The logo](logo.png)\n"


# --------------------------------------------------------------------------- DOC-15: the WORKFLOW

SHIELD = "https://img.shields.io/github/actions/workflow/status/o/r"


@pytest.mark.parametrize(
    "badge",
    [
        "https://github.com/o/r/actions/workflows/tests.yml/badge.svg?branch=main",
        "https://github.com/o/r/workflows/Test%20Suite/badge.svg",
        f"{SHIELD}/tests.yml?branch=main",
    ],
)
def test_doc_15_knows_each_address_of_a_badge(make_repo, outcome, badge):
    for image in (
        f"![CI]({badge})",
        f'<img alt="CI" src="{badge}">',
        f"[![CI]({badge})](https://github.com/o/r/actions)",
    ):
        readme = f"# demo\n\n{LOGO}{image}\n\n## Use\n"
        root = make_repo({WORKFLOW: TESTS, "README.md": readme})
        assert outcome(root, "DOC-15") == ("pass", ""), image


@pytest.mark.parametrize(
    "badge",
    [
        pytest.param(
            "![CI](https://github.com/o/r/workflows/Build/badge.svg)", id="no such name"
        ),
        pytest.param(f"![CI]({SHIELD}/old.yml)", id="no such file"),
        pytest.param(
            "[CI](https://github.com/o/r/actions/workflows/tests.yml)",
            id="a link to the workflow",
        ),
        pytest.param(
            "![CI](https://img.shields.io/github/workflow/status/o/r/Tests)",
            id="an address shields.io gave up",
        ),
    ],
)
def test_doc_15_a_badge_of_nothing_is_no_badge(make_repo, outcome, badge):
    readme = f"# demo\n\n{LOGO}{badge}\n\n## Use\n"
    status, detail = outcome(
        make_repo({WORKFLOW: TESTS, "README.md": readme}), "DOC-15"
    )
    assert status == "fail"
    assert detail.startswith("no badge of a workflow before the first ## heading")


BADGE = "https://github.com/o/r/actions/workflows/tests.yml/badge.svg"


@pytest.mark.parametrize(
    ("readme", "status"),
    [
        pytest.param(
            f"demo (d)\n--------\n{LOGO}![CI]({BADGE})\n\nUse\n---\n",
            "pass",
            id="a title underlined like a section",
        ),
        pytest.param(
            f"![CI]({BADGE})\n\nAbout\n-----\n{LOGO}",
            "fail",
            id="a section below the badges",
        ),
        pytest.param(
            f"# demo\n\n![The logo][logo]\n[![CI][ci]][runs]\n\n## Use\n\n[Logo]: logo.png\n[ci]: <{BADGE}>\n",
            "pass",
            id="addresses at the end",
        ),
        pytest.param(
            f"# demo\n\n![Logo][]\n![ci]\n\n## Use\n\n[logo]: logo.png\n[ci]: {BADGE}\n",
            "pass",
            id="labels without a second pair of brackets",
        ),
        pytest.param(
            "# demo\n\n![The logo][logo]\n![CI][ci]\n\n## Use\n\n[other]: logo.png\n",
            "fail",
            id="labels nobody defines",
        ),
    ],
)
def test_doc_15_reads_the_front_of_a_readme(make_repo, outcome, readme, status):
    root = make_repo({WORKFLOW: TESTS, "README.md": readme})
    assert outcome(root, "DOC-15")[0] == status


# --------------------------------------------------------------------------- CI-05: the last job


def gate(name: str = "check", needs: str = "[lint, test]", **keys: str) -> str:
    """CI of two jobs, and a last one."""
    last = {
        "if": "always()",
        "uses": "re-actors/alls-green@v1",
        "jobs": "${{ toJSON(needs) }}",
        **keys,
    }
    return (
        "name: CI\non: pull_request\njobs:\n"
        "  lint:\n    steps:\n      - run: ruff check\n"
        "  test:\n    steps:\n      - run: pytest\n"
        f"  {name}:\n    needs: {needs}\n    if: {last['if']}\n    steps:\n"
        f"      - uses: {last['uses']}\n        with:\n          jobs: {last['jobs']}\n"
    )


@pytest.mark.parametrize(
    ("workflow", "expected"),
    [
        pytest.param(gate(), ("pass", ""), id="another name"),
        pytest.param(
            gate(uses="actions/checkout@v5").replace(
                "      - uses",
                "      - if: contains(needs.*.result, 'failure')\n        run: exit 1\n      - uses",
            ),
            ("pass", ""),
            id="its own command",
        ),
        pytest.param(
            gate(needs="[test]"),
            ("fail", "the job check does not need lint"),
            id="a job is left out",
        ),
        pytest.param(
            gate(**{"if": "success()"}),
            ("fail", "the job check does not run with if: always()"),
            id="skipped when a job fails",
        ),
        pytest.param(
            gate(uses="slackapi/slack-github-action@v2"),
            ("fail", "no job gathers the others"),
            id="a message about the result ends green",
        ),
        pytest.param(
            gate(jobs="all"),
            ("fail", "no job gathers the others"),
            id="reads no result",
        ),
    ],
)
def test_ci_05_finds_the_last_job_by_what_it_does(
    make_repo, outcome, workflow, expected
):
    root = make_repo({".github/workflows/ci.yml": workflow})
    assert outcome(root, "CI-05") == expected
    # the ruleset of the templates requires a check named CI
    assert outcome(root, "CI-05", profile="strict") == (
        "fail",
        "no job named CI gathers the others",
    )


@pytest.mark.parametrize(
    ("job", "status"),
    [
        ("steps:\n      - run: pytest\n", "skip"),
        ("strategy: {matrix: {python: [1, 2]}}\n    steps: []\n", "fail"),
        ("uses: ./.github/workflows/all.yml\n", "fail"),
    ],
)
def test_ci_05_one_job_has_nothing_to_gather(make_repo, outcome, job, status):
    workflow = f"on: pull_request\njobs:\n  test:\n    {job}"
    root = make_repo({".github/workflows/ci.yml": workflow})
    assert outcome(root, "CI-05")[0] == status
    assert outcome(root, "CI-05", profile="strict")[0] == "fail"


# --------------------------------------------------------------------------- CI-06: outdated runs

NO_GROUP = "CI has no concurrency group of github.workflow and github.ref"
NOT_LIMITED = "cancel-in-progress is not limited to pull requests"
PULL = "github.event.pull_request.number"


@pytest.mark.parametrize(
    ("group", "cancel", "problem"),
    [
        (f"${{{{ github.workflow }}}}-${{{{ {PULL} || github.sha }}}}", "true", ""),
        ("ci-${{ github.head_ref || github.run_id }}", "true", ""),
        (
            "${{ github.workflow }}-${{ github.ref }}",
            "${{ github.ref != 'refs/heads/main' }}",
            "",
        ),
        ("ci-${{ github.ref_name }}", "${{ github.ref_name != 'main' }}", ""),
        # a push to the default branch cancels the one before it
        (
            f"${{{{ github.workflow }}}}-${{{{ {PULL} || github.ref }}}}",
            "true",
            NOT_LIMITED,
        ),
        ("ci-${{ github.ref }}", "${{ github.ref == 'refs/heads/main' }}", NOT_LIMITED),
        # another workflow with the same group is cancelled
        ("${{ github.ref }}", "${{ github.event_name == 'pull_request' }}", NO_GROUP),
        # every push has a group of its own
        (
            "ci-${{ github.sha }}",
            "${{ github.event_name == 'pull_request' }}",
            NO_GROUP,
        ),
        ("ci", "${{ github.event_name == 'pull_request' }}", NO_GROUP),
    ],
)
def test_ci_06_reads_what_the_group_does(make_repo, outcome, group, cancel, problem):
    workflow = (
        "on: [pull_request, push]\nconcurrency:\n"
        f"  group: {group}\n  cancel-in-progress: {cancel}\njobs: {{}}\n"
    )
    root = make_repo({".github/workflows/ci.yml": workflow})
    assert outcome(root, "CI-06") == ("fail" if problem else "pass", problem)


def test_ci_06_a_workflow_that_tests_and_releases_has_one_group(make_repo, outcome):
    workflow = (
        "name: CI\non:\n  pull_request:\n  push:\n    tags: [v*]\nconcurrency:\n"
        "  group: ${{ github.workflow }}-${{ github.ref }}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
        "jobs:\n  publish:\n    steps:\n      - run: gh release create v1\n"
    )
    root = make_repo({".github/workflows/all.yml": workflow})
    assert outcome(root, "CI-06") == ("pass", "")


# --------------------------------------------------------------------------- QA-10: samples


@pytest.mark.parametrize(
    ("name", "status"),
    [
        ("spec/fixtures/preserve/script.sh", "skip"),
        ("tests/testdata/run", "skip"),
        ("tests/examples/issue_2745.txt", "skip"),
        ("tests/run.sh", "fail"),
        ("tests/mocks/more", "fail"),
        (".githooks/pre-commit", "fail"),
        ("fixtures.sh", "fail"),
        # the folder says what is data, not the name of a file
        ("scripts/snapshot", "fail"),
        ("scripts/.start", "fail"),
    ],
)
def test_qa_10_leaves_out_what_nobody_runs(make_repo, outcome, name, status):
    root = make_repo({name: "#!/usr/bin/env bash\necho\n"})
    assert outcome(root, "QA-10")[0] == status


def test_qa_14_an_example_in_a_document_switches_nothing_off(make_repo, outcome):
    line = "x = f()  # type: ignore\n"
    documents = {"docs/errors.md": line, "docs/a/b.rst": line, "docs/c.mdx": line}
    assert outcome(make_repo(documents, message="docs: x"), "QA-14") == ("pass", "")
    status, detail = outcome(
        make_repo({"docs/conf.py": line}, message="docs: x"), "QA-14"
    )
    assert (status, detail) == ("fail", f"blanket ignores: docs/conf.py:1:{line[:-1]}")


# --------------------------------------------------------------------------- LAY-07: the system

READS = "import os\n"
MAPPED = (
    "by name the code reads only what the system sets (TERM): see by hand whether "
    "what it reads through a mapping is a setting of the project"
)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        pytest.param(
            'os.getenv("PAGER")\nos.environ.get("XDG_CONFIG_HOME")\n',
            (
                "skip",
                "the code reads only what the system sets: PAGER; XDG_CONFIG_HOME",
            ),
            id="only the system",
        ),
        pytest.param(
            'os.getenv("GITHUB_STEP_SUMMARY")\nos.getenv("GITHUB_TOKEN")\n',
            ("fail", "no .env.example"),
            id="a token is a setting",
        ),
        pytest.param(
            'os.getenv("PATH")\nos.getenv("PATH_TO_DATA")\n',
            ("fail", "no .env.example"),
            id="a longer name",
        ),
        pytest.param(
            'os.getenv("TERM")\ndef read(name):\n    return os.environ.get(name)\n',
            (
                "manual",
                MAPPED,
            ),
            id="the system, and names of others",
        ),
    ],
)
def test_lay_07_asks_for_the_settings_of_the_project(
    make_repo, outcome, code, expected
):
    root = make_repo({"src/app/main.py": READS + code, ".gitignore": ".env\n"})
    assert outcome(root, "LAY-07") == expected


def test_lay_07_the_example_need_not_name_what_the_system_sets(make_repo, outcome):
    root = make_repo(
        {
            "src/index.ts": "const a = process.env.NODE_ENV;\nconst b = process.env.PORT;\n",
            ".env.example": "PORT=3000\n",
            ".gitignore": ".env\n",
        }
    )
    assert outcome(root, "LAY-07") == ("pass", "")


# --------------------------------------------------------------------------- TST-06: what is built

PACKAGE = '[build-system]\n[project]\nname = "demo"\n'
LINT = "skip_install = true\ncommands = ruff check\n"


@pytest.mark.parametrize(
    ("files", "status"),
    [
        pytest.param(
            {"tox.ini": f"[tox]\n[testenv]\ncommands = pytest\n[testenv:lint]\n{LINT}"},
            "pass",
            id="an environment that checks the style",
        ),
        pytest.param(
            {
                "tox.ini": "[testenv]\ncommands = pytest\n[testenv:dev]\nskip_install = true\ncommands = pytest\n"
            },
            "fail",
            id="an environment that tests the source tree",
        ),
        pytest.param(
            {
                "tox.toml": '[env_run_base]\nskip_install = true\ncommands = [["pytest"]]\n'
            },
            "fail",
            id="the base of all of them",
        ),
        pytest.param(
            {
                "pyproject.toml": PACKAGE
                + '[tool.tox.env_run_base]\npackage = "wheel"\ncommands = [[\n    "pytest",\n]]\n'
                "[tool.tox.env.style]\nskip_install = true\n[tool.other]\nno_package = true\n"
            },
            "pass",
            id="tables of pyproject.toml",
        ),
        pytest.param(
            {
                "pyproject.toml": PACKAGE
                + '[tool.tox.env_run_base]\npackage = "editable"\n'
            },
            "fail",
            id="tables that take the source tree",
        ),
        pytest.param(
            {
                "pyproject.toml": PACKAGE
                + '[tool.tox]\nlegacy_tox_ini = """\n[testenv]\ncommands = pytest\n"""\n'
            },
            "pass",
            id="a tox.ini inside pyproject.toml",
        ),
        pytest.param(
            {
                "pyproject.toml": PACKAGE
                + '[tool.tox]\nlegacy_tox_ini = """\n[testenv]\nskip_install = true\n"""\n'
            },
            "fail",
            id="a tox.ini inside that takes the source tree",
        ),
        pytest.param({"pyproject.toml": PACKAGE}, "fail", id="no tox"),
    ],
)
def test_tst_06_reads_which_environments_of_tox_test(make_repo, outcome, files, status):
    ci = "on: push\njobs:\n  a:\n    steps:\n      - run: uv run tox run\n"
    root = make_repo(
        {"pyproject.toml": PACKAGE, ".github/workflows/ci.yml": ci, **files}
    )
    assert outcome(root, "TST-06")[0] == status


@pytest.mark.parametrize(
    ("commands", "status"),
    [
        (
            [
                "python -m build --sdist",
                "cd dist && tar xvf demo*.tar.gz",
                "pip install .",
            ],
            "pass",
        ),
        (["uv build", "tar -xzf dist/demo-1.0.tar.gz", "uv sync"], "pass"),
        (["uv build", "tar -xzf dist/demo-1.0.tar.gz"], "fail"),
        (["tar -xzf dist/demo-1.0.tar.gz", "pip install ."], "fail"),
        (["pip install build", "uv build", "tar -xzf dist/demo-1.0.tar.gz"], "fail"),
        # a tool that CI downloads is not the package
        (["uv build", "tar -xzf gitleaks.tar.gz", "pip install ."], "fail"),
    ],
)
def test_tst_06_accepts_a_source_archive_unpacked_and_installed(
    make_repo, outcome, commands, status
):
    steps = "".join(f"      - run: {json.dumps(line)}\n" for line in commands)
    ci = f"on: push\njobs:\n  a:\n    steps:\n{steps}"
    root = make_repo({"pyproject.toml": PACKAGE, ".github/workflows/ci.yml": ci})
    assert outcome(root, "TST-06")[0] == status


# --------------------------------------------------------------------------- hostile input

MANY = 200_000


def test_long_texts_cost_no_time(make_repo, outcome):
    """A pattern that reads a text again from each of its letters takes minutes here."""
    runs = ("\n" * MANY, " \n" * MANY, "jq " + "-a " * MANY, "[" * MANY)
    commands = (
        "tar " + "x" * MANY,
        "tar x " + "a*" * MANY,
        "tar x *" + ".tar.gz" * MANY,
    )
    images = ("![" * MANY, "![a][" * MANY, "[a" * MANY, "github.com/" * MANY)
    workflow = (
        f"concurrency: {{group: '{'${{' * MANY}'}}\non: pull_request\njobs: {{}}\n"
    )
    root = make_repo({".github/workflows/ci.yml": workflow})
    start = time.perf_counter()
    for text in runs:
        audit.gathers({"steps": [{"run": text}], "env": "needs.a.result"})
    for text in commands:
        assert not audit.tests_the_archive(f"uv build\n{text}\n")
    for text in images:
        audit.front_of(f"# demo\n{text}\n")
    assert outcome(root, "CI-06")[0] == "fail"
    assert time.perf_counter() - start < 30
