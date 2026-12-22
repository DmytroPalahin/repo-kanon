"""Rules of audit.py that read the Git history, the index or the tags."""

from __future__ import annotations

import json

import pytest

import audit


def commit(git, root, message, name=None):
    """A new commit that changes one file, or none."""
    if name:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(message + "\n", encoding="utf-8")
        git(root, "add", name)
    git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)


def merge(git, root, branch, subject):
    """A merge commit of a branch with one commit, as GitHub makes them."""
    git(root, "switch", "-q", "-c", branch)
    commit(git, root, f"✨ feat: work on {branch}", f"notes/{branch}.md")
    git(root, "switch", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "--no-verify", "-m", subject, branch)


# --------------------------------------------------------------------------- index


def test_lay_02_a_tracked_file_that_gitignore_ignores(model_with, git, outcome):
    root = model_with(
        {"debug.log": "x\n", ".gitignore": (".env\n", ".env\n*.log\n")},
        message="✨ feat: x",
    )
    git(root, "add", "-f", "debug.log")
    status, detail = outcome(root, "LAY-02")
    assert status == "fail"
    assert detail == "tracked files that .gitignore ignores: debug.log"


def test_lay_02_node_folders(make_repo, outcome):
    root = make_repo({"package.json": "{}", ".gitignore": ".DS_Store\n.idea\n.env\n"})
    assert outcome(root, "LAY-02") == ("fail", "nothing for Node (node_modules)")


def test_lay_03_a_file_stored_with_crlf(model_with, outcome):
    root = model_with(
        {
            "legacy.txt": b"one\r\ntwo\r\n",
            ".gitattributes": ("uv.lock", "legacy.txt -text\nuv.lock"),
        },
        message="✨ feat: x",
    )
    assert outcome(root, "LAY-03") == ("fail", "stored with CRLF: legacy.txt")


def test_lay_03_text_auto_stores_lf_whatever_the_file(model_with, outcome):
    root = model_with({"windows.txt": b"one\r\ntwo\r\n"}, message="✨ feat: x")
    assert outcome(root, "LAY-03") == ("pass", "")


# --------------------------------------------------------------------------- FLOW-01


def test_flow_01_a_short_history_needs_no_pull_request(outcome, model_root):
    assert outcome(model_root, "FLOW-01") == (
        "pass",
        "the history; GitHub not read (--github)",
    )


def test_flow_01_many_commits_and_no_pull_request(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    for number in range(4):
        commit(git, root, f"🐛 fix: direct {number}")
    assert outcome(root, "FLOW-01") == (
        "fail",
        "no pull request in the last 5 commits of main",
    )


def test_flow_01_commits_pushed_after_the_last_pull_request(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    commit(git, root, "✨ feat: squashed (#12)")
    commit(git, root, "🐛 fix: pushed to main")
    assert outcome(root, "FLOW-01") == (
        "fail",
        "1 commit(s) pushed to main without a pull request since the last one",
    )


def test_flow_01_every_change_through_a_pull_request(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    for number in range(4):
        merge(
            git,
            root,
            f"feat/part-{number}",
            f"Merge pull request #{number} from o/feat/part-{number}",
        )
    assert outcome(root, "FLOW-01")[0] == "pass"


def test_flow_01_without_commits(make_repo, outcome):
    assert outcome(make_repo({"a": "x"}), "FLOW-01") == ("skip", "no commit yet")


def test_flow_01_nothing_after_commits_since(model_with, outcome):
    root = model_with({}, message="✨ feat: one")
    assert outcome(root, "FLOW-01", since="HEAD") == (
        "skip",
        "no commit of main after HEAD",
    )


# --------------------------------------------------------------------------- FLOW-03


def test_flow_03_reads_the_branches_of_the_merge_commits(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    merge(
        git, root, "feat/good-name", "Merge pull request #1 from owner/feat/good-name"
    )
    merge(git, root, "wip", "Merge pull request #2 from owner/wip")
    merge(
        git,
        root,
        "dependabot/pip/x",
        "Merge pull request #3 from owner/dependabot/pip/x",
    )
    status, detail = outcome(root, "FLOW-03", profile="strict")
    assert status == "fail"
    assert detail == "branches not named <type>/<what>: wip"


def test_flow_03_good_branches(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    merge(git, root, "fix/a-bug", "Merge pull request #1 from owner/fix/a-bug")
    assert outcome(root, "FLOW-03") == ("pass", "1 branch(es)")


# --------------------------------------------------------------------------- FLOW-04, FLOW-05


def test_flow_04_a_commit_that_breaks_the_convention(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    commit(git, root, "Update stuff")
    status, detail = outcome(root, "FLOW-04")
    assert status == "fail"
    assert "'Update stuff' is not <type>(<scope>): <summary>" in detail


def test_flow_04_commits_since_reads_only_the_later_commits(model_with, git, outcome):
    root = model_with({}, message="Initial commit")
    commit(git, root, "✨ feat: adopt the rules")
    assert outcome(root, "FLOW-04")[0] == "fail"
    assert outcome(root, "FLOW-04", since="HEAD~1") == ("pass", "1 commits read")


def test_flow_04_needs_a_hook_and_ci(make_repo, outcome):
    root = make_repo({".github/workflows/ci.yml": "on: push\n"}, message="✨ feat: x")
    assert outcome(root, "FLOW-04") == (
        "fail",
        "no commit-msg hook; CI does not check the commits of a pull request (make commits)",
    )


def test_flow_05_emoji_of_the_type(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    commit(git, root, "fix: no emoji")
    status, detail = outcome(root, "FLOW-05", profile="strict")
    assert status == "fail"
    assert "'fix: no emoji' should start with 🐛" in detail


def test_flow_05_skips_without_commits(make_repo, outcome):
    assert outcome(make_repo({"a": "x"}), "FLOW-05") == ("skip", "no commit yet")


# --------------------------------------------------------------------------- FLOW-07


def signed_commit(git, root, message):
    """A commit object with a signature header: FLOW-07 reads the header, not the key."""
    tree = git(root, "write-tree").strip()
    parent = git(root, "rev-parse", "HEAD").strip()
    signature = "-----BEGIN PGP SIGNATURE-----\n \n iQEz\n -----END PGP SIGNATURE-----"
    raw = (
        f"tree {tree}\nparent {parent}\n"
        "author t <t@example.com> 1767225600 +0000\n"
        "committer t <t@example.com> 1767225600 +0000\n"
        f"gpgsig {signature}\n\n{message}\n"
    )
    path = root / "commit.txt"
    path.write_text(raw, encoding="utf-8")
    sha = git(root, "hash-object", "-t", "commit", "-w", str(path)).strip()
    path.unlink()
    git(root, "update-ref", "refs/heads/main", sha)


def test_flow_07_unsigned_commits_fail(outcome, model_root):
    status, detail = outcome(model_root, "FLOW-07", profile="strict")
    assert status == "fail"
    assert detail.startswith("commits that are not signed: ")


def test_flow_07_signed_commits_pass(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    signed_commit(git, root, "✨ feat: signed")
    assert outcome(root, "FLOW-07", since="HEAD~1") == (
        "pass",
        "1 commit(s) of main after HEAD~1 carry a signature (verified with --github)",
    )


def test_flow_07_an_unsigned_tag_and_a_ruleset_without_signatures(
    model_with, git, outcome
):
    root = model_with(
        {
            ".github/rulesets/main.json": (
                '"type": "required_signatures"',
                '"type": "creation"',
            )
        },
        message="✨ feat: one",
    )
    signed_commit(git, root, "✨ feat: signed")
    git(root, "tag", "-a", "v1.0.0", "-m", "v1.0.0")
    status, detail = outcome(root, "FLOW-07", since="HEAD~1")
    assert status == "fail"
    assert (
        detail
        == "the tag v1.0.0 is not signed; main.json does not require signed commits"
    )


def test_flow_07_skips_without_commits(make_repo, outcome):
    assert outcome(make_repo({"a": "x"}), "FLOW-07") == ("skip", "no commit yet")


# --------------------------------------------------------------------------- tags and releases


def test_a_version_tag_makes_releases(model_with, git, repo_of):
    root = model_with({}, message="✨ feat: one")
    assert repo_of(root).makes_releases is False
    git(root, "tag", "v0.1.0")
    assert repo_of(root).makes_releases is True


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("v0.1.0", ("pass", "not a package: the tag v0.1.0 carries the version")),
        (
            "v0.0.9",
            (
                "fail",
                "the latest tag is v0.0.9, the latest release of CHANGELOG.md is 0.1.0",
            ),
        ),
    ],
)
def test_flow_10_without_a_package_the_tag_carries_the_version(
    model_with, git, outcome, tag, expected
):
    changelog = [
        ("## [Unreleased]\n", "## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n\n- One.\n"),
        (
            "[Unreleased]: ",
            "[0.1.0]: https://github.com/owner/demo/releases/tag/v0.1.0\n[Unreleased]: ",
        ),
    ]
    root = model_with({"CHANGELOG.md": changelog}, message="✨ feat: one")
    git(root, "tag", tag)
    assert outcome(root, "FLOW-10") == expected


def test_flow_10_a_tag_and_a_changelog_without_a_release(model_with, git, outcome):
    root = model_with({}, message="✨ feat: one")
    git(root, "tag", "v1.0.0")
    assert outcome(root, "FLOW-10") == (
        "fail",
        "the latest tag is v1.0.0, and CHANGELOG.md has no release",
    )


def test_flow_10_without_a_changelog_the_tag_carries_the_version(
    model_with, git, outcome
):
    # DOC-06 says that the changelog is missing: FLOW-10 does not say it again
    root = model_with({"CHANGELOG.md": None}, message="✨ feat: one")
    git(root, "tag", "v1.0.0")
    assert outcome(root, "FLOW-10") == (
        "pass",
        "not a package: the tag v1.0.0 carries the version",
    )


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        pytest.param("1.0.0", ("pass", "1.0.0"), id="the same"),
        pytest.param(
            "1.1.0-alpha.1",
            ("pass", "1.1.0-alpha.1 is in development after 1.0.0"),
            id="in development",
        ),
        pytest.param(
            "0.9.0",
            ("fail", "the manifest says 0.9.0, the latest tag is 1.0.0"),
            id="behind the tag",
        ),
    ],
)
def test_flow_10_a_package_without_a_changelog_is_compared_with_the_tag(
    make_repo, git, outcome, version, expected
):
    manifest = json.dumps({"name": "demo", "version": version, "main": "index.js"})
    root = make_repo({"package.json": manifest}, message="✨ feat: one")
    git(root, "tag", "v1.0.0")
    assert outcome(root, "FLOW-10") == expected


def test_latest_tag_sorts_versions_as_numbers(model_with, git, repo_of):
    root = model_with({}, message="✨ feat: one")
    for tag in ("v1.9.0", "v1.10.0", "v1.2.0", "other"):
        git(root, "tag", tag)
    assert audit.latest_tag(repo_of(root)) == "v1.10.0"


def test_recent_commits_are_newest_first_without_merges(model_with, git, repo_of):
    root = model_with({}, message="✨ feat: one")
    merge(git, root, "feat/x", "Merge pull request #1 from o/feat/x")
    commit(git, root, "🐛 fix: two\n\nThe body.")
    messages = [message for _, message in repo_of(root).recent_commits]
    # commits of the same second come in no fixed order: only the newest is sure
    assert messages[0] == "🐛 fix: two\n\nThe body."
    assert sorted(messages[1:]) == ["✨ feat: one", "✨ feat: work on feat/x"]


def test_default_ref_is_origin_head_when_there_is_one(model_with, git, repo_of):
    root = model_with({}, message="✨ feat: one")
    assert repo_of(root).default_ref == "main"
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert repo_of(root).default_ref == "origin/main"
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    repo = repo_of(root)
    assert repo.default_ref == "origin/main"
    assert repo.branch == "main"
