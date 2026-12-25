"""A repository whose root holds no manifest: the projects in folders of their own stand for it."""

from __future__ import annotations

import json
from pathlib import Path
import re
import time
from typing import Any

import pytest

import audit
import kanon_reader

START = "✨ feat: start the demo"
# what the Python project of the model is made of
PROJECT = (
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    "src/demo/__init__.py",
    "tests/test_demo.py",
)
# the commands of the model that have to follow the project into its folder
FOLLOWING = {
    "Makefile": [
        (
            "PRECOMMIT := $(UV) run pre-commit",
            "PRECOMMIT := $(UV) run --project backend pre-commit",
        ),
        ("\t$(UV) sync\n", "\t$(UV) sync --locked --project backend\n"),
        ("\t$(UV) run pytest\n", "\tcd backend && $(UV) run pytest\n"),
        ("\t$(UV) run pytest --cov", "\tcd backend && $(UV) run pytest --cov"),
        ("\t$(UV) lock --upgrade", "\tcd backend && $(UV) lock --upgrade"),
    ],
    ".pre-commit-config.yaml": [
        ("entry: uv run ruff format", "entry: uv run --project backend ruff format"),
        ("entry: uv run ruff check", "entry: uv run --project backend ruff check"),
        ("entry: uv run ty check", "entry: uv run --directory backend ty check"),
        ("entry: uv run pytest", "entry: uv run --directory backend pytest"),
    ],
    ".github/dependabot.yml": [
        (
            "  - package-ecosystem: uv\n    directory: /\n",
            "  - package-ecosystem: uv\n    directory: /backend\n",
        ),
    ],
}
API = '[project]\nname = "api"\nversion = "1.0.0"\n'
JOBS = '[project]\nname = "jobs"\nversion = "1.0.0"\n'
LOCKED = '[project]\nname = "api"\ndependencies = ["httpx"]\n'
WEB = '{"name": "web", "private": true, "scripts": {"test": "vitest run --coverage"}}'
NOTHING: dict[str, list[str]] = {"node": [], "python": []}


def below(
    model: dict[str, str], changes: dict[str, str] | None = None
) -> dict[str, str]:
    """The model with its Python project in backend/, and then a few files changed."""
    files: dict[str, str] = {}
    for name, text in model.items():
        moved = text
        for old, new in FOLLOWING.get(name, []):
            assert old in moved, (name, old)
            moved = moved.replace(old, new)
        files[f"backend/{name}" if name in PROJECT else name] = moved
    return {**files, **(changes or {})}


def every_rule(repo: kanon_reader.Repo) -> dict[str, str]:
    return {rule: check(repo)[0] for rule, check in audit.CHECKS.items()}


def web(**keys: object) -> str:
    return json.dumps({"name": "web", "private": True, **keys})


# --------------------------------------------------------------------------- the same project, one folder down


@pytest.mark.parametrize("profile", ["core", "strict"])
def test_a_project_one_folder_down_is_judged_as_at_the_root(
    make_repo, repo_of, model, profile
):
    at_root = every_rule(repo_of(make_repo(model, message=START), profile=profile))
    moved = repo_of(make_repo(below(model), message=START), profile=profile)
    assert moved.at_root == frozenset()
    assert moved.homes == {"node": [], "python": ["backend/"]}
    differing = {
        rule: (status, audit.CHECKS[rule](moved))
        for rule, status in at_root.items()
        if audit.CHECKS[rule](moved)[0] != status
    }
    assert differing == {}


# --------------------------------------------------------------------------- where the code lives


@pytest.mark.parametrize(
    ("files", "at_root", "homes"),
    [
        ({"pyproject.toml": API}, {"python"}, {"node": [], "python": [""]}),
        ({"setup.py": ""}, {"python"}, {"node": [], "python": [""]}),
        ({"requirements.txt": ""}, {"python"}, {"node": [], "python": [""]}),
        (
            {"pyproject.toml": API, "package.json": WEB},
            {"node", "python"},
            {"node": [""], "python": [""]},
        ),
        (
            {"backend/pyproject.toml": API, "frontend/package.json": WEB},
            set(),
            {"node": ["frontend/"], "python": ["backend/"]},
        ),
        (
            {"services/api/pyproject.toml": API, "services/jobs/pyproject.toml": JOBS},
            set(),
            {"node": [], "python": ["services/api/", "services/jobs/"]},
        ),
        # a manifest at the root speaks for the repository
        (
            {"package.json": WEB, "backend/pyproject.toml": API},
            {"node"},
            {"node": [""], "python": []},
        ),
        (
            {"requirements.txt": "", "frontend/package.json": WEB},
            {"python"},
            {"node": [], "python": [""]},
        ),
        # also the one of a stack the audit does not read
        ({"go.mod": "module x\n", "web/package.json": WEB}, set(), NOTHING),
        ({"Cargo.toml": "", "bindings/python/pyproject.toml": API}, set(), NOTHING),
        ({"Api.csproj": "", "web/package.json": WEB}, set(), NOTHING),
        ({"build.gradle.kts": "", "web/package.json": WEB}, set(), NOTHING),
        ({"CMakeLists.txt": "", "web/package.json": WEB}, set(), NOTHING),
        # one of them below the root says nothing of the root
        (
            {"server/go.mod": "module x\n", "web/package.json": WEB},
            set(),
            {"node": ["web/"], "python": []},
        ),
        (
            {"my.gomod": "", "web/package.json": WEB},
            set(),
            {"node": ["web/"], "python": []},
        ),
        # the site of the documentation is not what the repository is written in
        ({"docs/package.json": WEB}, set(), NOTHING),
        ({"website/package.json": WEB}, set(), NOTHING),
        ({"docs/site/package.json": WEB}, set(), NOTHING),
        ({"docs/viewer/package.json": WEB}, set(), NOTHING),
        ({"tools/website/package.json": WEB}, set(), NOTHING),
        (
            {"www/package.json": WEB, "backend/pyproject.toml": API},
            set(),
            {"node": [], "python": ["backend/"]},
        ),
        (
            {"docs-tool/package.json": WEB},
            set(),
            {"node": ["docs-tool/"], "python": []},
        ),
        ({"mysite/package.json": WEB}, set(), {"node": ["mysite/"], "python": []}),
        # the members of a workspace are no projects of their own
        (
            {
                "pnpm-workspace.yaml": "packages:\n  - packages/*\n",
                "packages/a/package.json": WEB,
            },
            set(),
            NOTHING,
        ),
        ({"README.md": ""}, set(), NOTHING),
    ],
)
def test_the_code_lives_at_the_root_or_in_the_projects_that_stand_for_it(
    make_repo, repo_of, files, at_root, homes
):
    repo = repo_of(make_repo(files))
    assert repo.at_root == at_root
    assert repo.homes == homes
    assert (repo.python, repo.node) == (bool(homes["python"]), bool(homes["node"]))
    assert repo.holds_code is bool(homes["python"] or homes["node"])


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (
            {"backend/pyproject.toml": API + '[project.scripts]\napi = "api:main"\n'},
            True,
        ),
        ({"frontend/package.json": web(scripts={"start": "node ."})}, True),
        ({"cli/package.json": web(version="1.0.0", bin={"cli": "cli.js"})}, True),
        ({"backend/pyproject.toml": API, "frontend/package.json": WEB}, False),
        # the root decides: what a project below it runs is not asked
        (
            {
                "pyproject.toml": API,
                "tool/package.json": web(scripts={"start": "node ."}),
            },
            False,
        ),
        ({"pyproject.toml": API + '[project.scripts]\napi = "api:main"\n'}, True),
        ({"package.json": web(scripts={"start": "node ."})}, True),
        ({"package.json": web(bin="cli.js")}, True),
    ],
)
def test_a_project_that_stands_for_the_root_can_be_what_people_run(
    make_repo, repo_of, files, expected
):
    assert repo_of(make_repo(files)).runnable is expected


def test_the_ecosystems_of_dependabot_stay_those_of_the_root(make_repo, repo_of):
    files = {"backend/pyproject.toml": API, "frontend/package.json": WEB}
    assert repo_of(make_repo(files)).ecosystems == set()
    assert repo_of(make_repo({"pyproject.toml": API})).ecosystems == {"pip"}
    assert repo_of(make_repo({"package.json": WEB})).ecosystems == {"npm"}


def test_the_version_is_the_one_of_the_root(make_repo, repo_of):
    assert repo_of(make_repo({"backend/pyproject.toml": API})).version is None
    assert repo_of(make_repo({"pyproject.toml": API})).version == "1.0.0"
    both = {"pyproject.toml": API, "package.json": web(version="3.0.0")}
    assert repo_of(make_repo(both)).version == "1.0.0"


@pytest.mark.parametrize(
    ("name", "known"),
    [
        ("go.mod", True),
        ("Cargo.toml", True),
        ("pom.xml", True),
        ("build.gradle", True),
        ("settings.gradle.kts", True),
        ("Gemfile", True),
        ("demo.gemspec", True),
        ("Demo.sln", True),
        ("deno.jsonc", True),
        ("MODULE.bazel", True),
        ("WORKSPACE", True),
        # the manifests the audit reads, and files that are none
        ("pyproject.toml", False),
        ("package.json", False),
        ("Makefile", False),
        ("go.mod.bak", False),
        ("Gemfile.lock", False),
        # at the root alone
        ("tools/go.mod", False),
        ("crates/demo/Cargo.toml", False),
    ],
)
def test_the_manifest_of_another_stack_is_known_at_the_root(name, known):
    assert bool(kanon_reader.OTHER_STACK.match(name)) is known


@pytest.mark.parametrize(
    ("folder", "a_site"),
    [
        ("docs", True),
        ("doc", True),
        ("documentation", True),
        ("website", True),
        ("site", True),
        ("www", True),
        ("docs-api", False),
        ("mysite", False),
        ("web", False),
        ("backend", False),
    ],
)
def test_the_folder_of_a_site_is_known_by_its_whole_name(folder, a_site):
    assert bool(kanon_reader.BESIDE_THE_CODE.match(folder)) is a_site


# --------------------------------------------------------------------------- the scripts of a project


def scripts(repo: kanon_reader.Repo) -> dict[str, str]:
    return {
        item.how: item.body for item in repo.commands if item.runner == "package.json"
    }


def test_the_scripts_of_a_project_are_commands_run_from_its_folder(make_repo, repo_of):
    files = {
        "frontend/package.json": web(
            packageManager="pnpm@11.2.0", scripts={"test": "vitest run"}
        ),
        "admin/package.json": web(scripts={"lint": "eslint ."}),
        "admin/yarn.lock": "",
        "apps/shop/package.json": web(scripts={"test": "jest"}),
        "apps/shop/bun.lock": "",
        "apps/blog/package.json": web(scripts={"build": "astro build"}),
        "apps/blog/pnpm-lock.yaml": "",
        "notes/package.json": web(scripts={"check": "tsc"}),
        # the lock file of another folder says nothing of this one
        "pnpm-lock.yaml": "",
    }
    assert scripts(repo_of(make_repo(files))) == {
        "cd admin && yarn run lint": "eslint .",
        "cd apps/blog && pnpm run build": "astro build",
        "cd apps/shop && bun run test": "jest",
        "cd frontend && pnpm run test": "vitest run",
        "cd notes && npm run check": "tsc",
    }


def test_the_scripts_at_the_root_are_run_as_before(make_repo, repo_of):
    files = {
        "package.json": web(scripts={"test": "jest"}),
        "yarn.lock": "",
        "tool/package.json": web(scripts={"lint": "eslint ."}),
    }
    assert scripts(repo_of(make_repo(files))) == {"yarn run test": "jest"}


@pytest.mark.parametrize("folder", ["my app", "a;b", "$(id)", "a`b", "x" * 81])
def test_a_folder_that_is_more_than_a_name_gives_no_command(make_repo, repo_of, folder):
    repo = repo_of(make_repo({f"{folder}/package.json": web(scripts={"test": "jest"})}))
    assert repo.homes["node"] == [f"{folder}/"]
    assert scripts(repo) == {}


def test_the_scripts_of_a_few_projects_only_are_commands(make_repo, repo_of):
    files = {
        f"app{number:02}/package.json": web(scripts={"test": "jest"})
        for number in range(25)
    }
    repo = repo_of(make_repo(files))
    assert len(repo.homes["node"]) == 25
    assert len(scripts(repo)) == kanon_reader.MOST_SCRIPTED == 20
    assert "cd app19 && npm run test" in scripts(repo)
    assert "cd app20 && npm run test" not in scripts(repo)


@pytest.mark.parametrize(
    "step",
    [
        "npm test",
        "npm run test",
        "npm --prefix frontend run test",
        "pnpm --dir frontend test",
        "cd frontend && yarn test",
    ],
)
def test_ci_is_followed_into_the_script_of_a_project(make_repo, repo_of, step):
    files = {
        "frontend/package.json": WEB,
        ".github/workflows/ci.yml": (
            "on: push\njobs:\n  web:\n    runs-on: ubuntu-latest\n    defaults:\n      run:\n"
            f"        working-directory: frontend\n    steps:\n      - run: {step}\n"
        ),
    }
    lines = [line for line, _ in repo_of(make_repo(files)).checking]
    assert "vitest run --coverage" in lines


def test_ci_is_not_followed_into_a_project_beside_a_root_manifest(make_repo, repo_of):
    files = {
        "package.json": web(scripts={"lint": "eslint ."}),
        "frontend/package.json": WEB,
        ".github/workflows/ci.yml": "on: push\njobs:\n  web:\n    runs-on: ubuntu-latest\n    steps:\n      - run: npm test\n",
    }
    lines = [line for line, _ in repo_of(make_repo(files)).checking]
    assert "vitest run --coverage" not in lines


# --------------------------------------------------------------------------- the rules that read the code


@pytest.mark.parametrize(
    "files",
    [
        {"go.mod": "module x\n", "web/package.json": WEB},
        {"docs/package.json": WEB},
        {"README.md": ""},
    ],
)
def test_no_code_is_found_beside_another_stack_or_in_a_site(make_repo, outcome, files):
    for rule in ("LAY-08", "QA-12", "TST-01", "TST-02", "TST-07"):
        assert outcome(make_repo(files), rule) == ("skip", "no code: no manifest")


def test_the_rules_of_the_code_are_asked_of_a_project_below_the_root(
    make_repo, outcome
):
    files = {"backend/pyproject.toml": API, "frontend/package.json": web(scripts={})}
    root = make_repo(files)
    assert outcome(root, "LAY-08") == ("fail", "docs/ARCHITECTURE.md is missing")
    assert outcome(root, "TST-01") == (
        "fail",
        "no target test, and no other command tests; no test file (tests/)",
    )
    assert outcome(root, "QA-12") == (
        "fail",
        (
            "no formatter hook (node); no formatter hook (python); no linter hook (node); "
            "no linter hook (python); no type checker hook (python)"
        ),
    )
    assert outcome(root, "LAY-10")[0] == "manual"


def test_tst_01_passes_with_a_command_and_a_test_below_the_root(make_repo, outcome):
    files = {
        "backend/pyproject.toml": API,
        "backend/tests/test_api.py": "def test_it():\n    pass\n",
        "Makefile": "test:\n\tcd backend && uv run pytest\n",
    }
    assert outcome(make_repo(files), "TST-01") == (
        "pass",
        "1 test file(s); run make test to see it pass",
    )
    files = {"frontend/package.json": WEB, "frontend/src/add.test.ts": ""}
    assert outcome(make_repo(files), "TST-01") == (
        "pass",
        "1 test file(s); run cd frontend && npm run test to see it pass",
    )


def test_lay_02_reads_the_gitignore_of_the_root_and_of_each_project(make_repo, outcome):
    files = {
        ".gitignore": "*.log\n",
        "backend/pyproject.toml": API,
        "jobs/pyproject.toml": JOBS,
        "frontend/package.json": WEB,
    }
    assert outcome(make_repo(files), "LAY-02") == (
        "fail",
        (
            "backend: nothing for Python (__pycache__, .venv); "
            "jobs: nothing for Python (__pycache__, .venv); "
            "frontend: nothing for Node (node_modules)"
        ),
    )
    files.update(
        {"backend/.gitignore": ".venv/\n", "frontend/.gitignore": "node_modules\n"}
    )
    assert outcome(make_repo(files), "LAY-02") == (
        "fail",
        "jobs: nothing for Python (__pycache__, .venv)",
    )
    files[".gitignore"] = "__pycache__/\nnode_modules/\n"
    del files["backend/.gitignore"], files["frontend/.gitignore"]
    assert outcome(make_repo(files), "LAY-02")[0] == "pass"


def test_lay_02_does_not_read_the_gitignore_of_a_project_beside_a_root_manifest(
    make_repo, outcome
):
    files = {
        ".gitignore": "*.log\n",
        "pyproject.toml": API,
        "frontend/package.json": WEB,
        "frontend/.gitignore": "node_modules\n.venv\n",
    }
    assert outcome(make_repo(files), "LAY-02") == (
        "fail",
        "nothing for Python (__pycache__, .venv)",
    )


RUNTIME = "backend: no .python-version; frontend: no .nvmrc and no packageManager in package.json"


@pytest.mark.parametrize(
    ("more", "expected"),
    [
        ({}, ("fail", RUNTIME)),
        (
            {"backend/.python-version": "3.13\n", "frontend/.nvmrc": "24\n"},
            ("pass", "no project names a dependency to lock"),
        ),
        (
            {".python-version": "3.13\n", ".node-version": "24\n"},
            ("pass", "no project names a dependency to lock"),
        ),
        (
            {".python-version": "3.13\n", "frontend/.node-version": "24\n"},
            ("pass", "no project names a dependency to lock"),
        ),
        (
            {
                "backend/.python-version": "3.13\n",
                "frontend/package.json": web(packageManager="pnpm@11.2.0", scripts={}),
            },
            ("pass", "no project names a dependency to lock"),
        ),
        # the file of another project says nothing of this one
        (
            {"frontend/.python-version": "3.13\n", "backend/.nvmrc": "24\n"},
            ("fail", RUNTIME),
        ),
    ],
)
def test_lay_05_asks_the_runtime_of_each_project_that_stands_for_the_root(
    make_repo, outcome, more, expected
):
    files = {"backend/pyproject.toml": API, "frontend/package.json": WEB, **more}
    assert outcome(make_repo(files), "LAY-05") == expected


def test_lay_05_asks_no_lock_file_of_a_root_without_a_manifest(make_repo, outcome):
    files = {
        "backend/pyproject.toml": LOCKED,
        "backend/.python-version": "3.13\n",
        "backend/uv.lock": "",
    }
    status, detail = outcome(make_repo(files), "LAY-05")
    assert (status, detail.split(";")[0]) == ("pass", "lock file backend/uv.lock")
    del files["backend/uv.lock"]
    assert outcome(make_repo(files), "LAY-05") == ("fail", "backend has no lock file")


def test_lay_05_asks_the_runtime_of_the_root_alone_where_it_has_a_manifest(
    make_repo, outcome
):
    files = {
        "pyproject.toml": API,
        "uv.lock": "",
        ".python-version": "3.13\n",
        "frontend/package.json": WEB,
    }
    assert outcome(make_repo(files), "LAY-05")[0] == "pass"


def test_lay_10_finds_import_linter_in_the_manifest_of_a_project(make_repo, outcome):
    files = {
        "backend/pyproject.toml": API + "[tool.importlinter]\nroot_package = 'api'\n"
    }
    assert outcome(make_repo(files), "LAY-10") == (
        "pass",
        "layers checked by backend/pyproject.toml (import-linter)",
    )


PGH = "backend: Ruff does not select PGH, which refuses a blanket noqa"


@pytest.mark.parametrize(
    ("more", "expected"),
    [
        (
            {"backend/pyproject.toml": API + "[tool.ruff.lint]\nselect = ['E']\n"},
            ("fail", PGH),
        ),
        (
            {
                "backend/pyproject.toml": API
                + "[tool.ruff.lint]\nselect = ['E', 'PGH']\n"
            },
            ("pass", ""),
        ),
        ({"backend/ruff.toml": "[lint]\nselect = ['E']\n"}, ("fail", PGH)),
        ({"backend/ruff.toml": "[lint]\nselect = ['PGH']\n"}, ("pass", "")),
        ({"backend/.ruff.toml": "select = ['ALL']\n"}, ("pass", "")),
        ({"backend/.ruff.toml": "select = ['E']\n"}, ("fail", PGH)),
        # Ruff reads the configuration nearest to the file
        ({"ruff.toml": "[lint]\nselect = ['PGH']\n"}, ("pass", "")),
        ({"ruff.toml": "[lint]\nselect = ['E']\n"}, ("fail", PGH)),
        (
            {
                "ruff.toml": "[lint]\nselect = ['PGH']\n",
                "backend/pyproject.toml": API + "[tool.ruff.lint]\nselect = ['E']\n",
            },
            ("fail", PGH),
        ),
        (
            {
                "ruff.toml": "[lint]\nselect = ['E']\n",
                "backend/ruff.toml": "[lint]\nselect = ['PGH']\n",
            },
            ("pass", ""),
        ),
        # the configuration of another project says nothing of this one
        (
            {"jobs/pyproject.toml": JOBS + "[tool.ruff.lint]\nselect = ['E']\n"},
            ("fail", "jobs: " + PGH[9:]),
        ),
        # without Ruff there is nothing to set
        ({}, ("pass", "")),
    ],
)
def test_qa_14_reads_the_configuration_of_ruff_of_each_project(
    make_repo, outcome, more, expected
):
    files = {"backend/pyproject.toml": API, **more}
    assert outcome(make_repo(files, message=START), "QA-14") == expected


def test_qa_14_reads_the_configuration_of_eslint_in_the_manifest_of_a_project(
    make_repo, outcome
):
    files = {"frontend/package.json": web(devDependencies={"eslint": "9.0.0"})}
    assert outcome(make_repo(files, message=START), "QA-14", profile="strict") == (
        "fail",
        "ESLint does not report unused disable directives",
    )
    settings = {"reportUnusedDisableDirectives": True}
    files = {
        "frontend/package.json": web(
            devDependencies={"eslint": "9.0.0"}, eslintConfig=settings
        )
    }
    assert outcome(make_repo(files, message=START), "QA-14", profile="strict") == (
        "pass",
        "",
    )
    # beside a manifest at the root, the one of the root is read
    files["package.json"] = web(devDependencies={"eslint": "9.0.0"})
    assert (
        outcome(make_repo(files, message=START), "QA-14", profile="strict")[0] == "fail"
    )


def test_tst_02_asks_the_branches_of_each_project_in_core(make_repo, outcome, model):
    changes = {
        "backend/pyproject.toml": model["pyproject.toml"].replace("branch = true", "")
    }
    assert outcome(make_repo(below(model, changes)), "TST-02") == (
        "fail",
        "backend: the coverage does not count branches (branch = true)",
    )
    for name, text in (
        (".coveragerc", "[run]\nbranch = True\n"),
        ("setup.cfg", "[coverage:run]\nbranch = true\n"),
        ("tox.ini", "[coverage:run]\nbranch = 1\n"),
    ):
        own = {**changes, f"backend/{name}": text}
        assert outcome(make_repo(below(model, own)), "TST-02")[0] == "pass"
        # the file of the root is the one of no project
        beside = {**changes, name: text}
        assert outcome(make_repo(below(model, beside)), "TST-02")[0] == "fail"
    flag = {
        **changes,
        "Makefile": below(model)["Makefile"].replace("--cov ", "--cov --cov-branch "),
    }
    assert outcome(make_repo(below(model, flag)), "TST-02")[0] == "pass"


def test_tst_02_asks_the_branches_of_each_project_in_strict(make_repo, outcome, model):
    assert outcome(make_repo(below(model)), "TST-02", profile="strict") == ("pass", "")
    changes = {
        "backend/pyproject.toml": model["pyproject.toml"].replace("branch = true", ""),
        "jobs/pyproject.toml": JOBS,
        "worker/pyproject.toml": JOBS.replace("jobs", "worker")
        + "[tool.coverage.run]\nbranch = true\n",
    }
    assert outcome(make_repo(below(model, changes)), "TST-02", profile="strict") == (
        "fail",
        (
            "backend: [tool.coverage.run] does not set branch = true; "
            "jobs: [tool.coverage.run] does not set branch = true"
        ),
    )


def test_tst_07_reads_the_settings_of_pytest_of_each_project(make_repo, outcome):
    strict = "[tool.pytest.ini_options]\naddopts = ['--strict-config', '--strict-markers']\nfilterwarnings = ['error']\n"
    files = {"backend/pyproject.toml": API + strict, "jobs/pyproject.toml": JOBS}
    assert outcome(make_repo(files), "TST-07") == (
        "fail",
        'jobs: filterwarnings does not start with "error"; jobs: pytest is not strict (strict = true)',
    )
    files["jobs/pyproject.toml"] = (
        JOBS + "[tool.pytest]\nstrict = true\nfilterwarnings = ['error']\n"
    )
    assert outcome(make_repo(files), "TST-07") == ("pass", "")
    # the settings at the root are those of no project
    files = {
        "backend/pyproject.toml": API,
        "pytest.ini": "[pytest]\nfilterwarnings = error\n",
    }
    assert outcome(make_repo(files), "TST-07")[0] == "fail"


def test_tst_07_is_for_a_person_where_the_projects_are_of_node_alone(
    make_repo, outcome
):
    assert outcome(make_repo({"frontend/package.json": WEB}), "TST-07") == (
        "manual",
        "make the test runner fail on a warning",
    )


# --------------------------------------------------------------------------- the lock files below the root


UV_CI = "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: uv sync%s\n"


def test_ci_08_reads_the_lock_file_of_a_project(make_repo, outcome):
    files = {
        "backend/pyproject.toml": LOCKED,
        "backend/uv.lock": "",
        ".github/workflows/ci.yml": UV_CI % "",
    }
    assert outcome(make_repo(files), "CI-08") == (
        "fail",
        ".github/workflows/ci.yml runs uv without UV_LOCKED=1",
    )
    files[".github/workflows/ci.yml"] = UV_CI % " --locked"
    assert outcome(make_repo(files), "CI-08") == ("pass", "")
    del files["backend/uv.lock"]
    assert outcome(make_repo(files), "CI-08") == ("skip", "no lock file")


def test_ci_08_asks_uv_of_its_own_lock_file_alone(make_repo, outcome):
    files = {
        "frontend/package.json": web(dependencies={"react": "19.2.0"}),
        "frontend/package-lock.json": "{}",
        "notes/uv.lock.md": "",
        ".github/workflows/ci.yml": UV_CI % "",
    }
    assert outcome(make_repo(files), "CI-08") == ("pass", "")


@pytest.mark.parametrize(
    ("attributes", "expected"),
    [
        ("", ("fail", "backend/uv.lock is not marked linguist-generated")),
        ("uv.lock linguist-generated\n", ("pass", "")),
        ("*.lock linguist-generated\n", ("pass", "")),
        ("backend/uv.lock linguist-generated\n", ("pass", "")),
        ("/backend/uv.lock linguist-generated\n", ("pass", "")),
        ("backend/*.lock linguist-generated\n", ("pass", "")),
        ("backend/** linguist-generated\n", ("pass", "")),
        ("**/uv.lock linguist-generated\n", ("pass", "")),
        (
            # a folder gives no file an attribute
            "backend/ linguist-generated\n",
            ("fail", "backend/uv.lock is not marked linguist-generated"),
        ),
        (
            "frontend/uv.lock linguist-generated\n",
            ("fail", "backend/uv.lock is not marked linguist-generated"),
        ),
        (
            "/uv.lock linguist-generated\n",
            ("fail", "backend/uv.lock is not marked linguist-generated"),
        ),
        (
            "uv.lock text\n",
            ("fail", "backend/uv.lock is not marked linguist-generated"),
        ),
    ],
)
def test_lay_03_asks_the_lock_file_of_a_project_to_be_marked(
    make_repo, outcome, attributes, expected
):
    files = {
        ".gitattributes": "* text=auto eol=lf\n" + attributes,
        "backend/pyproject.toml": LOCKED,
        "backend/uv.lock": "",
    }
    assert outcome(make_repo(files), "LAY-03") == expected


NPM = web(dependencies={"react": "19.2.0"})


def test_sec_13_reads_the_lock_files_of_the_projects(make_repo, outcome):
    files = {
        "backend/pyproject.toml": LOCKED,
        "backend/uv.lock": "",
        "frontend/package.json": NPM,
        "frontend/package-lock.json": "{}",
    }
    assert outcome(make_repo(files), "SEC-13") == (
        "fail",
        (
            "backend: uv takes a release at once: set tool.uv.exclude-newer in backend/pyproject.toml; "
            "frontend: npm takes a release at once: set min-release-age in frontend/.npmrc"
        ),
    )
    files["backend/pyproject.toml"] = LOCKED + '[tool.uv]\nexclude-newer = "3 days"\n'
    files["frontend/.npmrc"] = "min-release-age=2\n"
    assert outcome(make_repo(files), "SEC-13") == (
        "pass",
        "backend: uv waits 3 day(s), frontend: npm waits 2 day(s)",
    )


def test_sec_13_reads_the_settings_in_the_folder_of_each_lock_file(make_repo, outcome):
    files = {
        "backend/pyproject.toml": LOCKED,
        "backend/uv.lock": "",
        # the settings of the root are those of no project
        "uv.toml": 'exclude-newer = "3 days"\n',
        ".npmrc": "min-release-age=3\n",
    }
    assert outcome(make_repo(files), "SEC-13")[0] == "fail"
    files["backend/uv.toml"] = 'exclude-newer = "3 days"\n'
    assert outcome(make_repo(files), "SEC-13") == ("pass", "backend: uv waits 3 day(s)")


def test_sec_13_takes_the_version_of_pnpm_from_the_manifest_of_the_project(
    make_repo, outcome
):
    files = {
        "package.json": web(
            packageManager="pnpm@10.0.0", dependencies={"react": "19.2.0"}
        ),
        "pnpm-lock.yaml": "",
        "admin/package.json": web(
            packageManager="pnpm@11.2.0", dependencies={"react": "19.2.0"}
        ),
        "admin/pnpm-lock.yaml": "",
    }
    assert outcome(make_repo(files), "SEC-13") == (
        "fail",
        "pnpm takes a release at once: set minimumReleaseAge in pnpm-workspace.yaml",
    )
    files["pnpm-workspace.yaml"] = "minimumReleaseAge: 1440\n"
    assert outcome(make_repo(files), "SEC-13") == (
        "pass",
        "pnpm waits 1 day(s), admin: pnpm waits 1 day(s)",
    )
    files["admin/package.json"] = web(
        packageManager="pnpm@10.0.0", dependencies={"react": "19.2.0"}
    )
    assert outcome(make_repo(files), "SEC-13") == (
        "fail",
        "admin: pnpm takes a release at once: set minimumReleaseAge in admin/pnpm-workspace.yaml",
    )


def test_sec_13_leaves_out_yarn_1_in_a_project(make_repo, outcome):
    files = {
        "admin/package.json": NPM,
        "admin/yarn.lock": "# THIS IS AN AUTOGENERATED FILE.\n# yarn lockfile v1\n",
        # the lock file of the root is another one
        "yarn.lock": "",
    }
    assert outcome(make_repo(files), "SEC-13") == (
        "fail",
        "Yarn takes a release at once: set npmMinimalAgeGate in .yarnrc.yml",
    )
    del files["yarn.lock"]
    assert outcome(make_repo(files), "SEC-13") == (
        "skip",
        "no lock file of a package manager that can wait",
    )


def test_sec_13_names_a_few_package_managers_and_counts_the_others(make_repo, outcome):
    files: dict[str, str] = {}
    for number in range(8):
        files[f"app{number}/package.json"] = NPM
        files[f"app{number}/package-lock.json"] = "{}"
        files[f"app{number}/.npmrc"] = "min-release-age=1\n"
    status, detail = outcome(make_repo(files), "SEC-13")
    assert status == "pass"
    assert detail.startswith("app0: npm waits 1 day(s), app1: npm waits 1 day(s), ")
    assert detail.endswith("app5: npm waits 1 day(s) and 2 more")


# --------------------------------------------------------------------------- two projects, and the template of their CI

SKILL = Path(audit.__file__).resolve().parent.parent
PIN = "0123456789abcdef0123456789abcdef01234567"
# what a Node.js project beside the Python one adds to the files of the root
BESIDE = {
    "Makefile": [
        (
            ".PHONY: help setup lint commits test coverage check",
            (
                ".PHONY: help setup lint commits test test-backend test-frontend coverage "
                "coverage-backend check"
            ),
        ),
        (
            "\t$(UV) sync --locked --project backend\n",
            (
                "\t$(UV) sync --locked --project backend\n"
                "\tcd frontend && pnpm install --frozen-lockfile\n"
            ),
        ),
        (
            "test: ## Run the tests\n\tcd backend && $(UV) run pytest\n",
            (
                "test: test-backend test-frontend ## Run the test suite of every project\n\n"
                "test-backend: ## Run the test suite of backend\n"
                "\tcd backend && $(UV) run pytest\n\n"
                "test-frontend: ## Run the test suite of frontend\n"
                "\tcd frontend && pnpm test\n"
            ),
        ),
        (
            (
                "coverage: ## Run the tests and measure their coverage\n"
                "\tcd backend && $(UV) run pytest --cov $(COVERAGE_ARGS)\n"
            ),
            (
                "coverage: coverage-backend test-frontend ## Run the test suites\n\n"
                "coverage-backend: ## Run the test suite of backend\n"
                "\tcd backend && $(UV) run pytest --cov $(COVERAGE_ARGS)\n"
            ),
        ),
    ],
    ".pre-commit-config.yaml": [
        (
            "      - id: changelog\n",
            (
                "      - id: prettier\n"
                "        name: prettier (frontend)\n"
                "        entry: pnpm --dir frontend run format\n"
                "        language: system\n"
                "        files: ^frontend/\n"
                "        pass_filenames: false\n"
                "      - id: eslint\n"
                "        name: eslint (frontend)\n"
                "        entry: pnpm --dir frontend run lint\n"
                "        language: system\n"
                "        files: ^frontend/\n"
                "        pass_filenames: false\n"
                "      - id: tsc\n"
                "        name: tsc (frontend)\n"
                "        entry: pnpm --dir frontend run typecheck\n"
                "        language: system\n"
                "        files: ^frontend/\n"
                "        pass_filenames: false\n"
                "      - id: changelog\n"
            ),
        ),
    ],
    ".gitattributes": [
        (
            "uv.lock linguist-generated=true\n",
            "uv.lock linguist-generated=true\npnpm-lock.yaml linguist-generated=true\n",
        ),
    ],
    ".gitignore": [("__pycache__/\n", "__pycache__/\nnode_modules/\n")],
    ".github/dependabot.yml": [
        (
            "  - package-ecosystem: uv\n",
            (
                "  - package-ecosystem: npm\n"
                "    directory: /frontend\n"
                "    schedule:\n"
                "      interval: weekly\n"
                "    cooldown:\n"
                "      default-days: 7\n"
                "    groups:\n"
                "      node:\n"
                '        patterns: ["*"]\n'
                "  - package-ecosystem: uv\n"
            ),
        ),
    ],
}
FRONTEND = {
    "frontend/package.json": web(
        type="module",
        packageManager="pnpm@11.2.0",
        scripts={
            "format": "prettier --check .",
            "lint": "eslint .",
            "typecheck": "tsc --noEmit",
            "test": "vitest run --coverage",
        },
        dependencies={"react": "19.2.0"},
        devDependencies={
            "eslint": "10.0.0",
            "prettier": "3.6.0",
            "typescript": "6.0.0",
            "vitest": "4.0.0",
        },
    ),
    "frontend/pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
    "frontend/.nvmrc": "24\n",
    "frontend/eslint.config.js": (
        'export default [{ linterOptions: { reportUnusedDisableDirectives: "error" } }];\n'
    ),
    "frontend/tsconfig.json": '{"compilerOptions": {"strict": true, "noEmit": true}}\n',
    "frontend/src/index.ts": "export const one = 1;\n",
    "frontend/src/index.test.ts": (
        'import { expect, test } from "vitest";\nimport { one } from "./index";\n\n'
        'test("one", () => expect(one).toBe(1));\n'
    ),
}
# the lines the reference of a monorepo shows: the model of two projects holds each
SHOWN = (
    "uv.lock linguist-generated=true\npnpm-lock.yaml linguist-generated=true\n",
    "\t$(UV) sync --locked --project backend\n\tcd frontend && pnpm install --frozen-lockfile\n",
    "$(UV) run --project backend pre-commit",
    "test: test-backend test-frontend ## Run the test suite of every project\n",
    "test-backend: ## Run the test suite of backend\n\tcd backend && $(UV) run pytest\n",
    "test-frontend: ## Run the test suite of frontend\n\tcd frontend && pnpm test\n",
    "coverage: coverage-backend test-frontend ## Run the test suites",
    "\tcd backend && $(UV) run pytest --cov $(COVERAGE_ARGS)\n",
    "entry: uv run --project backend ruff format\n",
    "entry: uv run --directory backend ty check\n",
    "entry: uv run --directory backend pytest",
    "name: eslint (frontend)\n        entry: pnpm --dir frontend run lint\n",
    "  - package-ecosystem: uv\n    directory: /backend\n",
)


def pinned(workflow: str) -> str:
    """A template with its actions pinned, as pin_actions.py leaves them."""
    return re.sub(r"(uses: [\w./-]+)@(v\d+)", rf"\1@{PIN} # \2.0.0", workflow)


def two_projects(model: dict[str, str]) -> dict[str, str]:
    """The model in backend/, a Node.js project in frontend/, and the template of CI by project."""
    files = below(model, FRONTEND)
    for name, pairs in BESIDE.items():
        for old, new in pairs:
            assert files[name].count(old) == 1, (name, old)
            files[name] = files[name].replace(old, new)
    template = SKILL / "assets/github/workflows/ci-projects.yml"
    files[".github/workflows/ci.yml"] = pinned(template.read_text(encoding="utf-8"))
    return files


def template(name: str) -> dict[str, Any]:
    text = (SKILL / "assets/github/workflows" / name).read_text(encoding="utf-8")
    return kanon_reader.as_dict(kanon_reader.YamlReader(text).document())


def but(job: dict[str, Any], *names: str) -> dict[str, Any]:
    """A job without the steps that install, and without the keys named."""
    steps = [step for step in job["steps"] if not step["name"].startswith("Install ")]
    return {key: job[key] for key in job if key not in names} | {"steps": steps}


def test_ci_by_project_keeps_what_the_template_of_one_project_does():
    one, each = template("ci.yml"), template("ci-projects.yml")
    # release.yml calls either: the triggers, the permissions, the environment, the group
    assert but({**each, "steps": []}, "jobs") == but({**one, "steps": []}, "jobs")
    kept, jobs = one["jobs"], each["jobs"]
    assert list(jobs) == ["lint", "backend", "frontend", "dependencies", "ci"]
    assert jobs["dependencies"] == kept["dependencies"]
    assert jobs["ci"] == {
        **kept["ci"],
        "needs": [name for name in jobs if name != "ci"],
    }
    # the hooks run after the installs of every project, in the job of one project
    assert but(jobs["lint"]) == but(kept["lint"])
    installed = [step.get("run") or step["uses"] for step in jobs["lint"]["steps"][1:6]]
    assert installed == [
        "astral-sh/setup-uv@v10",
        "uv sync --project backend",
        "pnpm/action-setup@v6",
        "actions/setup-node@v7",
        "pnpm install --frozen-lockfile",
    ]
    # the tests of the Python project: the Test job without its matrix, on its own target
    backend, test = (
        but(jobs["backend"], "name"),
        but(kept["test"], "name", "strategy", "env"),
    )
    title, tests = (step["run"] for step in test["steps"][1:])
    test["steps"][1]["run"] = title.replace("with Python $UV_PYTHON", "of backend")
    test["steps"][2]["run"] = tests.replace("make coverage ", "make coverage-backend ")
    assert backend == test
    assert [step.get("run") or step["uses"] for step in jobs["frontend"]["steps"]] == [
        "actions/checkout@v7",
        "pnpm/action-setup@v6",
        "actions/setup-node@v7",
        "pnpm install --frozen-lockfile",
        "make test-frontend",
    ]
    assert jobs["frontend"]["steps"][0] == test["steps"][0]


@pytest.mark.parametrize("profile", ["core", "strict"])
def test_two_projects_with_the_template_of_ci_are_judged_as_one_at_the_root(
    make_repo, repo_of, model, profile
):
    at_root = repo_of(make_repo(model, message=START), profile=profile)
    repo = repo_of(make_repo(two_projects(model), message=START), profile=profile)
    assert repo.homes == {"python": ["backend/"], "node": ["frontend/"]}
    assert every_rule(repo) == every_rule(at_root)


def test_the_template_of_ci_by_project_passes_the_rules_of_its_line(
    make_repo, repo_of, model
):
    table = (SKILL / "references/templates.md").read_text(encoding="utf-8")
    line = re.search(
        r"^\| `assets/github/workflows/ci-projects\.yml` \| .+ \| ([A-Z0-9, -]+) \|$",
        table,
        re.MULTILINE,
    )
    assert line
    rules = line[1].split(", ")
    assert len(rules) > 5
    repo = repo_of(make_repo(two_projects(model), message=START))
    statuses = {rule: audit.CHECKS[rule](repo)[0] for rule in rules}
    assert statuses == dict.fromkeys(rules, "pass")


def test_ci_by_project_is_followed_into_the_commands_of_each_project(
    make_repo, repo_of, model
):
    repo = repo_of(make_repo(two_projects(model), message=START))
    assert {
        "make lint",
        "make coverage-backend",
        "make test-frontend",
        "cd frontend && pnpm run test",
    } <= set(repo.called_in_ci)
    lines = [line for line, _ in repo.checking]
    assert "vitest run --coverage" in lines
    assert any("uv run pytest --cov" in line for line in lines)


@pytest.mark.parametrize(
    "step",
    [
        "pnpm --dir frontend test",
        "npm --prefix frontend run test",
        "cd frontend && pnpm test",
        "pnpm test\n        working-directory: frontend",
    ],
)
def test_a_step_at_the_root_is_followed_into_the_script_of_a_project(
    make_repo, repo_of, step
):
    files = {
        "frontend/package.json": WEB,
        ".github/workflows/ci.yml": (
            "on: push\njobs:\n  web:\n    runs-on: ubuntu-latest\n    steps:\n"
            f"      - run: {step}\n"
        ),
    }
    lines = [line for line, _ in repo_of(make_repo(files)).checking]
    assert "vitest run --coverage" in lines


def test_the_reference_of_a_monorepo_shows_the_lines_the_model_holds(model):
    reference = (SKILL / "references/monorepo.md").read_text(encoding="utf-8")
    # the templates silence uv; the model of the tests does not
    reference = reference.replace("uv run --quiet ", "uv run ")
    held = "\n".join(two_projects(model).values())
    assert [line for line in SHOWN if line not in held] == []
    assert [line for line in SHOWN if line not in reference] == []


def test_a_hook_that_changes_folder_in_a_shell_does_not_run_from_the_lock_file(
    make_repo, outcome, model
):
    files = two_projects(model)
    old = "entry: uv run --project backend ruff check"
    assert old in files[".pre-commit-config.yaml"]
    files[".pre-commit-config.yaml"] = files[".pre-commit-config.yaml"].replace(
        old, "entry: bash -c 'cd backend && ruff check'"
    )
    status, detail = outcome(make_repo(files, message=START), "QA-12")
    assert (status, detail) == (
        "fail",
        "ruff-check runs from local, not from the lock file",
    )


# --------------------------------------------------------------------------- hostile input


def test_many_projects_below_the_root_cost_little_time(make_repo, repo_of):
    many = {f"run{number}": f"tool{number} --flag" for number in range(40)}
    files: dict[str, str] = {
        ".gitignore": "*.log\n",
        ".gitattributes": "* text=auto eol=lf\n",
        ".github/workflows/ci.yml": UV_CI % "\n      - run: npm test",
    }
    for number in range(150):
        files[f"svc{number}/pyproject.toml"] = LOCKED.replace("api", f"svc{number}")
        files[f"svc{number}/uv.lock"] = ""
        files[f"app{number}/package.json"] = web(scripts={**many, "test": "jest"})
        files[f"app{number}/package-lock.json"] = "{}"
    repo = repo_of(make_repo(files, message=START))
    start = time.perf_counter()
    assert len(repo.homes["python"]) == len(repo.homes["node"]) == 150
    for rule in (
        "LAY-02",
        "LAY-03",
        "LAY-05",
        "QA-12",
        "QA-14",
        "TST-01",
        "TST-02",
        "TST-07",
        "CI-08",
        "SEC-13",
    ):
        assert audit.CHECKS[rule](repo)[0] != "skip"
    spent = time.perf_counter() - start
    assert spent < 30, spent


def test_many_patterns_of_gitattributes_cost_little_time(make_repo, repo_of):
    patterns = [f"p{number}/**/*.lock linguist-generated" for number in range(4000)]
    patterns += [f"*{number}.lock linguist-generated" for number in range(4000)]
    files = {".gitattributes": "* text=auto eol=lf\n" + "\n".join(patterns) + "\n"}
    for number in range(300):
        files[f"p{number}/pyproject.toml"] = LOCKED
        files[f"p{number}/uv.lock"] = ""
    repo = repo_of(make_repo(files, message=START))
    start = time.perf_counter()
    status, detail = audit.CHECKS["LAY-03"](repo)
    spent = time.perf_counter() - start
    assert spent < 30, spent
    assert status == "fail"
    # the first 50 patterns with a folder are compared: p0, p1 and p10 are marked
    assert detail.startswith("p100/uv.lock is not marked linguist-generated")
