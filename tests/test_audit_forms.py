"""The audit finds what a project has in another form than the templates of the skill."""

from __future__ import annotations

import pytest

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
