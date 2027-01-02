"""Regressions of audit.py fixed on 2026-12-21: each test fails on the code before the fix."""

from __future__ import annotations

import json
import textwrap

import pytest

import audit

PRECOMMIT_MINIMAL = textwrap.dedent("""\
    minimum_pre_commit_version: "4.0.0"
    default_install_hook_types: [pre-commit, commit-msg, pre-push]
    repos: []
""")


# --------------------------------------------------------------------------- QA-05


@pytest.mark.parametrize(
    ("makefile", "status"),
    [
        pytest.param(
            "PRECOMMIT := uv run pre-commit\nsetup:\n\t$(PRECOMMIT) install --install-hooks\n",
            "pass",
            id="a variable in the recipe",
        ),
        pytest.param(
            "TOOL = prek\nsetup:\n\t${TOOL} install\n",
            "pass",
            id="braces",
        ),
        pytest.param(
            "UV ?= uv\nPRECOMMIT = $(UV) run pre-commit\nsetup:\n\t$(PRECOMMIT) install\n",
            "pass",
            id="a variable inside a variable",
        ),
        pytest.param(
            "PRECOMMIT := pre-commit\nPRECOMMIT ?= echo\nsetup:\n\t$(PRECOMMIT) install\n",
            "pass",
            id="?= does not override",
        ),
        pytest.param(
            "HOOKS = pre-commit\nHOOKS += install\nsetup:\n\t$(HOOKS) --install-hooks\n",
            "pass",
            id="+= appends",
        ),
        pytest.param(
            "PRECOMMIT ?= echo\nsetup:\n\t$(PRECOMMIT) install\n",
            "fail",
            id="?= sets an unset variable",
        ),
        pytest.param(
            "setup:\n\t$(PRECOMMIT) install\n",
            "fail",
            id="an undefined variable",
        ),
    ],
)
def test_qa_05_expands_the_make_variables_of_the_setup_recipe(
    make_repo, outcome, makefile, status
):
    root = make_repo(
        {".pre-commit-config.yaml": PRECOMMIT_MINIMAL, "Makefile": makefile}
    )
    result, detail = outcome(root, "QA-05")
    assert result == status, detail
    if status == "fail":
        assert detail == "no command and no document says `pre-commit install`"
        assert (
            "`make setup` does not run `pre-commit install"
            in outcome(root, "QA-05", profile="strict")[1]
        )


# --------------------------------------------------------------------------- CI-08


def workflow_running(*commands: str) -> str:
    steps = "".join(f"      {command}\n" for command in commands)
    return f"on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n{steps}"


@pytest.mark.parametrize(
    ("steps", "problem"),
    [
        pytest.param(
            ["# - run: npm install", "- run: npm ci"], None, id="a commented step"
        ),
        pytest.param(
            ["- run: npm ci # never npm install here"], None, id="a comment after #"
        ),
        pytest.param(
            ["- run: |", "    # npm install ignores the lock", "    npm ci"],
            None,
            id="a comment of the script",
        ),
        pytest.param(["- run: npm install -g pnpm"], None, id="a global tool"),
        pytest.param(["- run: npm install ./demo-1.0.0.tgz"], None, id="a packed file"),
        pytest.param(
            ["- run: npm install"], "npm install instead of npm ci", id="npm install"
        ),
        pytest.param(["- run: npm i"], "npm install instead of npm ci", id="npm i"),
        pytest.param(
            ["- run: pnpm install"],
            "pnpm install without --frozen-lockfile",
            id="pnpm",
        ),
        pytest.param(["- run: pnpm install --frozen-lockfile"], None, id="pnpm frozen"),
        pytest.param(
            ["- run: yarn install"], "yarn install without --immutable", id="yarn"
        ),
        pytest.param(["- run: yarn install --immutable"], None, id="yarn immutable"),
    ],
)
def test_ci_08_reads_commands_not_comments(make_repo, outcome, steps, problem):
    root = make_repo(
        {
            "package.json": "{}",
            "package-lock.json": "{}",
            ".github/workflows/ci.yml": workflow_running(*steps),
        }
    )
    result, detail = outcome(root, "CI-08")
    if problem is None:
        assert result == "pass", detail
    else:
        assert result == "fail"
        assert problem in detail


def test_ci_08_uv_needs_the_lock_enforced(make_repo, outcome):
    files = {
        "pyproject.toml": "[project]\nname = 'x'\n",
        "uv.lock": "version = 1\n",
        ".github/workflows/ci.yml": workflow_running("- run: uv sync"),
    }
    result, detail = outcome(make_repo(files), "CI-08")
    assert result == "fail"
    assert "runs uv without UV_LOCKED=1" in detail
    files[".github/workflows/ci.yml"] = workflow_running("- run: uv sync --locked")
    assert outcome(make_repo(files), "CI-08")[0] == "pass"


@pytest.mark.parametrize(
    ("steps", "locked"),
    [
        (["- run: uv sync --locked"], True),
        (["- run: uv sync --frozen"], True),
        (["- run: uv run --locked pytest"], True),
        (["- run: uv sync --locked # from the lock file"], True),
        (["- run: UV_FROZEN=1 uv sync"], True),
        (["- run: uv sync", "  env:", "    UV_LOCKED: 1"], True),
        (["- uses: astral-sh/setup-uv@v7", "- run: make test"], False),
        # the option of another package manager says nothing of uv
        (["- run: pnpm install --frozen-lockfile", "- run: uv sync"], False),
        (["- run: yarn install --frozen-lockfile", "- run: uv sync"], False),
        (["- run: pnpm install --frozen-lockfile", "- run: uv sync --frozen"], True),
        # a comment sets nothing
        (["# UV_LOCKED is set by the Makefile", "- run: uv sync"], False),
        (["- run: uv sync # --locked comes from the Makefile"], False),
        (["- run: |", "    # uv sync --locked", "    uv sync"], False),
        # a longer name is another variable, a longer option another option
        (["- run: uv sync", "  env:", "    MY_UV_LOCKED_BY: me"], False),
        (["- run: uv sync --locked-down"], False),
    ],
)
def test_ci_08_reads_the_options_of_uv_as_whole_words(
    make_repo, outcome, steps, locked
):
    files = {
        "pyproject.toml": "[project]\nname = 'x'\n",
        "uv.lock": "version = 1\n",
        ".github/workflows/ci.yml": workflow_running(*steps),
    }
    expected = (
        ("pass", "")
        if locked
        else ("fail", ".github/workflows/ci.yml runs uv without UV_LOCKED=1")
    )
    assert outcome(make_repo(files), "CI-08") == expected


def test_ci_08_reads_no_comment_at_the_start_of_a_line(make_repo, outcome):
    files = {
        "pyproject.toml": "[project]\nname = 'x'\n",
        "uv.lock": "version = 1\n",
        ".github/workflows/ci.yml": "# UV_LOCKED comes from the Makefile\n"
        + workflow_running("- run: uv sync"),
    }
    assert outcome(make_repo(files), "CI-08") == (
        "fail",
        ".github/workflows/ci.yml runs uv without UV_LOCKED=1",
    )


# --------------------------------------------------------------------------- TST-06

PACKAGE = json.dumps({"name": "tiny", "version": "1.0.0"})


@pytest.mark.parametrize(
    ("commands", "status"),
    [
        pytest.param(
            [
                "- run: npm pack",
                "- run: tar -xzf tiny-1.0.0.tgz && node package/index.js",
            ],
            "pass",
            id="tar -xzf",
        ),
        pytest.param(
            ["- run: npm pack", "- run: tar xf tiny-*.tgz"], "pass", id="tar xf"
        ),
        pytest.param(
            ["- run: npm install ./tiny-1.0.0.tgz"], "pass", id="npm install of the tgz"
        ),
        pytest.param(
            ["- run: npm pack", "- run: ls *.tgz"], "fail", id="packed, never unpacked"
        ),
        pytest.param(["- run: npm test"], "fail", id="the source tree only"),
    ],
)
def test_tst_06_accepts_a_packed_tgz_unpacked_with_tar(
    make_repo, outcome, commands, status
):
    root = make_repo(
        {
            "package.json": PACKAGE,
            ".github/workflows/ci.yml": workflow_running(*commands),
        }
    )
    assert outcome(root, "TST-06")[0] == status


def test_tst_06_reads_the_recipe_of_the_make_target_ci_calls(make_repo, outcome):
    root = make_repo(
        {
            "package.json": PACKAGE,
            "Makefile": "package-test: ## Test the packed package\n\tnpm pack\n\ttar -xzf tiny-1.0.0.tgz\n",
            ".github/workflows/ci.yml": workflow_running("- run: make package-test"),
        }
    )
    assert outcome(root, "TST-06")[0] == "pass"


# --------------------------------------------------------------------------- CI-11

RELEASE = """\
name: Release
on:
  push:
    tags: ["v*"]
permissions: {{}}
jobs:
  ci:
    uses: ./.github/workflows/ci.yml
  publish:
    needs: [ci]
    runs-on: ubuntu-latest
    timeout-minutes: 10
    environment: release
    permissions:
      id-token: write
      attestations: write
    steps:
{steps}"""

ATTEST = (
    "      - uses: actions/attest@v3\n        with:\n          subject-path: dist/*\n"
)


def release_problems(make_repo, repo_of, steps, files=None):
    root = make_repo(
        {
            ".github/workflows/ci.yml": "name: CI\non: pull_request\njobs: {}\n",
            ".github/workflows/release.yml": RELEASE.format(steps=steps),
            **(files or {}),
        }
    )
    return audit.release_problems(repo_of(root))


TAG_CHECK = "does not check the tag (make release-check)"


@pytest.mark.parametrize(
    "steps",
    [
        pytest.param(
            "      - run: make release-check VERSION=${GITHUB_REF_NAME#v}\n",
            id="make release-check",
        ),
        pytest.param(
            '      - run: test "${GITHUB_REF_NAME#v}" = "$(jq -r .version package.json)"\n',
            id="GITHUB_REF_NAME",
        ),
        pytest.param(
            "      - env:\n          TAG: ${{ github.ref_name }}\n"
            '        run: test "${TAG#v}" = "$(uv version --short)"\n',
            id="github.ref_name",
        ),
        pytest.param(
            "      - name: The version of the manifest is the tag\n"
            '        run: test "v$(uv version --short)" = "$GITHUB_REF"\n',
            id="version before GITHUB_REF",
        ),
    ],
)
def test_ci_11_accepts_an_inline_check_of_the_tag(make_repo, repo_of, steps):
    assert TAG_CHECK not in " ".join(
        release_problems(make_repo, repo_of, steps + ATTEST)
    )


def test_ci_11_without_a_check_of_the_tag(make_repo, repo_of):
    problems = release_problems(make_repo, repo_of, "      - run: uv build\n" + ATTEST)
    assert any(TAG_CHECK in problem for problem in problems)


PYPI = "      - uses: pypa/gh-action-pypi-publish@v1\n"
NOT_ATTESTED = "does not attest the files it publishes"


@pytest.mark.parametrize(
    ("steps", "attested"),
    [
        pytest.param(PYPI, True, id="pypi-publish attests"),
        pytest.param(
            PYPI + "        with:\n          attestations: false\n",
            False,
            id="attestations: false",
        ),
        pytest.param(ATTEST, True, id="actions/attest"),
        pytest.param("      - run: twine upload dist/*\n", False, id="twine"),
    ],
)
def test_ci_11_counts_pypi_publish_as_the_attestation(
    make_repo, repo_of, steps, attested
):
    problems = release_problems(
        make_repo, repo_of, "      - run: make release-check\n" + steps
    )
    assert (not any(NOT_ATTESTED in problem for problem in problems)) is attested


SETUP_NODE = (
    "      - uses: actions/setup-node@v6\n        with:\n          node-version: 24\n"
)
CACHED = "publish uses a cache"


@pytest.mark.parametrize(
    ("package", "steps", "cached"),
    [
        pytest.param(
            {"packageManager": "pnpm@10.0.0"}, SETUP_NODE, True, id="packageManager"
        ),
        pytest.param(
            {"packageManager": "pnpm@10.0.0"},
            SETUP_NODE + "          package-manager-cache: false\n",
            False,
            id="package-manager-cache: false",
        ),
        pytest.param({}, SETUP_NODE, False, id="no packageManager"),
        pytest.param(
            {}, SETUP_NODE + "          cache: pnpm\n", True, id="cache: pnpm"
        ),
        pytest.param({}, "      - uses: actions/cache@v4\n", True, id="actions/cache"),
        pytest.param({}, "      - uses: astral-sh/setup-uv@v7\n", True, id="setup-uv"),
        pytest.param(
            {},
            "      - uses: astral-sh/setup-uv@v7\n        with:\n          enable-cache: false\n",
            False,
            id="setup-uv without cache",
        ),
    ],
)
def test_ci_11_setup_node_caches_when_package_json_names_its_manager(
    make_repo, repo_of, package, steps, cached
):
    files = {"package.json": json.dumps({"name": "x", **package})}
    problems = release_problems(
        make_repo, repo_of, "      - run: make release-check\n" + steps + ATTEST, files
    )
    assert any(CACHED in problem for problem in problems) is cached


def test_ci_11_a_complete_release_passes(make_repo, outcome):
    root = make_repo(
        {
            ".github/workflows/ci.yml": "name: CI\non: pull_request\njobs: {}\n",
            ".github/workflows/release.yml": RELEASE.format(
                steps="      - run: make release-check\n"
                "      - run: gh release create $GITHUB_REF_NAME dist/*\n" + ATTEST
            ),
        }
    )
    assert outcome(root, "CI-11") == ("pass", ".github/workflows/release.yml")


def test_ci_11_release_on_other_events_without_ci_first(make_repo, outcome):
    root = make_repo(
        {
            ".github/workflows/release.yml": "on:\n  push:\n    tags: ['*']\n  workflow_dispatch:\n"
            "jobs:\n  publish:\n    steps:\n      - run: gh release create x\n",
        }
    )
    result, detail = outcome(root, "CI-11")
    assert result == "fail"
    assert "does not run on version tags only" in detail
    assert "does not run the jobs of CI first" in detail


@pytest.mark.parametrize(
    "command",
    [
        "gh release create $GITHUB_REF_NAME",
        "|\n          set -e\n          gh release create $GITHUB_REF_NAME",
    ],
    ids=["one line", "several lines"],
)
def test_ci_11_a_publisher_that_does_not_wait_for_ci(make_repo, repo_of, command):
    steps = "      - run: make release-check\n" + ATTEST
    root = make_repo(
        {
            ".github/workflows/ci.yml": "name: CI\non: pull_request\njobs: {}\n",
            ".github/workflows/release.yml": RELEASE.format(steps=steps).replace(
                "    needs: [ci]\n", ""
            )
            + f"      - run: {command}\n",
        }
    )
    assert (
        ".github/workflows/release.yml: publish does not wait for the jobs of CI"
        in audit.release_problems(repo_of(root))
    )


# --------------------------------------------------------------------------- LAY-07


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("src/app/config.py", "import os\nSETTINGS = dict(os.environ)\n"),
        (
            "src/app/config.py",
            "import os\nfor key, value in os.environ.items(): pass\n",
        ),
        ("src/index.ts", "const { PORT } = process.env;\n"),
        ("src/index.ts", "console.log(import.meta.env.MODE);\n"),
    ],
)
def test_lay_07_is_manual_when_the_code_reads_the_environment_through_a_mapping(
    make_repo, outcome, name, code
):
    root = make_repo(
        {
            name: code,
            ".env.example": "# nothing yet\n",
            ".gitignore": ".env\n",
        }
    )
    result, detail = outcome(root, "LAY-07")
    assert result == "manual"
    assert "through a mapping" in detail


def test_lay_07_through_a_mapping_still_fails_without_an_example(make_repo, outcome):
    root = make_repo(
        {
            "src/app/config.py": "import os\nSETTINGS = dict(os.environ)\n",
            ".gitignore": ".env\n",
        }
    )
    assert outcome(root, "LAY-07") == ("fail", "no .env.example")


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(
            {".env.example": "API_KEY=\nPORT=8000\n", ".gitignore": ".env\n"},
            ("pass", ""),
            id="every name in the example",
        ),
        pytest.param(
            {".env.example": "API_KEY=\n", ".gitignore": ".env\n"},
            ("fail", "the example does not name PORT"),
            id="a name missing",
        ),
        pytest.param(
            {"conf/example/app.env": "API_KEY=\nPORT=\n", ".gitignore": ".env\n"},
            ("pass", ""),
            id="conf/example",
        ),
        pytest.param(
            {".env.example": "API_KEY=\nPORT=\n"},
            ("fail", ".env is not ignored"),
            id=".env not ignored",
        ),
    ],
)
def test_lay_07_the_example_names_every_variable_read_by_name(
    make_repo, outcome, files, expected
):
    code = 'import os\nKEY = os.environ["API_KEY"]\nPORT = os.getenv("PORT")\n'
    root = make_repo({"src/app/config.py": code, **files})
    assert outcome(root, "LAY-07") == expected


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("src/app/run.py", "subprocess.run(cmd, env={**os.environ, 'LANG': 'C'})\n"),
        ("src/app/run.py", "subprocess.run(cmd, env=os.environ, check=True)\n"),
        ("src/index.ts", "spawn(cmd, { env: { ...process.env, LANG: 'C' } });\n"),
    ],
)
def test_lay_07_skips_the_environment_handed_whole_to_a_child_process(
    make_repo, outcome, name, code
):
    root = make_repo({name: code})
    assert outcome(root, "LAY-07") == ("skip", "the code reads no environment variable")


@pytest.mark.parametrize(
    "code",
    [
        "subprocess.run(cmd, env={**os.environ})\nSETTINGS = dict(os.environ)\n",
        "const env = { ...process.env };\nconst value = process.env[name];\n",
    ],
)
def test_lay_07_a_read_beside_a_child_environment_still_counts(
    make_repo, outcome, code
):
    root = make_repo({"src/app/main.py": code, ".gitignore": ".env\n"})
    assert outcome(root, "LAY-07") == ("fail", "no .env.example")


def test_lay_07_a_named_read_beside_a_child_environment_still_counts(
    make_repo, outcome
):
    code = "subprocess.run(cmd, env={**os.environ})\nKEY = os.environ['API_KEY']\n"
    root = make_repo({"src/app/main.py": code, ".gitignore": ".env\n"})
    assert outcome(root, "LAY-07") == ("fail", "no .env.example")


def test_lay_07_skips_when_only_tests_and_tools_read_the_environment(
    make_repo, outcome
):
    root = make_repo(
        {
            "tests/test_x.py": "import os\nos.environ['CI']\n",
            "tools/release.py": "import os\nos.getenv('TOKEN')\n",
        }
    )
    assert outcome(root, "LAY-07") == ("skip", "the code reads no environment variable")


# --------------------------------------------------------------------------- LAY-12


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param({}, ("pass", ""), id="CLAUDE.md imports AGENTS.md"),
        pytest.param({"CLAUDE.md": None}, ("pass", ""), id="no CLAUDE.md"),
        pytest.param(
            {".claude/CLAUDE.md": "@../AGENTS.md\n"},
            ("pass", ""),
            id=".claude/CLAUDE.md imports ../AGENTS.md",
        ),
        pytest.param(
            {"CLAUDE.md": "Read AGENTS.md.\n"},
            ("fail", "CLAUDE.md does not import @AGENTS.md"),
            id="CLAUDE.md without the import",
        ),
        pytest.param(
            {"CLAUDE.md": None, ".claude/CLAUDE.md": "@AGENTS.md\n"},
            ("fail", ".claude/CLAUDE.md does not import @../AGENTS.md"),
            id=".claude/CLAUDE.md with the path of the root",
        ),
        pytest.param(
            {"CLAUDE.md": "nothing\n", ".claude/CLAUDE.md": "nothing\n"},
            (
                "fail",
                (
                    "CLAUDE.md does not import @AGENTS.md; "
                    ".claude/CLAUDE.md does not import @../AGENTS.md"
                ),
            ),
            id="both without the import",
        ),
    ],
)
def test_lay_12_each_claude_md_imports_agents_md_relative_to_its_folder(
    model_with, outcome, files, expected
):
    assert outcome(model_with(files), "LAY-12") == expected


# --------------------------------------------------------------------------- GH-18


def test_gh_18_requires_the_makefile_to_set_allow_update_branch(
    make_repo, outcome, model
):
    model["Makefile"] = model["Makefile"].replace(" -F allow_update_branch=true", "")
    result, detail = outcome(make_repo(model), "GH-18")
    assert result == "fail"
    assert detail == (
        "make github-settings does not set the update button of pull requests (GH-03)"
    )


def test_gh_18_passes_when_the_makefile_sets_every_setting(outcome, model_root):
    assert outcome(model_root, "GH-18") == ("pass", "")


def test_gh_18_lists_allow_update_branch_with_the_settings_of_gh_03():
    assert audit.SETTING_KEYS["the update button of pull requests (GH-03)"] == (
        "allow_update_branch"
    )


def test_gh_18_without_target_or_table(make_repo, outcome, model):
    model["CONTRIBUTING.md"] = model["CONTRIBUTING.md"].replace(
        "## Security settings", "## Settings"
    )
    result, detail = outcome(make_repo(model), "GH-18")
    assert result == "fail"
    assert detail == "CONTRIBUTING.md has no table of the security settings"
    root = make_repo({"Makefile": "help:\n\techo\n"})
    assert outcome(root, "GH-18") == ("fail", "no target github-settings")


# --------------------------------------------------------------------------- fixes after the first suite

TWINE_RELEASE = (
    "on:\n  push:\n    tags: [v*]\npermissions: {}\njobs:\n  publish:\n"
    "    runs-on: ubuntu-latest\n    steps:\n      - run: twine upload dist/*\n"
)
PYPI_RELEASE = TWINE_RELEASE.replace(
    "      - run: twine upload dist/*\n",
    "      - uses: pypa/gh-action-pypi-publish@0123456789abcdef0123456789abcdef01234567\n",
)


def test_sec_05_and_sec_11_apply_to_a_package_uploaded_to_a_registry(
    model_with, outcome
):
    root = model_with({".github/workflows/release.yml": TWINE_RELEASE})
    status, detail = outcome(root, "SEC-05")
    assert status == "fail"
    assert ".github/workflows/release.yml does not run actions/attest" in detail
    assert outcome(root, "SEC-11", profile="strict") == (
        "fail",
        ".github/workflows/release.yml publishes no SBOM",
    )


def test_sec_05_counts_the_attestations_of_the_pypi_action(model_with, outcome):
    root = model_with({".github/workflows/release.yml": PYPI_RELEASE})
    assert "does not run actions/attest" not in outcome(root, "SEC-05")[1]
    off = PYPI_RELEASE + "        with:\n          attestations: false\n"
    root = model_with({".github/workflows/release.yml": off})
    assert "does not run actions/attest" in outcome(root, "SEC-05")[1]


def test_gh_18_does_not_count_a_key_named_in_a_comment(make_repo, outcome, model):
    model["Makefile"] = (
        model["Makefile"]
        .replace(" -F allow_update_branch=true", "")
        .replace(
            "github-settings:",
            "# allow_update_branch is set by hand\ngithub-settings:",
            1,
        )
    )
    result, detail = outcome(make_repo(model), "GH-18")
    assert result == "fail"
    assert "the update button of pull requests (GH-03)" in detail


def test_ci_08_skips_a_lock_file_without_a_workflow(make_repo, outcome):
    root = make_repo({"uv.lock": "version = 1\n", "pyproject.toml": "[project]\n"})
    assert outcome(root, "CI-08") == ("skip", "no workflow")
