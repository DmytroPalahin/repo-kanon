"""The audit finds a document as GitHub does: any case, usual names, the .github of the owner."""

from __future__ import annotations

import base64

import pytest

import audit

CONDUCT = "# Code of conduct\n\nWrite to @owner.\n"
RELEASES = "# Changes\n\n## Version 1.2.0\n\n- Two.\n\n## Version 1.1.0\n\n- One.\n"


@pytest.fixture
def owner_github(fake_github):
    """owner_github(files): a GitHub whose owner has a repository .github with these files."""

    def make(files: dict[str, str]) -> audit.GitHub:
        place = "repos/owner/.github"
        tree = [{"path": name, "type": "blob"} for name in files]
        answers = {
            f"{place}/contents/{name}": (
                200,
                {"content": base64.b64encode(text.encode()).decode()},
            )
            for name, text in files.items()
        }
        return fake_github(
            {f"{place}/git/trees/HEAD?recursive=1": (200, {"tree": tree}), **answers}
        )

    return make


@pytest.mark.parametrize(
    "name",
    ["license", "LICENSE.md", "LICENCE", "License.txt", "COPYING", "UNLICENSE"],
)
def test_doc_02_finds_a_license_under_its_usual_names(make_repo, outcome, name):
    status, detail = outcome(make_repo({name: "MIT License\n"}), "DOC-02")
    assert status == "pass", detail


def test_doc_02_a_file_about_licenses_is_not_the_license(make_repo, outcome):
    root = make_repo({"licenses.json": "{}\n", "docs/license.md": "# License\n"})
    assert outcome(root, "DOC-02") == ("fail", "no LICENSE file")


@pytest.mark.parametrize(
    "name",
    [
        ".github/code_of_conduct.md",
        "docs/code_of_conduct.md",
        "code-of-conduct.md",
        "CODE_OF_CONDUCT.rst",
    ],
)
def test_doc_05_finds_the_code_of_conduct_whatever_its_case_and_place(
    make_repo, outcome, name
):
    assert outcome(make_repo({name: CONDUCT}), "DOC-05") == ("pass", name)


def test_doc_04_reads_a_security_policy_in_lower_case(make_repo, outcome):
    root = make_repo({".github/security.md": "# Security\n\nMail us.\n"})
    status, detail = outcome(root, "DOC-04")
    assert status == "fail"
    assert detail.startswith("does not give the scope")


def test_the_copy_of_the_folder_github_reads_first_wins(make_repo, repo_of):
    root = make_repo({"SECURITY.md": "root\n", ".github/security.md": "first\n"})
    assert repo_of(root).document("SECURITY.md") == ".github/security.md"


def test_doc_05_takes_the_document_the_owner_lends(make_repo, outcome, owner_github):
    root = make_repo({"README.md": "# demo\n"})
    github = owner_github({"code-of-conduct.md": CONDUCT})
    assert outcome(root, "DOC-05", github=github) == (
        "pass",
        "owner/.github: code-of-conduct.md",
    )
    assert outcome(root, "DOC-05", github=owner_github({})) == (
        "fail",
        "CODE_OF_CONDUCT.md is missing",
    )
    status, detail = outcome(root, "DOC-05")
    assert status == "fail"
    assert "--github also looks in the repository .github of the owner" in detail


def test_the_own_document_goes_before_the_lent_one(make_repo, outcome, owner_github):
    root = make_repo({"CODE_OF_CONDUCT.md": "# Code of conduct\n\nBe kind.\n"})
    github = owner_github({"CODE_OF_CONDUCT.md": CONDUCT})
    assert outcome(root, "DOC-05", github=github) == (
        "fail",
        "the code of conduct names no contact",
    )


def test_the_repository_dot_github_lends_nothing_to_itself(
    make_repo, repo_of, fake_github
):
    github = fake_github({}, name="owner/.github")
    assert repo_of(make_repo({}), github=github).lent == {}
    assert github.calls == []


def test_doc_07_takes_the_forms_the_owner_lends(make_repo, outcome, owner_github):
    root = make_repo({"README.md": "# demo\n"})
    form = ".github/ISSUE_TEMPLATE/bug.yml"
    github = owner_github({form: "name: Bug\n"})
    assert outcome(root, "DOC-07", github=github) == (
        "pass",
        "1 form(s) lent by the repository .github of the owner",
    )
    # a folder of its own switches the lent one off
    own = make_repo({".github/ISSUE_TEMPLATE/question.md": "Ask.\n"})
    assert outcome(own, "DOC-07", github=github)[0] == "fail"


def test_the_template_of_a_pull_request_may_be_lent(make_repo, repo_of, owner_github):
    github = owner_github({".github/PULL_REQUEST_TEMPLATE.md": "## Checks\n"})
    assert repo_of(make_repo({}), github=github).pr_template == "## Checks\n"
    assert repo_of(make_repo({})).pr_template == ""


@pytest.mark.parametrize(
    "name", ["CHANGES.md", "HISTORY.md", "RELEASE-NOTES.md", "docs/release-notes.md"]
)
def test_doc_06_reads_a_changelog_under_another_name(make_repo, outcome, name):
    status, detail = outcome(make_repo({name: RELEASES}), "DOC-06")
    assert status == "fail"
    assert detail.startswith(f"the changelog is {name}; '## Version 1.2.0' is not")


def test_doc_06_a_page_about_releases_is_not_a_changelog(make_repo, outcome):
    page = "# Releases\n\n## Release cycle\n\nOne a month.\n"
    root = make_repo({"docs/releases.md": page, "HISTORY.md": "# How it began\n"})
    assert outcome(root, "DOC-06") == ("fail", "CHANGELOG.md is missing")


def test_doc_06_leaves_other_forms_to_a_person(make_repo, outcome):
    assert outcome(
        make_repo({"CHANGES.rst": "Version 1.0\n===========\n"}), "DOC-06"
    ) == (
        "manual",
        "CHANGES.rst is not Markdown: read its format by hand",
    )
    root = make_repo({"packages/one/CHANGELOG.md": RELEASES})
    assert outcome(root, "DOC-06") == (
        "manual",
        "each package keeps its own, read them: packages/one/CHANGELOG.md",
    )


@pytest.mark.parametrize(
    ("text", "versions"),
    [
        (
            "## [Unreleased]\n\n## [0.2.0] - 2026-02-01\n\n## [0.1.0] - 2026-01-01\n",
            ["0.2.0", "0.1.0"],
        ),
        ("## v7.1.0 (2026-12-11)\n\n### 2.0 is over\n", ["7.1.0"]),
        (
            "2.32.0 (2026-05-20)\n-------------------\n\n2.31.0 (2026-01-02)\n---\n",
            ["2.32.0", "2.31.0"],
        ),
        ("# 1.5.0\n\n* One.\n", ["1.5.0"]),
        ("## Unreleased\n\n## Latest changes\n", []),
    ],
)
def test_released_versions_reads_the_usual_headings(text, versions):
    assert audit.released_versions(text) == versions
