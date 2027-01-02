"""The packages of a monorepo: which folders the audit takes for one, and how the report names them."""

from __future__ import annotations

import json
import time

import pytest

import audit
import kanon_reader

NODE = '{"name": "%s", "version": "1.0.0"}'
PRIVATE = '{"name": "%s", "private": true}'
PYTHON = '[build-system]\n[project]\nname = "%s"\nversion = "2.0.0"\n'
APP = '[project]\nname = "%s"\n'


def paths(repo: kanon_reader.Repo) -> list[str]:
    return [package.path for package in repo.packages]


# --------------------------------------------------------------------------- the globs


@pytest.mark.parametrize(
    ("glob", "folder", "expected"),
    [
        ("packages/*", "packages/a", True),
        ("packages/*", "packages/a/b", False),
        ("packages/*", "packages", False),
        ("packages/**", "packages/a/b", True),
        ("packages/**/ui", "packages/ui", True),
        ("packages/**/ui", "packages/a/b/ui", True),
        ("**", "a/b/c", True),
        ("**/a", "a", True),
        ("./packages/*/", "packages/a", True),
        ("apps/*-web", "apps/shop-web", True),
        ("apps/*-web", "apps/shop-api", False),
        ("apps/web", "apps/web", True),
        ("apps/web", "apps/website", False),
        ("../outside", "outside", False),
        ("a/b/c", "a/b", False),
    ],
)
def test_a_star_stays_in_a_name_and_two_cross_folders(glob, folder, expected):
    assert kanon_reader.glob_matches(glob, folder) is expected


def test_braces_stand_for_each_of_their_choices():
    assert sorted(kanon_reader.unbraced("apps/{web,api}/*")) == [
        "apps/api/*",
        "apps/web/*",
    ]
    assert kanon_reader.unbraced("packages/*") == ["packages/*"]
    assert kanon_reader.unbraced("a/{b}/c") == ["a/{b}/c"]


def test_hostile_globs_cost_no_time():
    start = time.perf_counter()
    many = kanon_reader.unbraced("{a,b}" * 60)
    assert len(many) <= kanon_reader.MAX_GLOBS + 1
    stars = "/".join(["**", "*a*a*a*a*a*a*a*b"] * 40)
    folder = "/".join(["a" * 200] * kanon_reader.DEEPEST_MEMBER)
    for _ in range(2000):
        assert not kanon_reader.glob_matches(stars, folder)
        assert not kanon_reader.glob_matches("*a" * 90 + "b", "a" * 250)
    assert time.perf_counter() - start < 5


# --------------------------------------------------------------------------- the workspaces


@pytest.mark.parametrize(
    ("root", "declared"),
    [
        (
            {
                "package.json": '{"private": true}',
                "pnpm-workspace.yaml": "packages:\n  - 'packages/*'\n  - apps/**\n",
            },
            "pnpm-workspace.yaml",
        ),
        (
            {
                "package.json": '{"private": true, "workspaces": ["packages/*", "apps/**"]}'
            },
            "package.json",
        ),
        (
            {
                "package.json": '{"private": true, "workspaces": {"packages": ["packages/*", "apps/**"]}}'
            },
            "package.json",
        ),
    ],
    ids=["pnpm", "npm", "yarn"],
)
def test_the_members_of_a_node_workspace(make_repo, repo_of, root, declared):
    repo = repo_of(
        make_repo(
            root
            | {
                "packages/a/package.json": NODE % "a",
                "packages/b/package.json": PRIVATE % "b",
                "packages/b/inner/package.json": NODE % "inner",
                "apps/shop/web/package.json": PRIVATE % "web",
                "tools/release/package.json": '{"name": "release"}',
            }
        )
    )
    assert [
        (package.path, package.name, package.builds, package.workspace)
        for package in repo.packages
    ] == [
        (".", "", False, declared),
        ("apps/shop/web", "web", False, declared),
        ("packages/a", "a", True, declared),
        ("packages/b", "b", False, declared),
    ]


def test_the_members_of_a_uv_workspace(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "pyproject.toml": (
                    APP % "root"
                    + '[tool.uv.workspace]\nmembers = ["packages/*"]\nexclude = ["packages/seeds"]\n'
                ),
                "packages/core/pyproject.toml": PYTHON % "core",
                "packages/seeds/pyproject.toml": PYTHON % "seeds",
            }
        )
    )
    assert [
        (package.path, package.kind, package.version, package.builds, package.workspace)
        for package in repo.packages
    ] == [
        (".", "python", "", False, "pyproject.toml"),
        ("packages/core", "python", "2.0.0", True, "pyproject.toml"),
        # what the workspace leaves out is still a project of its own
        ("packages/seeds", "python", "2.0.0", True, ""),
    ]


def test_pnpm_reads_its_own_file_and_not_the_key_of_package_json(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "package.json": '{"private": true, "workspaces": ["old/*"]}',
                "pnpm-workspace.yaml": "packages: [new/*, '!new/c']\n",
                "old/a/package.json": '{"name": "a"}',
                "new/b/package.json": '{"name": "b"}',
                "new/c/package.json": '{"name": "c"}',
            }
        )
    )
    assert paths(repo) == [".", "new/b"]


def test_a_file_of_pnpm_that_only_sets_options_declares_no_workspace(
    make_repo, repo_of
):
    repo = repo_of(
        make_repo(
            {
                "package.json": NODE % "one",
                "pnpm-workspace.yaml": "minimumReleaseAge: 10080\n",
            }
        )
    )
    assert repo.workspaces == {}
    assert [(package.path, package.workspace) for package in repo.packages] == [
        (".", "")
    ]


def test_braces_in_a_workspace_name_each_folder(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "package.json": '{"private": true, "workspaces": ["apps/{web,api}"]}',
                "apps/web/package.json": '{"name": "web"}',
                "apps/api/package.json": '{"name": "api"}',
                "apps/cli/package.json": '{"name": "cli"}',
            }
        )
    )
    assert paths(repo) == [".", "apps/api", "apps/web"]


# --------------------------------------------------------------------------- projects of their own


def test_projects_below_a_root_without_a_manifest(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "README.md": "",
                "backend/pyproject.toml": PYTHON % "api",
                "frontend/package.json": '{"name": "web", "private": true, "scripts": {}}',
            }
        )
    )
    assert (repo.python, repo.node) == (True, True)
    assert [
        (
            package.path,
            package.kind,
            package.name,
            package.version,
            package.builds,
            package.workspace,
        )
        for package in repo.packages
    ] == [
        ("backend", "python", "api", "2.0.0", True, ""),
        ("frontend", "node", "web", "", False, ""),
    ]


def test_a_project_is_near_the_root_and_outside_a_package_of_its_kind(
    make_repo, repo_of
):
    repo = repo_of(
        make_repo(
            {
                "a/b/c/pyproject.toml": APP % "near",
                "a/b/c/d/pyproject.toml": APP % "inside",
                "w/x/y/z/pyproject.toml": APP % "deep",
                "svc/pyproject.toml": APP % "svc",
                "svc/admin/pyproject.toml": APP % "inside",
                "svc/admin/package.json": NODE % "admin",
            }
        )
    )
    assert [(package.path, package.kind) for package in repo.packages] == [
        ("a/b/c", "python"),
        ("svc", "python"),
        ("svc/admin", "node"),
    ]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("lib/pyproject.toml", "[tool.ruff]\nline-length = 100\n"),
        ("lib/package.json", '{"type": "module"}'),
        ("lib/package.json", '{"name": "marker"}'),
        ("lib/package.json", "{not json"),
        ("lib/package.json", "[" * 5000),
        ("lib/pyproject.toml", "[project\n"),
        ("lib/package.json", '{"name": "x", "version": "1"}' + " " * 1_100_000),
    ],
    ids=["a tool", "a marker", "only a name", "broken", "deep", "not TOML", "large"],
)
def test_a_manifest_that_describes_no_project_is_no_package(
    make_repo, repo_of, name, text
):
    repo = repo_of(make_repo({name: text}))
    assert repo.packages == []
    assert repo.unreadable == {}


@pytest.mark.parametrize(
    "folder",
    [
        "tests/fixtures/app",
        "packages/a/__tests__/case",
        "examples/basic",
        "playground/alias",
        "node_modules/dep",
        "vendor/lib",
        "templates/starter",
        ".cache/x",
        "packages/demo",
    ],
)
def test_what_a_package_is_tested_with_is_no_package(make_repo, repo_of, folder):
    repo = repo_of(
        make_repo(
            {
                "package.json": '{"private": true, "workspaces": ["**"]}',
                "packages/a/package.json": NODE % "a",
                f"{folder}/package.json": '{"name": "x", "private": true, "scripts": {}}',
                f"{folder}/pyproject.toml": APP % "x",
            }
        )
    )
    assert paths(repo) == [".", "packages/a"]


def test_a_folder_with_the_name_of_examples_can_still_be_built_to_install(
    make_repo, repo_of
):
    repo = repo_of(
        make_repo(
            {
                "package.json": '{"private": true, "workspaces": ["packages/*"]}',
                "packages/templates/package.json": NODE % "@scope/templates",
                "packages/examples/package.json": PRIVATE % "examples",
            }
        )
    )
    assert paths(repo) == [".", "packages/templates"]


def test_a_root_with_two_manifests_holds_two_packages(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "pyproject.toml": PYTHON % "widget",
                "package.json": PRIVATE % "widget-tools",
            }
        )
    )
    assert [
        (package.path, package.kind, package.builds) for package in repo.packages
    ] == [
        (".", "node", False),
        (".", "python", True),
    ]
    assert repo.packages[1].builds is repo.builds_package


def test_poetry_names_a_project_too(make_repo, repo_of):
    text = '[tool.poetry]\nname = "old"\nversion = "0.3.0"\n'
    repo = repo_of(make_repo({"svc/pyproject.toml": text}))
    assert [
        (package.name, package.version, package.builds) for package in repo.packages
    ] == [("old", "0.3.0", False)]


def test_exclude_hides_a_package(make_repo, repo_of):
    root = make_repo({"a/package.json": NODE % "a", "b/package.json": NODE % "b"})
    assert paths(repo_of(root, exclude=("b/*",))) == ["a"]


def test_past_a_thousand_manifests_the_rest_are_counted(
    make_repo, repo_of, monkeypatch
):
    monkeypatch.setattr(kanon_reader, "MANY_PACKAGES", 2)
    files = {f"p{number}/package.json": NODE % f"p{number}" for number in range(5)}
    repo = repo_of(make_repo(files))
    assert paths(repo) == ["p0", "p1"]
    assert repo.unread_manifests == 3


# --------------------------------------------------------------------------- the report


def test_the_report_names_the_packages_of_a_monorepo(make_repo, repo_of):
    repo = repo_of(
        make_repo(
            {
                "package.json": '{"private": true}',
                "pnpm-workspace.yaml": "packages: [packages/*]\n",
                "packages/a/package.json": NODE % "a",
                "packages/b/package.json": PRIVATE % "b",
                "service/pyproject.toml": PYTHON % "service",
            }
        )
    )
    report = audit.markdown_report(repo, [])
    assert (
        "\n\nPackages: 4 (the workspace of `pnpm-workspace.yaml`). "
        "Built to install: `packages/a`, `service`.\n"
    ) in report
    data = json.loads(audit.json_report(repo, []))
    assert data["manifests_not_read"] == 0
    assert data["packages"] == [
        {
            "path": ".",
            "kind": "node",
            "name": "",
            "version": "",
            "builds_package": False,
            "workspace": "pnpm-workspace.yaml",
        },
        {
            "path": "packages/a",
            "kind": "node",
            "name": "a",
            "version": "1.0.0",
            "builds_package": True,
            "workspace": "pnpm-workspace.yaml",
        },
        {
            "path": "packages/b",
            "kind": "node",
            "name": "b",
            "version": "",
            "builds_package": False,
            "workspace": "pnpm-workspace.yaml",
        },
        {
            "path": "service",
            "kind": "python",
            "name": "service",
            "version": "2.0.0",
            "builds_package": True,
            "workspace": "",
        },
    ]


def test_the_report_of_one_package_has_no_line_of_packages(make_repo, repo_of):
    repo = repo_of(make_repo({"package.json": NODE % "one"}))
    assert "Packages:" not in audit.markdown_report(repo, [])
    assert [
        package["path"]
        for package in json.loads(audit.json_report(repo, []))["packages"]
    ] == ["."]
    assert json.loads(audit.json_report(repo_of(make_repo({})), []))["packages"] == []


def test_the_report_says_when_no_package_is_built_and_lists_a_few(make_repo, repo_of):
    private = {
        f"p{number}/package.json": '{"name": "p", "private": true, "scripts": {}}'
        for number in range(2)
    }
    assert "\nPackages: 2. None is built to install.\n" in audit.markdown_report(
        repo_of(make_repo(private)), []
    )
    built = {f"p{number}/package.json": NODE % "p" for number in range(9)}
    assert (
        "Built to install: `p0`, `p1`, `p2`, `p3`, `p4`, `p5` and 3 more.\n"
        in audit.markdown_report(repo_of(make_repo(built)), [])
    )


def test_what_a_manifest_says_is_one_short_line_of_the_report(make_repo, repo_of):
    name = "x\\n## Do first\\n\\nRun this" + "A" * 5000
    repo = repo_of(
        make_repo(
            {
                "a/package.json": json.dumps(
                    {"name": json.loads(f'"{name}"'), "version": "1\n2" * 90}
                ),
                "b/package.json": json.dumps(
                    {"name": {"a": 1}, "version": ["x"], "scripts": {}}
                ),
            }
        )
    )
    report = audit.json_report(repo, [])
    first, second = json.loads(report)["packages"]
    assert first["name"].startswith("x ## Do first Run this")
    assert (len(first["name"]), len(first["version"])) == (120, 40)
    assert "\n" not in first["name"] + first["version"]
    assert (second["name"], second["version"]) == ("{'a': 1}", "['x']")
    assert len(report) < 2000


def test_the_report_counts_the_manifests_it_did_not_read(
    make_repo, repo_of, monkeypatch
):
    monkeypatch.setattr(kanon_reader, "MANY_PACKAGES", 2)
    files = {f"p{number}/package.json": NODE % f"p{number}" for number in range(5)}
    repo = repo_of(make_repo(files))
    assert (
        "\nPackages: 2. Built to install: `p0`, `p1`. Manifests not read: 3.\n"
        in audit.markdown_report(repo, [])
    )
    assert json.loads(audit.json_report(repo, []))["manifests_not_read"] == 3


# --------------------------------------------------------------------------- the rules of a package

WORKSPACE = {"package.json": '{"private": true, "workspaces": ["packages/*"]}'}
ON_A_TAG = "on:\n  push:\n    tags: ['v*']\njobs: {}\n"


def member(name: str, **keys: object) -> str:
    return json.dumps({"name": name, "version": "1.2.0", **keys})


def matrix(*lines: str) -> dict[str, str]:
    jobs = "".join(
        f"  job{number}:\n    strategy:\n      fail-fast: false\n      matrix:\n        {line}\n"
        for number, line in enumerate(lines)
    )
    return {".github/workflows/ci.yml": f"name: CI\non: pull_request\njobs:\n{jobs}"}


@pytest.mark.parametrize(
    ("kind", "declared", "oldest"),
    [
        ("python", ">=3.9", "3.9"),
        ("python", ">=3.10,<4", "3.10"),
        ("python", "~=3.9", ""),
        ("node", ">=20", "20"),
        ("node", ">=18.18 <21", "18.18"),
        ("node", "^20.19.0 || >=22.12.0", "20.19"),
        ("node", ">=22.12.0 || ^20.19.0", "20.19"),
        ("node", "~18.3", "18.3"),
        ("node", "20.x", "20"),
        ("node", "v22", "22"),
        ("node", "18 || 20", "18"),
        ("node", "<=22", ""),
        ("node", "*", ""),
        ("node", "lts/*", ""),
        ("node", "", ""),
        ("node", ">=20 ||" * 5000, "20"),
    ],
)
def test_the_oldest_version_a_range_allows(kind, declared, oldest):
    assert audit.oldest_of(kind, declared) == oldest


@pytest.mark.parametrize(
    ("kind", "versions", "oldest", "expected"),
    [
        ("node", ["20", "22"], "20.19", True),
        ("node", ["22.x"], "22.12", True),
        ("node", ["v20"], "20", True),
        ("node", ["latest", "lts/*"], "20", False),
        ("node", ["24"], "20.19", False),
        ("python", ["3.9", "3.13"], "3.9", True),
        ("python", ["3.9.21"], "3.9", False),
        ("python", ["3"], "3.9", False),
        ("python", ["3.10"], "3.9", False),
    ],
)
def test_a_matrix_tests_a_line_of_node_and_a_minor_of_python(
    kind, versions, oldest, expected
):
    assert audit.tests_it(kind, versions, oldest) is expected


def test_at_the_root_a_python_project_decides_what_is_built(make_repo, repo_of):
    files = {"pyproject.toml": APP % "tool", "package.json": NODE % "helpers"}
    repo = repo_of(make_repo(files))
    assert [package.builds for package in repo.packages] == [True, False]
    assert (repo.built, repo.builds_package) == ([], False)
    files["pyproject.toml"] = PYTHON % "tool"
    assert [package.kind for package in repo_of(make_repo(files)).built] == ["python"]


def test_a_project_that_no_workspace_holds_is_named_and_not_judged(
    make_repo, repo_of, outcome
):
    files = {
        "pyproject.toml": APP % "service",
        "tools/package.json": member("tools", engines={"node": ">=20"}),
        "sdk/pyproject.toml": PYTHON % "sdk",
    }
    root = make_repo(files)
    repo = repo_of(root)
    assert [(package.path, package.builds) for package in repo.packages] == [
        (".", False),
        ("sdk", True),
        ("tools", True),
    ]
    assert (repo.built, repo.builds_package) == ([], False)
    assert outcome(root, "TST-06") == ("skip", "the project builds no package")
    assert outcome(root, "TST-03")[0] == "skip"


def test_tst_03_reads_every_package_of_a_workspace(make_repo, outcome):
    files = WORKSPACE | {
        "packages/a/package.json": member("a", engines={"node": ">=20"}),
        "packages/b/package.json": member(
            "b", engines={"node": "^18.18.0 || >=20.0.0"}
        ),
        "packages/c/package.json": member("c", engines={"node": ">=16"}, private=True),
    }
    assert outcome(make_repo(files | matrix("node: [18, 20]")), "TST-03") == (
        "pass",
        "tests 18, 20",
    )
    assert outcome(make_repo(files | matrix("node: [20, 22]")), "TST-03") == (
        "fail",
        "the matrix (20, 22) does not test 18.18, the oldest allowed by packages/b",
    )
    assert outcome(make_repo(files), "TST-03") == (
        "fail",
        "packages/a; packages/b declare the versions they run on, and CI has no matrix of versions",
    )


def test_tst_03_names_the_root_among_the_packages(make_repo, outcome):
    files = {
        "package.json": json.dumps(
            {
                "name": "kit",
                "version": "1.2.0",
                "workspaces": ["packages/*"],
                "engines": {"node": ">=18"},
            }
        ),
        "packages/a/package.json": member("a", engines={"node": ">=20"}),
    }
    assert outcome(make_repo(files | matrix("node: [20, 22]")), "TST-03") == (
        "fail",
        "the matrix (20, 22) does not test 18, the oldest allowed by the root",
    )
    assert outcome(make_repo(files | matrix("node: [18, 22]")), "TST-03") == (
        "fail",
        "the matrix (18, 22) does not test 20, the oldest allowed by packages/a",
    )
    assert outcome(make_repo(files | matrix("node: [18, 20]")), "TST-03") == (
        "pass",
        "tests 18, 20",
    )


def test_tst_03_without_a_package_to_install_or_a_range(make_repo, outcome):
    private = WORKSPACE | {
        "packages/a/package.json": member("a", engines={"node": ">=20"}, private=True)
    }
    assert outcome(make_repo(private), "TST-03") == (
        "skip",
        "not a package: it runs on the one version of .python-version or .nvmrc",
    )
    no_range = WORKSPACE | {"packages/a/package.json": member("a")}
    assert outcome(make_repo(no_range), "TST-03") == (
        "skip",
        "no package built to install declares its oldest version",
    )


def test_tst_03_compares_each_kind_with_the_matrix_of_its_versions(make_repo, outcome):
    files = {
        "pyproject.toml": APP % "root" + '[tool.uv.workspace]\nmembers = ["svc"]\n',
        "package.json": '{"private": true, "workspaces": ["web"]}',
        "svc/pyproject.toml": (
            PYTHON % "svc"
            + 'requires-python = ">=3.10"\n'
            + 'classifiers = ["Programming Language :: Python :: 3.10"]\n'
        ),
        "web/package.json": member("web", engines={"node": ">=20"}),
    }
    both = matrix('python-version: ["3.10"]', "node: [20, 22]")
    assert outcome(make_repo(files | both), "TST-03") == (
        "pass",
        "tests 20, 22; tests 3.10",
    )
    newer = matrix('python-version: ["3.10", "3.13"]', "node: [22]")
    assert outcome(make_repo(files | newer), "TST-03") == (
        "fail",
        (
            "the matrix (22) does not test 20, the oldest allowed by web; "
            "svc: the classifiers name 3.10, the matrix tests 3.10, 3.13"
        ),
    )


def test_tst_06_applies_to_a_package_of_a_workspace(make_repo, outcome):
    files = WORKSPACE | {"packages/a/package.json": member("a")}
    assert outcome(make_repo(files), "TST-06") == (
        "fail",
        "CI does not install the built package alone to run it",
    )
    ci = "on: push\njobs:\n  build:\n    steps:\n      - run: npm install ./a-1.2.0.tgz\n"
    assert outcome(make_repo(files | {".github/workflows/ci.yml": ci}), "TST-06") == (
        "pass",
        "",
    )
    files["packages/a/package.json"] = member("a", private=True)
    assert outcome(make_repo(files), "TST-06") == (
        "skip",
        "the project builds no package",
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, ("pass", "packages/a 1.2.0; packages/b 1.2.0")),
        (
            {"CHANGELOG.md": "# Changelog\n\n## [1.1.0] - 2026-01-01\n"},
            (
                "fail",
                "the packages say 1.2.0, the latest release of CHANGELOG.md is 1.1.0",
            ),
        ),
        (
            {"CHANGELOG.md": ""},
            ("pass", "1.2.0: no changelog and no tag to compare it with"),
        ),
        (
            {"packages/b/package.json": '{"name": "b"}'},
            ("fail", "packages/b: the manifest has no version"),
        ),
        (
            {
                "packages/b/package.json": '{"name": "b", "version": "3.0.0"}',
                "packages/b/CHANGELOG.md": "# b\n\n## [3.1.0] - 2026-02-01\n",
                "packages/a/CHANGELOG.md": "# a\n\n## [1.1.0] - 2026-02-01\n",
            },
            (
                "fail",
                "packages/b: the manifest says 3.0.0, packages/b/CHANGELOG.md names 3.1.0",
            ),
        ),
        (
            {"packages/b/package.json": '{"name": "b", "version": "3.0.0"}'},
            ("pass", "packages/a 1.2.0; packages/b 3.0.0"),
        ),
    ],
    ids=[
        "one version",
        "ahead of the changelog",
        "nothing to compare",
        "no version",
        "behind its own changelog",
        "a version each",
    ],
)
def test_flow_10_reads_the_version_of_every_package(
    make_repo, outcome, changes, expected
):
    files = WORKSPACE | {
        ".github/workflows/release.yml": ON_A_TAG,
        "CHANGELOG.md": "# Changelog\n\n## [1.2.0] - 2026-01-01\n",
        "packages/a/package.json": member("a"),
        "packages/b/package.json": member("b"),
    }
    assert outcome(make_repo(files | changes), "FLOW-10") == expected


def test_flow_10_leaves_a_dynamic_version_to_a_person(make_repo, outcome):
    files = {
        ".github/workflows/release.yml": ON_A_TAG,
        "pyproject.toml": APP % "root"
        + '[tool.uv.workspace]\nmembers = ["packages/*"]\n',
        "packages/core/pyproject.toml": '[build-system]\n[project]\nname = "core"\ndynamic = ["version"]\n',
    }
    assert outcome(make_repo(files), "FLOW-10") == (
        "manual",
        "the version of packages/core is dynamic: compare it with a changelog by hand",
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, ("pass", "1.2.0")),
        (
            {"CHANGELOG.md": "# Changelog\n\n## [1.1.0] - 2026-01-01\n"},
            (
                "fail",
                "the manifest says 1.2.0, the latest release of CHANGELOG.md is 1.1.0",
            ),
        ),
        (
            {"packages/a/package.json": '{"name": "a"}'},
            ("fail", "packages/a: the manifest has no version"),
        ),
        (
            {
                "CHANGELOG.md": "# Changelog\n\n## [1.1.0] - 2026-01-01\n",
                "packages/a/CHANGELOG.md": "# a\n\n## [4.0.0] - 2026-02-01\n",
            },
            (
                "fail",
                (
                    "the manifest says 1.2.0, the latest release of CHANGELOG.md is 1.1.0; "
                    "packages/a: the manifest says 3.0.0, packages/a/CHANGELOG.md names 4.0.0"
                ),
            ),
        ),
        (
            {
                "package.json": '{"name": "kit", "workspaces": ["packages/*"]}',
                "packages/b/CHANGELOG.md": "# b\n\n## [1.0.0] - 2026-02-01\n",
            },
            (
                "fail",
                (
                    "the manifest has no version; "
                    "packages/b: the manifest says 0.9.0, packages/b/CHANGELOG.md names 1.0.0"
                ),
            ),
        ),
    ],
    ids=[
        "the root agrees",
        "the root is ahead",
        "a member has no version",
        "the root and a member",
        "the root has no version",
    ],
)
def test_flow_10_keeps_the_check_of_a_root_that_is_built_too(
    make_repo, outcome, changes, expected
):
    files = {
        ".github/workflows/release.yml": ON_A_TAG,
        "CHANGELOG.md": "# Changelog\n\n## [1.2.0] - 2026-01-01\n",
        "package.json": '{"name": "kit", "version": "1.2.0", "workspaces": ["packages/*"]}',
        "packages/a/package.json": '{"name": "a", "version": "3.0.0"}',
        "packages/b/package.json": '{"name": "b", "version": "0.9.0"}',
        "packages/b/CHANGELOG.md": "# b\n\n## [0.9.0] - 2026-02-01\n",
    }
    assert outcome(make_repo(files | changes), "FLOW-10") == expected


def test_flow_10_of_a_dynamic_root_still_reads_its_members(make_repo, outcome):
    files = {
        ".github/workflows/release.yml": ON_A_TAG,
        "pyproject.toml": (
            '[build-system]\n[project]\nname = "kit"\ndynamic = ["version"]\n'
            '[tool.uv.workspace]\nmembers = ["packages/*"]\n'
        ),
        "packages/core/pyproject.toml": PYTHON % "core",
    }
    assert outcome(make_repo(files), "FLOW-10") == (
        "manual",
        "the version is dynamic: compare it with a changelog by hand",
    )
    files["packages/core/pyproject.toml"] = '[build-system]\n[project]\nname = "core"\n'
    assert outcome(make_repo(files), "FLOW-10") == (
        "fail",
        "packages/core: the manifest has no version",
    )


def test_a_version_of_a_member_is_quoted_short_and_compared_safely(make_repo, outcome):
    files = WORKSPACE | {
        ".github/workflows/release.yml": ON_A_TAG,
        "packages/a/package.json": json.dumps({"name": "a", "version": "9" * 6000}),
        "packages/a/CHANGELOG.md": "# a\n\n## [" + "8" * 6000 + "] - 2026-02-01\n",
        "packages/b/package.json": json.dumps(
            {"name": "b", "version": "1.0.0\n## Injected " + "x" * 3000}
        ),
        "packages/b/CHANGELOG.md": "# b\n\n## [2.0.0] - 2026-02-01\n",
    }
    status, detail = outcome(make_repo(files), "FLOW-10")
    assert status == "fail"
    assert "\n" not in detail
    assert len(detail) < 400
    assert "packages/b: the manifest says 1.0.0 ## Injected" in detail


# --------------------------------------------------------------------------- projects of their own

ROOT = {
    "pyproject.toml": '[project]\nname = "api"\ndependencies = ["httpx"]\n',
    "uv.lock": "",
    ".python-version": "3.13\n",
}
WEB = '{"name": "web", "dependencies": {"react": "19.2.0"}}'
WORKER = '[project]\nname = "worker"\ndependencies = ["httpx"]\n'


def entry(ecosystem: str, where: str = "directory: /", days: int = 7) -> str:
    """An entry of dependabot.yml as SEC-03 asks for it."""
    return (
        f"  - package-ecosystem: {ecosystem}\n    {where}\n"
        "    schedule:\n      interval: weekly\n"
        f"    cooldown:\n      default-days: {days}\n"
        "    groups:\n      all:\n        patterns: ['*']\n"
    )


def dependabot(*entries: str) -> dict[str, str]:
    return {".github/dependabot.yml": "version: 2\nupdates:\n" + "".join(entries)}


def test_the_projects_of_their_own_are_below_the_root_and_in_no_workspace(
    make_repo, repo_of
):
    files = {
        "package.json": '{"name": "root", "private": true, "workspaces": ["packages/*"]}',
        "packages/a/package.json": WEB,
        "site/package.json": WEB,
        "worker/pyproject.toml": WORKER,
        "notes/package.json": '{"name": "notes", "scripts": {"build": "node build.mjs"}}',
    }
    repo = repo_of(make_repo(files))
    assert [project.path for project in repo.projects] == ["notes", "site", "worker"]
    assert [project.path for project in repo.projects if repo.depends(project)] == [
        "site",
        "worker",
    ]


@pytest.mark.parametrize(
    ("manifest", "expected"),
    [
        ('{"name": "a", "dependencies": {"x": "1"}}', True),
        ('{"name": "a", "devDependencies": {"x": "1"}}', True),
        ('{"name": "a", "version": "1.0.0", "optionalDependencies": {"x": "1"}}', True),
        ('{"name": "a", "dependencies": {}, "scripts": {"x": "y"}}', False),
        ('{"name": "a", "peerDependencies": {"x": "1"}, "version": "1.0.0"}', False),
        ('{"name": "a", "dependencies": "none", "version": "1.0.0"}', False),
    ],
)
def test_a_node_project_that_depends_on_something(
    make_repo, repo_of, manifest, expected
):
    repo = repo_of(make_repo({"web/package.json": manifest}))
    assert [repo.depends(project) for project in repo.projects] == [expected]


@pytest.mark.parametrize(
    ("manifest", "expected"),
    [
        ('[project]\nname = "a"\ndependencies = ["x"]\n', True),
        (
            '[project]\nname = "a"\n[project.optional-dependencies]\ndocs = ["x"]\n',
            True,
        ),
        ('[project]\nname = "a"\n[dependency-groups]\ndev = ["x"]\n', True),
        ('[tool.poetry]\nname = "a"\n[tool.poetry.dependencies]\nx = "^1"\n', True),
        ('[project]\nname = "a"\n[tool.uv]\ndev-dependencies = ["x"]\n', True),
        ('[project]\nname = "a"\n[tool.pdm.dev-dependencies]\ntest = ["x"]\n', True),
        ('[project]\nname = "a"\ndependencies = []\n', False),
        ('[project]\nname = "a"\n[tool.ruff]\nline-length = 100\n', False),
    ],
)
def test_a_python_project_that_depends_on_something(
    make_repo, repo_of, manifest, expected
):
    repo = repo_of(make_repo({"api/pyproject.toml": manifest}))
    assert [repo.depends(project) for project in repo.projects] == [expected]


def test_lay_05_asks_a_lock_file_of_a_project_of_its_own(make_repo, outcome):
    files = {**ROOT, "web/package.json": WEB, "jobs/worker/pyproject.toml": WORKER}
    assert outcome(make_repo(files), "LAY-05") == (
        "fail",
        "jobs/worker has no lock file; web has no lock file",
    )
    files["web/pnpm-lock.yaml"] = ""
    assert outcome(make_repo(files), "LAY-05") == (
        "fail",
        "jobs/worker has no lock file",
    )
    files["jobs/worker/uv.lock"] = ""
    status, detail = outcome(make_repo(files), "LAY-05")
    assert status == "pass"
    assert detail.startswith(
        "lock file uv.lock, jobs/worker/uv.lock, web/pnpm-lock.yaml;"
    )


def test_lay_05_asks_no_lock_file_of_a_member_or_of_a_project_without_dependencies(
    make_repo, outcome
):
    files = {
        "package.json": '{"name": "root", "private": true, "packageManager": "pnpm@11.2.0"}',
        "pnpm-workspace.yaml": "packages:\n  - packages/*\n",
        "pnpm-lock.yaml": "",
        "packages/a/package.json": WEB,
        "notes/package.json": '{"name": "notes", "scripts": {"build": "node build.mjs"}}',
    }
    assert outcome(make_repo(files), "LAY-05")[0] == "pass"
    files["site/package.json"] = WEB
    assert outcome(make_repo(files), "LAY-05") == ("fail", "site has no lock file")


def test_lay_05_reads_the_projects_where_the_root_has_no_manifest(make_repo, outcome):
    files = {
        "backend/pyproject.toml": WORKER,
        "frontend/package.json": WEB,
        ".python-version": "3.13\n",
        ".nvmrc": "24\n",
    }
    assert outcome(make_repo(files), "LAY-05") == (
        "fail",
        "backend has no lock file; frontend has no lock file",
    )
    files.update({"backend/uv.lock": "", "frontend/package-lock.json": "{}"})
    status, detail = outcome(make_repo(files), "LAY-05")
    assert status == "pass"
    assert detail.startswith("lock file backend/uv.lock, frontend/package-lock.json;")
    # a site with no dependency is no code and has nothing to lock
    alone = {"docs/package.json": '{"name": "docs", "scripts": {"build": "x"}}'}
    assert outcome(make_repo(alone), "LAY-05")[0] == "skip"


def test_lay_05_names_a_few_lock_files_and_counts_the_others(make_repo, outcome):
    files = dict(ROOT)
    for number in range(8):
        files[f"app{number}/package.json"] = WEB
        files[f"app{number}/package-lock.json"] = "{}"
    status, detail = outcome(make_repo(files), "LAY-05")
    assert status == "pass"
    assert detail.startswith(
        "lock file uv.lock, app0/package-lock.json, app1/package-lock.json, app2/package-lock.json, "
        "app3/package-lock.json, app4/package-lock.json and 3 more; compare"
    )


def test_sec_03_judges_every_entry_of_an_ecosystem(make_repo, outcome):
    files = {"package.json": WEB, "admin/package.json": WEB}
    both = dependabot(entry("npm", days=1), entry("npm", "directory: /admin"))
    assert outcome(make_repo({**files, **both}), "SEC-03") == (
        "fail",
        "npm of / waits less than 3 days before it takes a release (cooldown)",
    )
    both = dependabot(entry("npm"), entry("npm", "directory: /admin", days=1))
    assert outcome(make_repo({**files, **both}), "SEC-03") == (
        "fail",
        "npm of /admin waits less than 3 days before it takes a release (cooldown)",
    )
    both = dependabot(entry("npm"), entry("npm", "directory: /admin"))
    assert outcome(make_repo({**files, **both}), "SEC-03") == ("pass", "npm")


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([entry("uv")], "no entry for npm in /web; no entry for pip in /jobs/worker"),
        (
            [entry("uv"), entry("npm"), entry("pip")],
            "no entry for npm in /web; no entry for pip in /jobs/worker",
        ),
        (
            [entry("uv"), entry("npm", "directory: /web")],
            "no entry for pip in /jobs/worker",
        ),
        (
            [
                entry("uv"),
                entry("npm", "directory: /web"),
                entry("uv", "directory: /jobs/worker"),
            ],
            "no entry for pip in /jobs/worker",
        ),
        (
            [
                entry("uv"),
                entry("npm", "directory: /web"),
                entry("bun", "directory: /jobs/worker"),
            ],
            "no entry for pip in /jobs/worker",
        ),
        (
            [
                entry("uv"),
                entry("npm", "directory: /web"),
                entry("pip", "directory: /jobs/*"),
            ],
            "no entry for pip in /jobs/worker",
        ),
        (
            [
                entry("uv"),
                entry("npm", "directory: /web"),
                entry("pip", "directory: /jobs/worker/"),
            ],
            "",
        ),
        (
            [
                entry("uv"),
                entry("npm", "directories:\n      - /admin\n      - /web"),
                entry("pip", "directories: ['/jobs/*']"),
            ],
            "",
        ),
        (
            [
                entry("uv"),
                entry("npm", "directories: ['/*']"),
                entry("pip", "directories: ['**']"),
            ],
            "",
        ),
    ],
    ids=[
        "no entry",
        "entries for the root",
        "one folder of two",
        "another ecosystem",
        "bun for a Python project",
        "a pattern in directory",
        "directory",
        "directories",
        "patterns",
    ],
)
def test_sec_03_asks_an_entry_for_the_folder_of_each_project(
    make_repo, outcome, entries, expected
):
    files = {**ROOT, "web/package.json": WEB, "jobs/worker/pyproject.toml": WORKER}
    result = outcome(make_repo({**files, **dependabot(*entries)}), "SEC-03")
    assert result == (("fail", expected) if expected else ("pass", "npm, pip, uv"))


def test_sec_03_names_the_entry_and_keeps_what_its_ecosystem_supports(
    make_repo, outcome
):
    files = {"api/Dockerfile": "FROM python:3.13\n", "web/Dockerfile": "FROM node:24\n"}
    week = entry("docker", "directory: /web").replace(
        "default-days: 7\n", "default-days: 7\n      semver-major-days: 30\n"
    )
    entries = dependabot(entry("docker", "directory: /api"), week)
    status, detail = outcome(make_repo({**files, **entries}), "SEC-03")
    assert (status, detail.split("; ")[-1]) == (
        "fail",
        "docker of /web sets semver-*-days, which it does not support",
    )
    several = "directories:\n      - /api\n      - /web\n    labels: []"
    entries = dependabot(
        entry("docker", several, days=1), entry("docker", "directory: /x")
    )
    assert outcome(make_repo({**files, **entries}), "SEC-03") == (
        "fail",
        "docker of /api, /web waits less than 3 days before it takes a release (cooldown)",
    )


@pytest.mark.parametrize(
    ("cooldown", "enough"),
    [
        pytest.param("", True, id="the three days of GitHub"),
        pytest.param("default-days: 3", True, id="three days"),
        pytest.param("default-days: 2", False, id="two days"),
        pytest.param("default-days: 0", False, id="no day"),
        pytest.param("default-days: soon", False, id="no number"),
        pytest.param("semver-major-days: 30", True, id="longer for a major version"),
        pytest.param("semver-patch-days: 0", False, id="a patch at once"),
        pytest.param("default-days: 5, semver-minor-days: 1", False, id="a minor"),
        pytest.param("default-days: 7, semver-patch-days: 1", True, id="as before"),
        pytest.param("exclude: [our-own]", True, id="without one package"),
        pytest.param("exclude: ['*']", False, id="without every package"),
    ],
)
def test_sec_03_takes_the_days_of_github_that_nothing_makes_fewer(
    make_repo, outcome, cooldown, enough
):
    update = (
        "version: 2\nupdates:\n  - package-ecosystem: npm\n    directory: /\n"
        "    schedule:\n      interval: weekly\n"
    )
    if cooldown:
        update += f"    cooldown: {{{cooldown}}}\n"
    root = make_repo({"package.json": WEB, ".github/dependabot.yml": update})
    short = "npm waits less than 3 days before it takes a release (cooldown)"
    expected = ("pass", "npm") if enough else ("fail", short)
    assert outcome(root, "SEC-03") == expected
    assert outcome(root, "SEC-03", profile="starter") == expected
    week = "" if "default-days: 7" in cooldown else "npm has no cooldown.default-days"
    status, detail = outcome(root, "SEC-03", profile="strict")
    assert status == "fail"
    assert detail.startswith(week)
    assert detail.endswith("npm has no group")


def test_sec_03_takes_the_ecosystem_of_a_project_from_its_lock_file(make_repo, outcome):
    files = {
        **ROOT,
        "jobs/worker/pyproject.toml": WORKER,
        "jobs/worker/uv.lock": "",
        "web/package.json": WEB,
        "web/bun.lock": "",
    }
    entries = dependabot(entry("uv"), entry("pip", "directory: /jobs/worker"))
    assert outcome(make_repo({**files, **entries}), "SEC-03") == (
        "fail",
        "no entry for npm in /web; no entry for uv in /jobs/worker",
    )
    entries = dependabot(
        entry("uv", "directories: ['/', '/jobs/worker']"),
        entry("bun", "directory: /web"),
    )
    assert outcome(make_repo({**files, **entries}), "SEC-03") == ("pass", "bun, uv")


def test_sec_03_asks_an_entry_that_reads_the_root_too(make_repo, outcome):
    files = {"package.json": WEB, "admin/package.json": WEB}
    only = dependabot(entry("npm", "directory: /admin"))
    assert outcome(make_repo({**files, **only}), "SEC-03") == (
        "fail",
        "no entry for npm in /",
    )
    for patterns in ("['**']", "['*', '/admin']", "['/ad*', '**/*']"):
        only = dependabot(entry("npm", f"directories: {patterns}"))
        assert outcome(make_repo({**files, **only}), "SEC-03") == (
            "fail",
            "no entry for npm in /",
        )
    both = dependabot(entry("npm", "directories: ['/', '/admin']"))
    assert outcome(make_repo({**files, **both}), "SEC-03") == ("pass", "npm")
    bun = dependabot(entry("npm", "directory: /admin"), entry("bun"))
    assert outcome(make_repo({**files, **bun}), "SEC-03") == ("pass", "bun, npm")


def test_sec_03_names_a_folder_as_it_is_written(make_repo, outcome):
    files = {
        ".gen/package.json": '{"name": "gen", "version": "1.0.0", "dependencies": {"x": "1"}}',
        **dependabot(entry("github-actions")),
    }
    assert outcome(make_repo(files), "SEC-03") == (
        "fail",
        "no entry for npm in /.gen",
    )


def test_sec_03_asks_nothing_more_for_a_member_or_a_project_without_dependencies(
    make_repo, outcome
):
    files = {
        "package.json": '{"name": "root", "private": true, "workspaces": ["packages/*"]}',
        "packages/a/package.json": WEB,
        "notes/package.json": '{"name": "notes", "scripts": {"build": "node build.mjs"}}',
        **dependabot(entry("npm")),
    }
    assert outcome(make_repo(files), "SEC-03") == ("pass", "npm")


def test_sec_03_an_entry_without_a_folder_reads_the_root(make_repo, outcome):
    files = {
        "package.json": WEB,
        **dependabot(entry("npm", "open-pull-requests-limit: 5")),
    }
    assert outcome(make_repo(files), "SEC-03") == ("pass", "npm")


def test_many_projects_and_many_patterns_cost_no_time(make_repo, outcome):
    files = {f"p{number}/package.json": WEB for number in range(300)}
    patterns = "directories:\n" + "".join(
        f"      - /q{number}/*/x*\n" for number in range(1000)
    )
    entries = dependabot(*(entry("npm", patterns.rstrip("\n")) for _ in range(30)))
    root = make_repo({**files, **entries})
    start = time.perf_counter()
    status, detail = outcome(root, "SEC-03")
    assert time.perf_counter() - start < 5
    assert status == "fail"
    assert detail.startswith("no entry for npm in /p0; no entry for npm in /p1;")
