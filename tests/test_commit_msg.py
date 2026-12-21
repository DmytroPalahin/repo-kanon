"""tools/commit_msg.py: the commit-msg hook and the check of a range of commits."""

from __future__ import annotations

import shutil

import pytest

import audit
import commit_msg

NOT_CONVENTIONAL = "does not follow Conventional Commits."


@pytest.mark.parametrize(
    "message",
    [
        pytest.param(
            "✨ feat(cli): add the collect command", id="emoji, type and scope"
        ),
        pytest.param("fix: read a posting without a location", id="no emoji"),
        pytest.param("✨💥 feat(cli)!: rename the collect command", id="breaking"),
        pytest.param("💥 feat!: drop Python 3.8", id="breaking without scope"),
        pytest.param(
            "♻\ufe0f refactor: split the parser", id="emoji with a variation selector"
        ),
        pytest.param(":sparkles: feat: add a shortcode", id="gitmoji shortcode"),
        pytest.param(
            "feat(api/v2.users-x_y): a scope with a path", id="scope with a path"
        ),
        pytest.param("docs: the summary\n\nThe body.\nMore body.", id="with a body"),
        pytest.param("\n\nfeat: after blank lines", id="blank lines before"),
        pytest.param(
            "# Please enter the commit message\nfeat: x\n# comment", id="git comments"
        ),
        pytest.param("feat: " + "x" * 94, id="100 characters"),
        pytest.param("Merge branch 'main' into feat/x", id="merge branch"),
        pytest.param(
            "Merge pull request #3 from owner/feat/x", id="merge pull request"
        ),
        pytest.param("Merge remote-tracking branch 'origin/main'", id="merge remote"),
        pytest.param("Merge 1234567 into abcdef0", id="merge commit into"),
        pytest.param('Revert "feat: add x"', id="revert"),
        pytest.param("fixup! feat: add x", id="fixup"),
        pytest.param("squash! anything", id="squash"),
        pytest.param("amend! anything", id="amend"),
        pytest.param("Merge branch '" + "x" * 200 + "'", id="long merge"),
    ],
)
def test_valid_messages(message):
    assert commit_msg.validate(message) is None


@pytest.mark.parametrize(
    "message",
    [
        pytest.param("Update stuff", id="no type"),
        pytest.param("feature: x", id="unknown type"),
        pytest.param("release: 1.0.0", id="release is a scope, not a type"),
        pytest.param("Feat: x", id="capital type"),
        pytest.param("feat:x", id="no space"),
        pytest.param("feat(): x", id="empty scope"),
        pytest.param("feat!(cli): x", id="bang before the scope"),
        pytest.param("feat: ", id="no subject"),
        pytest.param("✨feat: x", id="no space after the emoji"),
        pytest.param("\u4e2d\u6587 feat: x", id="a word in another alphabet"),
        pytest.param("wip feat: x", id="a word"),
        pytest.param("merge branch 'x'", id="not written by Git"),
    ],
)
def test_messages_that_break_the_convention(message):
    error = commit_msg.validate(message)
    assert error
    first = message.strip().splitlines()[0]
    assert error.startswith(f"'{first}' {NOT_CONVENTIONAL}\nExpected: [emoji ]<type>")


@pytest.mark.parametrize(
    ("message", "error"),
    [
        ("", "the commit message is empty"),
        ("\n  \n", "the commit message is empty"),
        ("# only a comment\n", "the commit message is empty"),
        ("feat: " + "x" * 95, "the first line has 101 characters; 100 at most"),
        (
            "feat: x\nThe body at once.",
            "leave the second line empty between the subject and the body",
        ),
    ],
)
def test_other_errors(message, error):
    assert commit_msg.validate(message) == error


def test_the_types_are_those_of_the_audit():
    assert set(commit_msg.TYPES) | {"release"} == set(audit.EMOJI)


# --------------------------------------------------------------------------- the hook


def test_main_reads_the_file_of_the_hook(tmp_path, capsys):
    good = tmp_path / "good"
    good.write_text("✨ feat: x\n", encoding="utf-8")
    bad = tmp_path / "bad"
    bad.write_text("Update stuff\n", encoding="utf-8")
    assert commit_msg.main([str(good)]) == 0
    assert commit_msg.main([str(bad)]) == 1
    assert capsys.readouterr().err.startswith(f"✗ 'Update stuff' {NOT_CONVENTIONAL}")


@pytest.mark.parametrize(
    "argv",
    [[], ["--range"], ["--range", "a", "b"], ["a", "b"], ["-h"], ["--other", "x"]],
)
def test_main_prints_the_usage(capsys, argv):
    assert commit_msg.main(argv) == 2
    assert capsys.readouterr().err == commit_msg.USAGE


# --------------------------------------------------------------------------- --range


@pytest.fixture
def history(make_repo, git):
    """A repository with three commits, the second with a body."""
    root = make_repo({"a.txt": "a"}, message="✨ feat: one")
    git(
        root,
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "🐛 fix: two\n\nThe body\n\nof two.",
    )
    git(root, "commit", "-q", "--allow-empty", "-m", "📝 docs: three")
    return root


def test_messages_of_reads_hashes_and_bodies_oldest_first(history):
    commits = commit_msg.messages_of("HEAD~2..HEAD", cwd=history)
    assert [message for _, message in commits] == [
        "🐛 fix: two\n\nThe body\n\nof two.\n",
        "📝 docs: three\n",
    ]
    assert all(len(commit) >= 7 for commit, _ in commits)


def test_check_range_accepts_good_commits(history, capsys):
    assert commit_msg.check_range("HEAD~2..HEAD", cwd=history) == 0
    assert (
        capsys.readouterr().out
        == "✓ 2 commit message(s) of HEAD~2..HEAD follow the convention\n"
    )


def test_check_range_of_no_commit(history, capsys):
    assert commit_msg.check_range("HEAD..HEAD", cwd=history) == 0
    assert capsys.readouterr().out.startswith("✓ 0 commit message(s)")


def test_check_range_refuses_each_bad_commit(history, git, capsys):
    git(history, "commit", "-q", "--allow-empty", "-m", "Update stuff")
    git(history, "commit", "-q", "--allow-empty", "-m", "feat: x\nno blank line")
    assert commit_msg.check_range("HEAD~3..HEAD", cwd=history) == 1
    lines = [
        line for line in capsys.readouterr().err.splitlines() if line.startswith("✗ ")
    ]
    assert len(lines) == 2
    assert lines[0].endswith(f"'Update stuff' {NOT_CONVENTIONAL}")
    assert lines[1].endswith(
        ": leave the second line empty between the subject and the body"
    )


def test_check_range_of_an_unknown_revision(history, capsys):
    assert commit_msg.check_range("nowhere..HEAD", cwd=history) == 2
    assert capsys.readouterr().err.startswith("error: fatal: ")


def test_a_range_is_never_read_as_an_option(history, tmp_path, capsys):
    target = tmp_path / "written"
    assert commit_msg.check_range(f"--output={target}", cwd=history) == 2
    assert not target.exists()
    capsys.readouterr()


def test_check_range_without_git(history, monkeypatch, capsys):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    assert commit_msg.check_range("HEAD~1..HEAD", cwd=history) == 2
    assert capsys.readouterr().err == "error: git is not installed\n"


def test_main_range_reads_the_current_folder(history, monkeypatch, capsys):
    monkeypatch.chdir(history)
    assert commit_msg.main(["--range", "HEAD~1..HEAD"]) == 0
    assert "✓ 1 commit message(s)" in capsys.readouterr().out
