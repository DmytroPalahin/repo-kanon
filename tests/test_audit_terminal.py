"""The report for a person at a terminal: one screen, where a pipe gets the whole Markdown."""

from __future__ import annotations

import os
import re
import sys

import pytest

import audit


def result(
    rule_id: str, status: str = "fail", detail: str = "something is missing"
) -> audit.Result:
    rule = next(rule for rule in audit.RULES if rule.rule_id == rule_id)
    return audit.Result(rule=rule, status=status, detail=detail)


@pytest.fixture
def window(monkeypatch):
    """window(columns): a terminal of this width, without colours."""

    def make(columns: int = 100) -> None:
        monkeypatch.setenv("COLUMNS", str(columns))
        monkeypatch.setenv("LINES", "45")
        monkeypatch.setenv("NO_COLOR", "1")
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    return make


@pytest.fixture
def screen(make_repo, repo_of, window):
    """screen(results): the report for a terminal."""
    repo = repo_of(make_repo({"README.md": "# demo\n"}))
    window()
    return lambda *results, **options: audit.terminal_report(
        repo, list(results), **options
    )


def everything(status: str = "fail") -> list[audit.Result]:
    """A result for each rule of the profile core."""
    return [
        result(rule.rule_id, status) for rule in audit.RULES if rule.profile != "strict"
    ]


def test_a_terminal_gets_a_screen_and_a_pipe_gets_every_rule(capsys, make_repo, window):
    root = str(make_repo({"README.md": "# demo\n"}))
    assert audit.main([root]) == 0
    whole = capsys.readouterr().out
    assert "| LAY-01 " in whole
    window()
    assert audit.main([root]) == 0
    short = capsys.readouterr().out
    assert "| LAY-01 " not in short
    assert short.startswith("repo-kanon on ")
    assert len(short.splitlines()) <= 45
    assert audit.main([root, "--full"]) == 0
    assert capsys.readouterr().out == whole
    assert audit.main([root, "--json"]) == 0
    assert capsys.readouterr().out.startswith("{")


def test_the_exit_code_is_the_same_in_a_terminal(capsys, make_repo, window):
    root = str(make_repo({"README.md": "# demo\n"}))
    window()
    assert audit.main([root, "--fail-on", "must"]) == 1
    assert audit.main([root, "--fail-on", "none"]) == 0


def test_each_of_the_first_five_has_its_reason_its_fix_and_its_page(screen):
    text = screen(*everything())
    assert text.count("\n  Found: something is missing\n") == 5
    assert text.count("\n  Why: ") == text.count("\n  Fix: ") == 5
    assert "✗ CI-10 (must) No privileged trigger runs code from a pull request" in text
    assert "https://dmytropalahin.github.io/repo-kanon/rules/CI-10/\n" in text


def test_the_rest_is_counted_and_a_must_is_named(screen):
    first = ["CI-10", "CI-09", "SEC-09", "CI-02", "SEC-01"]
    names = [*first, "DOC-02", "QA-05", "QA-06", "DOC-16"]
    others = [result(rule.rule_id, "pass") for rule in audit.RULES[:30]]
    text = screen(*map(result, names), *others)
    assert (
        "Then 4 more: 1 must (DOC-02), 2 should, 1 nice. By section: docs 2, quality 2."
    ) in text


def test_a_few_rules_are_all_named(screen):
    text = screen(
        result("CI-01", "pass"), result("CI-14", "skip"), result("CI-03", "fail")
    )
    assert "\n✓ pass   CI-01 CI runs on every pull request" in text
    assert "\n- skip   CI-14 " in text
    assert "\n✗ fail   CI-03 " in text
    assert "more:" not in text


def test_nothing_that_fails_leaves_three_rows(screen):
    text = screen(*everything("pass"))
    assert text.splitlines()[0].endswith("must rules pass.")
    assert text.splitlines()[1].startswith("96 pass. Profile core. GitHub not read")
    assert len(text.splitlines()) == 4


def test_a_long_detail_takes_two_rows(screen):
    text = screen(result("SEC-01", detail="word " * 200))
    block = text.partition("  Found: ")[2].partition("  Why: ")[0]
    assert len(block.splitlines()) == 2
    assert block.endswith(" …\n")


@pytest.mark.parametrize("columns", [20, 40, 80, 100, 300])
def test_no_row_is_wider_than_the_window(screen, window, columns):
    window(columns)
    text = screen(*everything(), hint="One person commits to this project")
    rows = [row for row in text.splitlines() if "https://" not in row]
    assert max(map(len, rows)) <= max(40, min(columns, 100))
    assert "--profile starter" in text


def test_what_a_file_says_cannot_steer_the_terminal(screen):
    hostile = "\x1b[2J\x1b]0;title\x07 first\r\nsecond \x9b31m \u2028third"
    text = screen(result("CI-09", "fail", hostile), colour=False)
    assert not re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]", text)
    assert "first" in text
    assert "\nsecond" not in text


def test_the_name_of_the_folder_cannot_either(make_repo, repo_of, window):
    if os.name == "nt":
        pytest.skip("Windows refuses such a name")
    root = make_repo({"README.md": "# demo\n"})
    odd = root.rename(root.with_name("a\x1b[31m\nb"))
    window()
    assert "\x1b" not in audit.terminal_report(repo_of(odd), [result("CI-09")])
    long = odd.rename(root.with_name("a" * 200))
    text = audit.terminal_report(repo_of(long), [result("CI-09")])
    assert text.startswith(f"repo-kanon on {'a' * 59}…: 0 of 1 must rules pass.")


@pytest.mark.parametrize(
    ("environment", "colours"),
    [
        ({"TERM": "xterm"}, True),
        ({"TERM": "xterm", "NO_COLOR": ""}, True),
        ({"TERM": "xterm", "NO_COLOR": "1"}, False),
        ({"TERM": "dumb"}, False),
    ],
)
def test_colours_only_where_a_terminal_shows_them(monkeypatch, environment, colours):
    for name in ("NO_COLOR", "TERM"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("WT_SESSION", "1")
    assert audit.takes_colour() is colours


def test_an_old_console_of_windows_gets_no_colours(monkeypatch):
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("WT_SESSION", raising=False)
    monkeypatch.setattr(audit.os, "name", "nt")
    assert audit.takes_colour() is False


def test_colours_change_no_word(screen):
    painted = screen(*everything(), colour=True)
    assert "\x1b[1;31m✗ CI-10 " in painted
    assert re.sub(r"\x1b\[[\d;]+m", "", painted) == screen(*everything())


def test_a_copy_in_a_project_gives_the_page_of_the_rule(screen, monkeypatch, tmp_path):
    """tools/kanon_audit.py has no references beside it."""
    monkeypatch.setattr(audit, "__file__", str(tmp_path / "tools/kanon_audit.py"))
    text = screen(result("CI-09"))
    assert "Why" not in text
    assert text.count("https://") == 1


def test_a_file_that_cannot_be_read_is_named(make_repo, repo_of, window):
    repo = repo_of(make_repo({"package.json": "{"}))
    assert repo.read_json("package.json") == {}
    window()
    text = audit.terminal_report(repo, everything("pass"))
    assert "Could not be read: package.json is not valid JSON" in text
