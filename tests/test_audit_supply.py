"""The rules about what comes in and what goes out: waiting, confirming, limiting."""

from __future__ import annotations

import json
import math

import pytest

import audit

# --------------------------------------------------------------------------- SEC-13


@pytest.mark.parametrize(
    ("value", "unit", "days"),
    [
        ("3 days", "d", 3),
        ("1 week", "d", 7),
        ("P3D", "d", 3),
        ("PT36H", "d", 1.5),
        ("3d", "m", 3),
        ("2 months", "d", 60),
        (4320, "m", 3),
        ("1440", "m", 1),
        (259200, "s", 3),
        (0, "m", 0),
        ("soon", "d", 0),
        ("2026-12-01T00:00:00Z", "d", math.inf),
    ],
)
def test_a_time_is_read_as_days(value, unit, days):
    assert audit.in_days(value, unit) == pytest.approx(days)


def node(lock: str, manager: str = "", **files: str) -> dict[str, str]:
    """A Node project with this lock file, and the version of its package manager."""
    package = {"name": "demo", **({"packageManager": manager} if manager else {})}
    return {"package.json": json.dumps(package), lock: "\n", **files}


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(
            {"uv.lock": "", "pyproject.toml": '[tool.uv]\nexclude-newer = "3 days"\n'},
            ("pass", "uv waits 3 day(s)"),
            id="uv",
        ),
        pytest.param(
            {"uv.lock": "", "uv.toml": 'exclude-newer = "P7D"\n'},
            ("pass", "uv waits 7 day(s)"),
            id="uv.toml",
        ),
        pytest.param(
            {"uv.lock": "", "pyproject.toml": "[tool.uv]\npackage = false\n"},
            (
                "fail",
                "uv takes a release at once: set tool.uv.exclude-newer in pyproject.toml",
            ),
            id="uv does not",
        ),
        pytest.param(
            {"poetry.lock": "", "poetry.toml": "[solver]\nmin-release-age = 3\n"},
            ("pass", "Poetry waits 3 day(s)"),
            id="Poetry",
        ),
        pytest.param(
            node(
                "package-lock.json", **{".npmrc": "fund=false\nmin-release-age = 2\n"}
            ),
            ("pass", "npm waits 2 day(s)"),
            id="npm",
        ),
        pytest.param(
            node("package-lock.json", **{".npmrc": "# min-release-age=2\n"}),
            ("fail", "npm takes a release at once: set min-release-age in .npmrc"),
            id="npm with a comment",
        ),
        pytest.param(
            node(
                "pnpm-lock.yaml",
                **{"pnpm-workspace.yaml": "minimumReleaseAge: 4320\n"},
            ),
            ("pass", "pnpm waits 3 day(s)"),
            id="pnpm",
        ),
        pytest.param(
            node("pnpm-lock.yaml", "pnpm@11.0.0+sha512.abc"),
            ("pass", "pnpm waits 1 day(s)"),
            id="pnpm 11 by itself",
        ),
        pytest.param(
            node("pnpm-lock.yaml", "pnpm@10.30.1"),
            (
                "fail",
                "pnpm takes a release at once: set minimumReleaseAge in pnpm-workspace.yaml",
            ),
            id="pnpm 10 does not",
        ),
        pytest.param(
            node(
                "pnpm-lock.yaml",
                "pnpm@11.2.0",
                **{"pnpm-workspace.yaml": "minimumReleaseAge: 0\n"},
            ),
            (
                "fail",
                "pnpm takes a release at once: set minimumReleaseAge in pnpm-workspace.yaml",
            ),
            id="pnpm 11 switched off",
        ),
        pytest.param(
            node("yarn.lock", "yarn@4.15.0"),
            ("pass", "Yarn waits 1 day(s)"),
            id="Yarn 4.15 by itself",
        ),
        pytest.param(
            node(
                "yarn.lock", "yarn@4.9.2", **{".yarnrc.yml": "npmMinimalAgeGate: 12h\n"}
            ),
            ("fail", "Yarn waits 0.5 day(s): set npmMinimalAgeGate in .yarnrc.yml"),
            id="Yarn waits too little",
        ),
        pytest.param(
            node(
                "bun.lock", **{"bunfig.toml": "[install]\nminimumReleaseAge = 259200\n"}
            ),
            ("pass", "Bun waits 3 day(s)"),
            id="Bun",
        ),
        pytest.param(
            node(
                "package-lock.json", **{"uv.lock": "", ".npmrc": "min-release-age=3\n"}
            ),
            (
                "fail",
                "uv takes a release at once: set tool.uv.exclude-newer in pyproject.toml",
            ),
            id="one of two",
        ),
        pytest.param(
            {"yarn.lock": "# yarn lockfile v1\n"},
            ("skip", "no lock file of a package manager that can wait"),
            id="Yarn 1 cannot",
        ),
    ],
)
def test_sec_13_a_release_waits(make_repo, outcome, files, expected):
    assert outcome(make_repo(files), "SEC-13") == expected


# --------------------------------------------------------------------------- SEC-14

PUBLISH = """\
on: {push: {tags: ["v*"]}}
jobs:
  publish:
    environment: npm
    steps:
      - run: npm publish
"""
REVIEWED = {
    "protection_rules": [{"type": "branch_policy"}, {"type": "required_reviewers"}]
}


@pytest.mark.parametrize(
    ("workflow", "environment", "expected"),
    [
        (PUBLISH, REVIEWED, ("pass", "")),
        (
            PUBLISH,
            {"protection_rules": [{"type": "branch_policy"}]},
            ("fail", "the environment npm has no required reviewer"),
        ),
        (
            PUBLISH.replace("    environment: npm\n", ""),
            REVIEWED,
            (
                "fail",
                "no environment to ask a person: .github/workflows/npm.yml: publish",
            ),
        ),
        (
            PUBLISH.replace("npm publish", "npm stage publish").replace(
                "    environment: npm\n", ""
            ),
            REVIEWED,
            ("pass", "npm stage publish: a maintainer approves each version"),
        ),
    ],
)
def test_sec_14_a_person_confirms(
    make_repo, outcome, fake_github, workflow, environment, expected
):
    root = make_repo({".github/workflows/npm.yml": workflow})
    github = fake_github(
        {"": (200, {"private": False}), "environments/npm": (200, environment)}
    )
    assert outcome(root, "SEC-14", github=github) == expected


def test_sec_14_leaves_to_a_person_what_github_does_not_say(
    make_repo, outcome, fake_github
):
    root = make_repo({".github/workflows/npm.yml": PUBLISH})
    assert outcome(root, "SEC-14")[0] == "manual"
    public = fake_github({"": (200, {"private": False})})
    assert outcome(root, "SEC-14", github=public)[0] == "manual"
    private = fake_github({"": (200, {"private": True})})
    status, detail = outcome(root, "SEC-14", github=private)
    assert (status, "GitHub Enterprise" in detail) == ("skip", True)


def test_staged_publishing_is_publishing(make_repo, outcome):
    """SEC-06 asks a job that stages a version for the same as one that publishes."""
    workflow = PUBLISH.replace("npm publish", "npm stage publish")
    root = make_repo({".github/workflows/npm.yml": workflow})
    assert outcome(root, "SEC-06") == (
        "fail",
        ".github/workflows/npm.yml: publish lacks id-token: write",
    )


# --------------------------------------------------------------------------- GH-21

CAP = "interaction-limits/pulls/creation-cap"


@pytest.mark.parametrize(
    ("repository", "cap", "expected"),
    [
        ({}, {"enabled": True, "max_open_pull_requests": 3}, ("pass", "3 at most")),
        (
            {},
            {"enabled": False, "max_open_pull_requests": 1},
            ("fail", "a person without write access may open any number"),
        ),
        (
            {"pull_request_creation_policy": "collaborators_only"},
            {"enabled": False},
            ("pass", "only collaborators open pull requests"),
        ),
        (
            {"has_pull_requests": False},
            {"enabled": False},
            ("pass", "only collaborators open pull requests"),
        ),
    ],
)
def test_gh_21_limits_the_open_pull_requests(
    make_repo, outcome, fake_github, repository, cap, expected
):
    answers = {"": (200, {"private": False, **repository}), CAP: (200, cap)}
    root = make_repo({"README.md": "# Demo\n"})
    assert outcome(root, "GH-21", github=fake_github(answers)) == expected


def test_gh_21_says_when_the_limit_is_not_readable(make_repo, outcome, fake_github):
    github = fake_github({"": (200, {"private": False}), CAP: (403, "Forbidden")})
    assert outcome(make_repo({"README.md": "# Demo\n"}), "GH-21", github=github) == (
        "manual",
        f"GitHub answered 403 to {CAP}: Forbidden",
    )
