"""The packages of a monorepo: which folders the audit takes for one."""

from __future__ import annotations

import time

import pytest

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
    assert (repo.python, repo.node) == (False, False)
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
