"""The audit accepts the tools a project already has: npm, just, Task, tox, nox, scripts/, Renovate."""

from __future__ import annotations

import json
import textwrap

import pytest

import audit
import kanon_reader

TESTS = {"tests/test_one.py": "def test_one():\n    assert True\n"}
PYPROJECT = '[project]\nname = "demo"\n'


def ci(*commands: str) -> str:
    """A workflow that runs these commands."""
    steps = "".join(f"      - run: {command}\n" for command in commands)
    return f"on: pull_request\npermissions: {{}}\njobs:\n  ci:\n    steps:\n{steps}"


def node(**scripts: str) -> str:
    """A package.json with these scripts."""
    return json.dumps({"name": "demo", "scripts": scripts})


RUNNERS = [
    pytest.param(
        {
            "package.json": node(test="vitest run", lint="eslint ."),
            "pnpm-lock.yaml": "",
            "tests/one.test.ts": "",
        },
        ("pnpm lint", "pnpm test"),
        "pnpm run test",
        id="npm scripts",
    ),
    pytest.param(
        {
            "package.json": node(test="xo && npm run unit", unit="ava"),
            "tests/one.test.js": "",
        },
        ("npm test",),
        "npm run test",
        id="one npm script that lints and tests",
    ),
    pytest.param(
        {
            "pyproject.toml": PYPROJECT,
            "justfile": "set shell := ['sh']\nlint:\n    ruff check\n@test *args: lint\n    pytest {{args}}\n",
            **TESTS,
        },
        ("just lint", "just test"),
        "just test",
        id="just",
    ),
    pytest.param(
        {
            "pyproject.toml": PYPROJECT,
            "Taskfile.yml": "version: '3'\ntasks:\n  lint:\n    cmd: ruff check\n  test:\n    cmd: pytest\n",
            **TESTS,
        },
        ("task lint", "task test"),
        "task test",
        id="Task",
    ),
    pytest.param(
        {
            "pyproject.toml": PYPROJECT,
            "Taskfile.yml": "version: '3'\ntasks:\n  style:\n    cmd: |\n      set -e\n      ruff check\n"
            "  suite:\n    cmds:\n      - |\n        set -e\n        pytest\n",
            **TESTS,
        },
        ("task style", "task suite"),
        "task suite",
        id="Task, several lines",
    ),
    pytest.param(
        {
            "pyproject.toml": PYPROJECT
            + "[tool.tox.env_run_base]\ncommands = [['pytest']]\n[tool.tox.env.style]\ncommands = [['pre-commit', 'run']]\n",
            **TESTS,
        },
        ("uv run tox run",),
        "tox",
        id="tox",
    ),
    pytest.param(
        {
            "pyproject.toml": PYPROJECT,
            "noxfile.py": "import nox\n\n\n@nox.session\ndef lint(session):\n    session.run('ruff')\n\n\n@nox.session(python=['3.13'])\ndef tests(session):\n    session.run('pytest')\n",
            **TESTS,
        },
        ("nox",),
        "nox -s tests",
        id="nox",
    ),
    pytest.param(
        {
            "pyproject.toml": PYPROJECT,
            "scripts/lint.sh": "ruff check\n",
            "scripts/test.sh": "pytest\n",
            **TESTS,
        },
        ("bash scripts/lint.sh", "bash scripts/test.sh"),
        "scripts/test.sh",
        id="scripts/",
    ),
]


@pytest.mark.parametrize(("files", "calls", "how"), RUNNERS)
def test_core_accepts_the_runner_a_project_has(make_repo, outcome, files, calls, how):
    root = make_repo({**files, ".github/workflows/ci.yml": ci(*calls)})
    assert outcome(root, "TST-01") == (
        "pass",
        f"1 test file(s); run {how} to see it pass",
    )
    for rule in ("QA-01", "QA-02"):
        status, detail = outcome(root, rule)
        assert status == "pass", detail
        assert outcome(root, rule, profile="strict") == ("fail", "no Makefile")
    assert outcome(root, "TST-01", profile="strict") == ("fail", "no target test")


@pytest.mark.parametrize(("files", "calls", "how"), RUNNERS)
def test_qa_02_wants_ci_to_call_the_commands_of_the_project(
    make_repo, outcome, files, calls, how
):
    root = make_repo({**files, ".github/workflows/ci.yml": ci("echo hello")})
    status, detail = outcome(root, "QA-02")
    assert status == "fail"
    assert f"CI does not call `{how}`" in detail
    assert calls


def test_a_project_without_a_command_still_fails(make_repo, outcome):
    root = make_repo({"package.json": node(dev="vitest"), "tests/one.test.ts": ""})
    assert outcome(root, "TST-01") == (
        "fail",
        "no target test, and no other command tests",
    )
    assert outcome(root, "QA-01") == ("fail", "no Makefile")
    assert outcome(root, "QA-02") == ("fail", "no Makefile")


def test_qa_02_misses_the_lint_of_a_project(make_repo, outcome):
    files = {"package.json": node(test="vitest run"), "tests/one.test.ts": ""}
    root = make_repo({**files, ".github/workflows/ci.yml": ci("npm test")})
    assert outcome(root, "QA-02") == ("fail", "no command to lint")
    # the hooks lint, and pre-commit.ci runs them
    hooks = "ci:\n  autofix_prs: false\nrepos: []\n"
    root = make_repo(
        {
            **files,
            ".github/workflows/ci.yml": ci("npm test"),
            ".pre-commit-config.yaml": hooks,
        }
    )
    assert outcome(root, "QA-02") == (
        "pass",
        "CI calls npm run test; pre-commit run --all-files",
    )


def test_a_makefile_keeps_its_own_rules(model_with, outcome):
    # hooks are no runner: a project whose commands are in a Makefile is judged by it
    root = model_with({"Makefile": "test: ## Run the tests\n\tpytest\n"})
    status, detail = outcome(root, "QA-02")
    assert status == "fail"
    assert detail.startswith("no target setup; no target lint")


def test_tst_02_accepts_a_script_that_measures_the_coverage(make_repo, outcome):
    root = make_repo({"package.json": node(test="vitest run --coverage")})
    assert "no target coverage" not in outcome(root, "TST-02")[1]
    assert "no target coverage" in outcome(root, "TST-02", profile="strict")[1]


def test_just_recipes_reads_the_public_ones():
    text = textwrap.dedent("""\
        version := "1"
        set dotenv-load
        alias t := test

        # the tests
        test path='tests': build
            pytest {{path}}

        [private]
        _hidden:
            echo no
    """)
    assert kanon_reader.just_recipes(text) == {"test": " build\npytest {{path}}"}


# --------------------------------------------------------------------------- Renovate


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        pytest.param(
            "renovate.json",
            '{"extends": ["config:recommended"], "minimumReleaseAge": "7 days"}',
            ("pass", "Renovate waits 7 days (renovate.json)"),
            id="a week",
        ),
        pytest.param(
            ".github/renovate.json5",
            "{\n  // minimumReleaseAge: '9 days',\n  minimumReleaseAge: '2 weeks',\n}\n",
            ("pass", "Renovate waits 14 days (.github/renovate.json5)"),
            id="JSON5, in weeks",
        ),
        pytest.param(
            ".renovaterc",
            '{"packageRules": [{"minimumReleaseAge": "1440 minutes"}]}',
            (
                "fail",
                'Renovate waits 1 of 3 days: set minimumReleaseAge: "3 days" in .renovaterc',
            ),
            id="a day",
        ),
        pytest.param(
            "renovate.json",
            '{"extends": ["config:recommended", ":semanticCommits"]}',
            (
                "fail",
                'Renovate takes a release at once: set minimumReleaseAge: "3 days" in renovate.json',
            ),
            id="no waiting time",
        ),
        pytest.param(
            "renovate.json",
            '{"extends": ["github>acme/renovate-config"]}',
            (
                "manual",
                'renovate.json takes its rules from github>acme/renovate-config: read that it sets minimumReleaseAge: "3 days"',
            ),
            id="a preset of another repository",
        ),
        pytest.param(
            "package.json",
            '{"renovate": {"minimumReleaseAge": "10 days"}}',
            ("pass", "Renovate waits 10 days (package.json)"),
            id="in package.json",
        ),
    ],
)
def test_sec_03_accepts_renovate_with_a_waiting_time(
    make_repo, outcome, name, text, expected
):
    assert outcome(make_repo({name: text}), "SEC-03") == expected


def test_sec_03_asks_renovate_for_a_week_in_strict(make_repo, outcome):
    root = make_repo({"renovate.json": '{"minimumReleaseAge": "3 days"}'})
    assert outcome(root, "SEC-03") == ("pass", "Renovate waits 3 days (renovate.json)")
    assert outcome(root, "SEC-03", profile="strict") == (
        "fail",
        'Renovate waits 3 of 7 days: set minimumReleaseAge: "7 days" in renovate.json',
    )


def test_sec_03_without_dependabot_and_renovate(make_repo, outcome):
    root = make_repo({"package.json": "{}"})
    assert outcome(root, "SEC-03") == (
        "fail",
        "no .github/dependabot.yml and no Renovate",
    )


# --------------------------------------------------------------------------- monorepos and tox


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("turbo run lint test --filter=x", ["lint", "test"]),
        ("turbo lint", ["lint"]),
        ("pnpm -r --parallel run lint", ["lint"]),
        ("pnpm --filter ./packages/* test", ["test"]),
        ("nx run-many -t lint,test", ["lint", "test"]),
        ("nx affected --target=build", ["build"]),
        ("lerna run test", ["test"]),
        ("npm run lint --workspaces", ["lint"]),
        ("npm test -ws", ["test"]),
        ("yarn workspaces foreach -A run lint", ["lint"]),
        ("pnpm lint", []),
        ("echo turbocharged", []),
    ],
)
def test_a_task_of_every_package_is_found(line, names):
    assert kanon_reader.workspace_tasks(line) == names


@pytest.mark.parametrize(
    ("text", "versions"),
    [
        ("[tox]\nenv_list = py310, py314, lint\n", ["3.10", "3.14"]),
        ("[tox]\nenvlist =\n    py3.{13,12}\n    style\n", ["3.12", "3.13"]),
        ("[tox]\nenvlist = py{27,39,310}\n", ["3.9", "3.10"]),
        ("[tox]\nenvlist = py3{10,11}-{a,b}\n", ["3.10", "3.11"]),
        ("[tox]\nenvlist = py3.{10-12}\n", ["3.10", "3.11", "3.12"]),
        ('env_list = ["3.10", "py314", "lint"]\n', ["3.10", "3.14"]),
        ("[tox]\nenvlist = py27, lint\n", []),
        ("[testenv]\ndeps = pytest\n", []),
    ],
)
def test_the_versions_of_tox_are_read(text, versions):
    assert audit.tox_versions(text) == versions


PACKAGE = '[build-system]\n[project]\nname = "demo"\nrequires-python = ">=3.10"\n'
TOX_IN_CI = "on: push\njobs:\n  a:\n    steps:\n      - run: {}\n"


@pytest.mark.parametrize(
    ("command", "tox", "statuses"),
    [
        ("tox run", "[tox]\nenvlist = py310, py314\n", ("pass", "pass")),
        ("tox run", "[tox]\nenvlist = py312, py314\n", ("fail", "pass")),
        ("tox run -e py310", "[tox]\nenvlist = py310\n", ("fail", "fail")),
        (
            "tox",
            "[tox]\nenvlist = py310\n[testenv]\nusedevelop = true\n",
            ("pass", "fail"),
        ),
        (
            "tox",
            "[tox]\nenvlist = py310\n[testenv]\npackage = editable\n",
            ("pass", "fail"),
        ),
    ],
)
def test_tox_tests_the_versions_and_the_built_package(
    make_repo, outcome, command, tox, statuses
):
    root = make_repo(
        {
            "pyproject.toml": PACKAGE,
            "tox.ini": tox,
            ".github/workflows/ci.yml": TOX_IN_CI.format(command),
        }
    )
    assert tuple(outcome(root, name)[0] for name in ("TST-03", "TST-06")) == statuses
    for name in ("TST-03", "TST-06"):
        assert outcome(root, name, profile="strict")[0] == "fail"


@pytest.mark.parametrize(
    ("files", "status"),
    [
        ({"package.json": "{}"}, "pass"),
        ({"package.json": '{"scripts": {"lint": "eslint ."}}'}, "fail"),
        ({"package.json": "{}", "eslint.config.js": ""}, "pass"),
        ({"pyproject.toml": "[project]\n"}, "pass"),
        ({"pyproject.toml": "[tool.ruff]\nline-length = 100\n"}, "fail"),
        ({"pyproject.toml": "", "ruff.toml": '[lint]\nselect = ["PGH"]\n'}, "pass"),
        ({"pyproject.toml": "", "ruff.toml": '[lint]\nselect = ["E"]\n'}, "fail"),
    ],
)
def test_qa_14_asks_the_linters_a_project_uses(make_repo, outcome, files, status):
    assert outcome(make_repo(files), "QA-14")[0] == status


def test_doc_06_waits_for_the_first_release(make_repo, outcome, git):
    root = make_repo({"package.json": '{"private": true}'}, message="✨ feat: x")
    status, detail = outcome(root, "DOC-06")
    assert (status, detail[:24]) == ("skip", "nothing is released yet:")
    assert outcome(root, "DOC-06", profile="strict")[0] == "fail"
    git(root, "tag", "v1.0.0")
    assert outcome(root, "DOC-06")[0] == "manual"


def test_the_environments_of_a_tox_ini_inside_pyproject_are_commands(
    make_repo, repo_of
):
    ini = "[testenv]\ncommands = pytest\n[testenv:style]\ncommands = ruff check\n"
    text = f'{PYPROJECT}[tool.tox]\nlegacy_tox_ini = """\n{ini}"""\n'
    commands = repo_of(make_repo({"pyproject.toml": text})).commands
    assert [item.how for item in commands] == ["tox", "tox run -e style"]
