"""A repository whose root holds no manifest: the projects in folders of their own stand for it."""

from __future__ import annotations

import json
import time

import pytest

import audit

START = "✨ feat: start the demo"
LOCKED = '[project]\nname = "api"\ndependencies = ["httpx"]\n'


def web(**keys: object) -> str:
    return json.dumps({"name": "web", "private": True, **keys})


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


# --------------------------------------------------------------------------- hostile input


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
