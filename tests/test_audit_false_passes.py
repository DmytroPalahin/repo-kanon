"""A tool that is installed, printed or skipped is not a tool that runs: the rule still fails.

A rule that passes when it should not is worse than one that fails when it should not: nobody
looks again. Each case stands next to the one that must pass.
"""

from __future__ import annotations

import pytest

import kanon_reader

PYTHON = {
    "pyproject.toml": '[build-system]\n[project]\nname = "x"\nrequires-python = ">=3.10"\n',
    "tests/test_a.py": "def test_a():\n    pass\n",
}
SETUP = {"package.json": '{"scripts": {"prepare": "husky || lefthook install"}}'}


def ci(*lines: str) -> dict[str, str]:
    script = "".join(f"          {line}\n" for line in lines)
    head = "on: [push, pull_request]\njobs:\n  a:\n    steps:\n      - run: |\n"
    return {".github/workflows/ci.yml": head + script}


@pytest.mark.parametrize(
    ("line", "left"),
    [
        ("pip install pytest ruff", ""),
        ("python3 -m pip install -q ruff && ruff check .", "&& ruff check ."),
        ("ruff check . ; pip install mypy", "ruff check . ;"),
        ("sudo apt-get -qq install shellcheck", ""),
        ("uv tool install zizmor", ""),
        ("uv pip install -r requirements.txt; pytest", "; pytest"),
        ("go install github.com/rhysd/actionlint/cmd/actionlint@latest", ""),
        ("npm i -g eslint | cat", "| cat"),
        ("yarn global add prettier", ""),
        ('echo "run gitleaks by hand"', ""),
        ('echo "$VERSION of ruff"', ""),
        ("echo $(pytest --cov)", "$(pytest --cov)"),
        ('echo "## Coverage" >> $GITHUB_STEP_SUMMARY', ">> $GITHUB_STEP_SUMMARY"),
        ("printf 'ruff\\n' && ruff check", "&& ruff check"),
        ("uv run --with ruff ruff check", "uv run --with ruff ruff check"),
        ("pre-commit install", "pre-commit install"),
        ("npm run install-and-test", "npm run install-and-test"),
        ("npx --yes add-licence", "npx --yes add-licence"),
    ],
)
def test_what_installs_or_prints_is_left_out(line, left):
    assert kanon_reader.IDLE.sub("", line).strip() == left


@pytest.mark.parametrize("rule", ["TST-01", "QA-09", "QA-10", "QA-12"])
def test_a_tool_that_ci_only_installs_does_not_run(make_repo, outcome, rule):
    installs = (
        "pip install pytest actionlint-py zizmor \\",
        "  shellcheck-py black ruff mypy",
        "npm install --global markdownlint-cli2",
    )
    files = PYTHON | {"tools/a.sh": "#!/bin/sh\n", "README.md": "# demo\n"}
    root = make_repo(files | ci(*installs))
    assert outcome(root, rule)[0] == "fail"
    runs = (
        "uv run pytest",
        "actionlint",
        "zizmor .",
        "shellcheck tools/a.sh",
        "uv run black --check .",
        "uv run ruff check .",
        "uv run mypy .",
    )
    root = make_repo(files | ci(*installs, *runs))
    assert outcome(root, rule)[0] == "pass"


@pytest.mark.parametrize(
    ("hook", "status"),
    [
        ("gitleaks protect --staged\n", "pass"),
        ("echo 'no gitleaks here'\n", "fail"),
        ("brew install gitleaks\n", "fail"),
    ],
)
def test_a_hook_that_names_gitleaks_has_to_run_it(make_repo, outcome, hook, status):
    root = make_repo(SETUP | {".husky/pre-commit": hook})
    assert outcome(root, "QA-07")[0] == status


@pytest.mark.parametrize(
    ("name", "text", "status"),
    [
        ("lefthook.yml", "# EXAMPLE\n#   pre-push:\n#     jobs: []\n", "fail"),
        ("lefthook.yml", "pre-commit:\n  parallel: true\n", "fail"),
        (
            "lefthook.yml",
            "pre-commit:\n  skip: true\n  jobs:\n    - run: ruff\n",
            "fail",
        ),
        ("lefthook.yml", "pre-commit:\n  jobs:\n    - run: ruff check\n", "pass"),
        (
            "lefthook.yml",
            "pre-commit:\n  scripts:\n    a.sh:\n      runner: sh\n",
            "pass",
        ),
        ("lefthook.yml", "extends:\n  - shared.yml\n", "pass"),
        ("lefthook.yml", "remotes:\n  - git_url: https://x.test/a\n", "pass"),
        (".husky/pre-commit", '#!/bin/sh\n. "$(dirname "$0")/_/husky.sh"\n\n', "fail"),
        (".husky/pre-commit", '. "$(dirname "$0")/_/husky.sh"\nnpm test\n', "pass"),
    ],
)
def test_a_manager_without_a_hook_is_no_hook(make_repo, outcome, name, text, status):
    assert outcome(make_repo(SETUP | {name: text}), "QA-05")[0] == status


@pytest.mark.parametrize(
    ("skip", "status"),
    [("true", "fail"), ("[merge, rebase]", "pass"), ("false", "pass")],
)
def test_a_command_that_lefthook_skips_does_not_run(make_repo, outcome, skip, status):
    text = f"""\
pre-commit:
  commands:
    lint:
      run: npx eslint .
    secrets:
      skip: {skip}
      run: gitleaks protect
"""
    root = make_repo(SETUP | {"lefthook.yml": text})
    assert outcome(root, "QA-07")[0] == status


@pytest.mark.parametrize(
    ("command", "setting", "status"),
    [
        ("tox", "", "pass"),
        ("tox", "skip_missing_interpreters = false\n", "pass"),
        ("tox", "skip_missing_interpreters = True\n", "manual"),
        ("tox --skip-missing-interpreters", "", "manual"),
        ("tox --skip-missing-interpreters false", "", "pass"),
        ("tox run -s", "", "manual"),
    ],
)
def test_tox_may_skip_the_oldest_version(make_repo, outcome, command, setting, status):
    tox = {"tox.ini": f"[tox]\nenv_list = py310, py314\n{setting}"}
    root = make_repo(PYTHON | tox | ci(command))
    assert outcome(root, "TST-03")[0] == status


@pytest.mark.parametrize("profile", ["core", "strict"])
@pytest.mark.parametrize("hook", ["ruff", "ruff-check", "ruff-format", "lint"])
def test_qa_14_sees_ruff_by_the_name_or_the_command_of_a_hook(
    make_repo, outcome, profile, hook
):
    config = f"""\
repos:
  - repo: local
    hooks:
      - id: {hook}
        entry: uv run ruff check
"""
    root = make_repo(PYTHON | {".pre-commit-config.yaml": config})
    status, detail = outcome(root, "QA-14", profile=profile)
    assert status == "fail"
    assert "Ruff does not select PGH" in detail


def test_doc_04_asks_in_strict_for_a_way_and_not_for_a_word(make_repo, outcome):
    text = "# Security\n\nscope, supported, answered within 2 days, protected. {}\n"
    for way, status in (
        ("This is not an e-mail.", "fail"),
        ("Report on https://hackerone.com/demo", "fail"),
        ("Report it privately.", "pass"),
        ("Write to security@demo.test.", "pass"),
    ):
        root = make_repo({"SECURITY.md": text.format(way)})
        assert outcome(root, "DOC-04", profile="strict")[0] == status, way


TITLE = "run: echo ${{ github.event.pull_request.title }}"


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("steps: &steps\n      - run: make", f"steps:\n      - {TITLE}"),
        (
            "env: &env\n      A: 1\n    steps:\n      - run: make",
            f"steps:\n      - {TITLE}",
        ),
        (f"steps:\n      - &title\n        {TITLE}", "steps:\n      - *title"),
        (f"steps: &steps\n      - {TITLE}", "steps: *steps"),
    ],
)
def test_a_job_below_a_yaml_anchor_is_judged(make_repo, outcome, first, second):
    """The reader once took an anchor for a text, stopped there and lost every job after it."""
    text = f"on: pull_request\njobs:\n  one:\n    {first}\n  two:\n    {second}\n"
    root = make_repo({".github/workflows/ci.yml": text})
    status, detail = outcome(root, "CI-09")
    assert status == "fail"
    assert "ci.yml: two: a step" in detail
