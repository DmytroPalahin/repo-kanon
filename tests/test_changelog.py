"""tools/changelog.py: the format of CHANGELOG.md, the notes of a release, and release-check."""

from __future__ import annotations

import importlib.util
import json
import sys

import pytest

import changelog

GOOD = """\
# Changelog

All notable changes of this project.

## [Unreleased]

### Added

- Something new.

## [1.2.0] - 2026-03-01

### Fixed

- A bug.

## [1.1.0] - 2026-02-01

### Added

- The start.

[Unreleased]: https://github.com/owner/demo/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/owner/demo/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/owner/demo/releases/tag/v1.1.0
"""


def with_changes(*changes: tuple[str, str]) -> str:
    """GOOD with each (old, new) replaced; old must be there."""
    text = GOOD
    for old, new in changes:
        assert old in text, old
        text = text.replace(old, new)
    return text


@pytest.fixture
def without_tomllib(monkeypatch):
    """Python 3.9 and 3.10: find_spec("tomllib") is None, so the pattern reads the version."""
    real = importlib.util.find_spec

    def find_spec(name, *args, **kwargs):
        return None if name == "tomllib" else real(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)


# --------------------------------------------------------------------------- the format


def test_a_good_changelog_has_no_problem():
    assert changelog.problems(GOOD) == []


def test_sections_are_read_in_order_without_the_links():
    assert changelog.sections(GOOD) == [
        ("Unreleased", None, "### Added\n\n- Something new."),
        ("1.2.0", "2026-03-01", "### Fixed\n\n- A bug."),
        ("1.1.0", "2026-02-01", "### Added\n\n- The start."),
    ]


BAD = [
    pytest.param(
        [("## [Unreleased]", "## Unreleased")],
        [
            "'## Unreleased' is not the heading of a section: ## [X.Y.Z] - YYYY-MM-DD",
            "the first section must be '## [Unreleased]'",
        ],
        id="Unreleased without brackets",
    ),
    pytest.param(
        [("## [1.2.0] - 2026-03-01", "## [1.2.0]")],
        ["[1.2.0] has no date (## [1.2.0] - YYYY-MM-DD)"],
        id="no date",
    ),
    pytest.param(
        [("2026-03-01", "2026-02-30")],
        ["[1.2.0] has a date that does not exist: 2026-02-30"],
        id="a date that does not exist",
    ),
    pytest.param(
        [("- A bug.\n", "Nothing listed.\n")],
        ["[1.2.0] has no entry: a release lists what it changes"],
        id="no entry",
    ),
    pytest.param(
        [
            ("## [1.2.0] - 2026-03-01", "## [1.2] - 2026-03-01"),
            ("[1.2.0]: ", "[1.2]: "),
        ],
        [
            "[1.2] is not a semantic version",
            "[Unreleased] link should end with /compare/v1.1.0...HEAD",
        ],
        id="not a semantic version",
    ),
    pytest.param(
        [
            ("## [1.2.0]", "## [1.0.0]"),
            (
                "[1.2.0]: https://github.com/owner/demo/compare/v1.1.0...v1.2.0",
                "[1.0.0]: https://github.com/owner/demo/compare/v1.1.0...v1.0.0",
            ),
        ],
        [
            "releases must be listed from the newest to the oldest",
            "[Unreleased] link should end with /compare/v1.0.0...HEAD",
        ],
        id="out of order",
    ),
    pytest.param(
        [("[1.1.0]: https://github.com/owner/demo/releases/tag/v1.1.0\n", "")],
        ["[1.1.0] has no link reference at the bottom of the file"],
        id="no link",
    ),
    pytest.param(
        [("compare/v1.1.0...v1.2.0", "compare/v1.0.0...v1.2.0")],
        ["[1.2.0] link should end with /compare/v1.1.0...v1.2.0"],
        id="a wrong link",
    ),
    pytest.param(
        [("### Fixed", "### Bugs")],
        [
            "[1.2.0] unknown category '### Bugs'; use one of ['Added', 'Changed', 'Deprecated', 'Fixed', 'Removed', 'Security']"
        ],
        id="unknown category",
    ),
    pytest.param(
        [("## [Unreleased]\n\n### Added\n\n- Something new.\n\n", "")],
        ["the first section must be '## [Unreleased]'"],
        id="no Unreleased",
    ),
]


@pytest.mark.parametrize(("changes", "expected"), BAD)
def test_problems_of_a_changelog(changes, expected):
    assert changelog.problems(with_changes(*changes)) == expected


def test_an_empty_changelog():
    assert changelog.problems("") == ["the first section must be '## [Unreleased]'"]


def test_versions_sort_as_numbers():
    assert changelog.semver_key("1.10.0") > changelog.semver_key("1.9.0")
    assert changelog.semver_key("2.0.0-rc.1") == (2, 0, 0)


def test_expected_links_compare_each_release_with_the_one_before():
    assert changelog.expected_link_suffixes(["1.2.0", "1.1.0", "1.0.0"]) == {
        "Unreleased": "/compare/v1.2.0...HEAD",
        "1.2.0": "/compare/v1.1.0...v1.2.0",
        "1.1.0": "/compare/v1.0.0...v1.1.0",
        "1.0.0": "/releases/tag/v1.0.0",
    }
    assert changelog.expected_link_suffixes([]) == {}


# --------------------------------------------------------------------------- notes


@pytest.mark.parametrize(
    ("version", "body"),
    [
        ("1.2.0", "### Fixed\n\n- A bug.\n"),
        ("v1.2.0", "### Fixed\n\n- A bug.\n"),
        ("1.1.0", "### Added\n\n- The start.\n"),
    ],
)
def test_notes_of_a_release(version, body):
    assert changelog.notes(GOOD, version) == body


def test_notes_of_a_missing_release():
    with pytest.raises(
        ValueError,
        match=r"^no section for 9.9.9 in CHANGELOG.md; add '## \[9.9.9\] - YYYY-MM-DD' first$",
    ):
        changelog.notes(GOOD, "9.9.9")


def test_notes_of_an_empty_release():
    text = with_changes(
        (
            "## [1.2.0] - 2026-03-01\n\n### Fixed\n\n- A bug.\n",
            "## [1.2.0] - 2026-03-01\n",
        )
    )
    with pytest.raises(ValueError, match=r"^the section of 1.2.0 is empty$"):
        changelog.notes(text, "1.2.0")


# --------------------------------------------------------------------------- the version of the project


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (
            {"pyproject.toml": '[project]\nname = "x"\nversion = "1.2.0"\n'},
            ("pyproject.toml", "1.2.0"),
        ),
        ({"package.json": '{"version": "3.0.0"}'}, ("package.json", "3.0.0")),
        (
            {
                "pyproject.toml": '[tool.x]\nversion = "9"\n',
                "package.json": '{"version": "3.0.0"}',
            },
            ("package.json", "3.0.0"),
        ),
        (
            {
                "pyproject.toml": '[project]\nversion = "1.0.0"\n',
                "package.json": '{"version": "3.0.0"}',
            },
            ("pyproject.toml", "1.0.0"),
        ),
    ],
)
def test_project_version(make_repo, files, expected):
    assert changelog.project_version(make_repo(files)) == expected


@pytest.mark.parametrize(
    "files",
    [
        {},
        {"package.json": '{"version": 3}'},
        {"pyproject.toml": '[project]\nname = "x"\n'},
    ],
)
def test_project_version_without_a_version(make_repo, files):
    with pytest.raises(
        ValueError, match=r"^no version in pyproject.toml or package.json$"
    ):
        changelog.project_version(make_repo(files))


@pytest.mark.parametrize("tomllib", [True, False], ids=["tomllib", "pattern"])
@pytest.mark.parametrize(
    ("text", "version"),
    [
        ('[project]\nname = "x"\nversion = "1.2.0"\n', "1.2.0"),
        ("[project]\nversion = '1.2.0'\n", "1.2.0"),
        ('[tool.demo]\nversion = "1.2.0"\n', None),
        ('[project]\nname = "x"\n\n[tool.demo]\nversion = "9.9.9"\n', None),
        ("", None),
    ],
)
def test_toml_version(request, text, version, tomllib):
    if tomllib and sys.version_info < (3, 11):
        pytest.skip("tomllib comes with Python 3.11")
    if not tomllib:
        request.getfixturevalue("without_tomllib")
    assert changelog.toml_version(text) == version


def test_the_pattern_reads_a_version_after_an_array(without_tomllib):
    text = '[project]\nname = "x"\nauthors = [{name = "Sam"}]\nversion = "1.2.0"\n'
    assert changelog.toml_version(text) == "1.2.0"


@pytest.mark.parametrize(
    ("manifest", "text", "builds"),
    [
        ("pyproject.toml", "[build-system]\nrequires = []\n[project]\n", True),
        ("pyproject.toml", "[project]\n", False),
        ("pyproject.toml", "# [build-system]\n[project]\n", False),
        ("package.json", "{}", True),
        ("package.json", '{"private": true}', False),
        ("package.json", '{"private": "true"}', True),
    ],
)
def test_builds_package(make_repo, manifest, text, builds):
    assert changelog.builds_package(make_repo({manifest: text}), manifest) is builds


# --------------------------------------------------------------------------- release-check


@pytest.fixture
def released(make_repo, git, monkeypatch):
    """released(files): a repository whose HEAD is on origin/main, as changelog.ROOT."""

    def make(files):
        root = make_repo(
            {"CHANGELOG.md": GOOD, **files}, message="🚀 chore(release): 1.2.0"
        )
        git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
        monkeypatch.setattr(changelog, "ROOT", root)
        monkeypatch.setattr(changelog, "CHANGELOG", root / "CHANGELOG.md")
        return root

    return make


PACKAGE = '[build-system]\nrequires = ["uv_build"]\n\n[project]\nname = "demo"\nversion = "1.2.0"\n'


@pytest.mark.parametrize("version", ["1.2.0", "v1.2.0"])
def test_release_check_passes_when_head_can_be_tagged(released, version):
    released({"pyproject.toml": PACKAGE})
    assert changelog.release_check(version) == []


def test_release_check_another_version(released):
    released({"pyproject.toml": PACKAGE})
    assert changelog.release_check("1.3.0") == [
        "pyproject.toml is at version 1.2.0, not 1.3.0",
        "no section for 1.3.0 in CHANGELOG.md; add '## [1.3.0] - YYYY-MM-DD' first",
    ]


def test_release_check_refuses_changes_not_committed(released):
    root = released({"pyproject.toml": PACKAGE})
    (root / "CHANGELOG.md").write_text(GOOD + "\n", encoding="utf-8")
    assert changelog.release_check("1.2.0") == [
        "pyproject.toml or CHANGELOG.md has changes that are not committed"
    ]


def test_release_check_refuses_a_head_outside_main(released, git):
    root = released({"pyproject.toml": PACKAGE})
    git(root, "commit", "-q", "--allow-empty", "-m", "✨ feat: on a branch")
    assert changelog.release_check("1.2.0") == [
        "HEAD is not a commit of origin/main: a release is tagged on main"
    ]


def test_release_check_without_origin_main(released, git):
    root = released({"pyproject.toml": PACKAGE})
    git(root, "update-ref", "-d", "refs/remotes/origin/main")
    assert changelog.release_check("1.2.0") == [
        "HEAD is not a commit of origin/main: a release is tagged on main"
    ]


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(
            {"pyproject.toml": '[project]\nname = "demo"\nversion = "0.0.0"\n'},
            [],
            id="python, no package",
        ),
        pytest.param(
            {"pyproject.toml": PACKAGE.replace("1.2.0", "0.0.0")},
            ["pyproject.toml is at version 0.0.0, not 1.2.0"],
            id="python package",
        ),
        pytest.param(
            {"package.json": json.dumps({"private": True, "version": "0.0.0"})},
            [],
            id="private node",
        ),
        pytest.param(
            {"package.json": json.dumps({"version": "0.0.0"})},
            ["package.json is at version 0.0.0, not 1.2.0"],
            id="node package",
        ),
        pytest.param(
            {"pyproject.toml": '[project]\nname = "demo"\nversion = "1.0.0"\n'},
            ["pyproject.toml is at version 1.0.0, not 1.2.0"],
            id="no package, another version",
        ),
    ],
)
def test_release_check_a_project_without_package_keeps_0_0_0(released, files, expected):
    released(files)
    assert changelog.release_check("1.2.0") == expected


def test_release_check_without_a_manifest(released):
    released({})
    assert changelog.release_check("1.2.0") == [
        "no version in pyproject.toml or package.json"
    ]


def test_release_check_without_a_changelog(released, git):
    root = released({"pyproject.toml": PACKAGE})
    git(root, "rm", "-q", "CHANGELOG.md")
    git(root, "commit", "-q", "-m", "🔧 chore: drop the changelog")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    [issue] = changelog.release_check("1.2.0")
    assert "CHANGELOG.md" in issue


# --------------------------------------------------------------------------- the command line


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["check", "1.0.0"],
        ["notes"],
        ["release-check"],
        ["publish", "1.0.0"],
        ["notes", "1", "2"],
    ],
)
def test_main_prints_the_usage(capsys, argv):
    assert changelog.main(argv) == 2
    assert capsys.readouterr().err == changelog.USAGE


def test_main_check(released, capsys):
    root = released({"pyproject.toml": PACKAGE})
    assert changelog.main(["check"]) == 0
    assert capsys.readouterr().out == "✓ CHANGELOG.md follows Keep a Changelog\n"
    (root / "CHANGELOG.md").write_text(
        GOOD.replace("## [Unreleased]", "## Unreleased"), encoding="utf-8"
    )
    assert changelog.main(["check"]) == 1
    assert capsys.readouterr().err.splitlines() == [
        "✗ CHANGELOG.md: '## Unreleased' is not the heading of a section: ## [X.Y.Z] - YYYY-MM-DD",
        "✗ CHANGELOG.md: the first section must be '## [Unreleased]'",
    ]


def test_main_notes(released, capsys):
    released({"pyproject.toml": PACKAGE})
    assert changelog.main(["notes", "v1.2.0"]) == 0
    assert capsys.readouterr().out == "### Fixed\n\n- A bug.\n"
    assert changelog.main(["notes", "9.9.9"]) == 1
    assert capsys.readouterr().err.startswith("error: no section for 9.9.9")


def test_main_release_check(released, capsys):
    released({"pyproject.toml": PACKAGE})
    assert changelog.main(["release-check", "v1.2.0"]) == 0
    assert capsys.readouterr().out == "✓ HEAD can be tagged v1.2.0\n"
    assert changelog.main(["release-check", "2.0.0"]) == 1
    assert capsys.readouterr().err.startswith(
        "✗ pyproject.toml is at version 1.2.0, not 2.0.0\n"
    )


def test_main_without_git_says_so(monkeypatch, capsys):
    monkeypatch.setattr(changelog.shutil, "which", lambda _name: None)
    assert changelog.main(["release-check", "1.0.0"]) == 1
    assert capsys.readouterr().err == "✗ git is not installed\n"
