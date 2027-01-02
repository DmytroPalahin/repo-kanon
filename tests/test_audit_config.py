"""The file .kanon.toml: the profile, what is left out, and the baseline."""

from __future__ import annotations

import json
import sys

import pytest

import audit
import kanon_reader

# the two readers of TOML: tomllib, and the one for Python 3.9 and 3.10
READERS = [
    pytest.param(
        "tomllib",
        marks=pytest.mark.skipif(sys.version_info < (3, 11), reason="Python 3.11"),
    ),
    "fallback",
]


@pytest.fixture(params=READERS)
def reader(request, monkeypatch):
    if request.param == "fallback":
        monkeypatch.setattr(kanon_reader.importlib.util, "find_spec", lambda _: None)
    return request.param


def run(capsys, *argv: str) -> tuple[int, str, str]:
    code = audit.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def statuses(capsys, *argv: str) -> dict[str, tuple[str, str]]:
    out = run(capsys, *argv, "--json")[1]
    return {
        item["id"]: (item["status"], item["detail"])
        for item in json.loads(out)["results"]
    }


# --------------------------------------------------------------------------- the settings


def test_every_setting_is_read(reader):
    config = audit.read_config("""
# a comment
profile = "strict"  # another
exclude = [
    "docs/*",
    "evals/*/files/*",
]

[skip]
GH-13 = "the owner said \\"no\\" # for now"

[baseline]
DOC-03 = 2
""")
    assert config == audit.Config(
        profile="strict",
        exclude=("docs/*", "evals/*/files/*"),
        skip={"gh-13": 'the owner said "no" # for now'},
        baseline={"DOC-03": 2},
    )


@pytest.mark.parametrize("mark", ['"""', "'''"])
def test_a_text_of_several_lines_is_one_value(reader, mark):
    lines = ["[tool.a]", f"text = {mark}", "[not.a.table]", "key = 1  # kept", mark]
    lines += [f"one = {mark}of one # line{mark}", "after = 2", "[tool.b]", "c = true"]
    assert kanon_reader.parse_toml("\n".join(lines)) == {
        "tool": {
            "a": {
                "text": "[not.a.table]\nkey = 1  # kept\n",
                "one": "of one # line",
                "after": 2,
            },
            "b": {"c": True},
        }
    }


def test_a_text_that_never_ends_takes_the_rest_of_the_file():
    read = kanon_reader.toml_fallback('a = 1\nb = """\n[c]\nd = 2')
    assert read == {"a": 1, "b": "[c]\nd = 2"}


def test_an_empty_file_changes_nothing(reader):
    assert audit.read_config("# nothing yet\n") == audit.Config()


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ('profle = "core"\n', "unknown key profle"),
        ('profile = "lenient"\n', "profile is one of starter, core, strict"),
        ("profile = 3\n", "profile is one of starter, core, strict"),
        ('exclude = "docs/*"\n', "exclude is a list of globs"),
        ("skip = true\n", "skip is a table: [skip]"),
        ('[skip]\nXYZ-01 = "why"\n', "unknown rule XYZ-01 in [skip]"),
        ('[skip]\nGH-13 = ""\n', "GH-13 in [skip] needs its reason"),
        ("[skip]\nGH-13 = true\n", "GH-13 in [skip] needs its reason"),
        ("[baseline]\nDOC-99 = 1\n", "unknown rule DOC-99 in [baseline]"),
        ("[baseline]\nDOC-03 = 0\n", "DOC-03 in [baseline] is a number"),
        ("[baseline]\nDOC-03 = true\n", "DOC-03 in [baseline] is a number"),
    ],
)
def test_a_mistake_is_refused_with_its_name(reader, capsys, make_repo, text, error):
    root = make_repo({".kanon.toml": text})
    code, out, err = run(capsys, str(root))
    assert (code, out) == (2, "")
    assert err.startswith("error: .kanon.toml: ")
    assert error in err


def test_every_mistake_is_named_at_once():
    with pytest.raises(
        ValueError, match=r"unknown key a.*unknown key b.*needs its reason"
    ):
        audit.read_config('a = 1\nb = 2\n[skip]\nGH-13 = " "\n')


@pytest.mark.skipif(sys.version_info < (3, 11), reason="tomllib from Python 3.11")
def test_a_file_that_is_not_toml_is_refused(capsys, make_repo):
    root = make_repo({".kanon.toml": "profile = strict\n"})
    code, _, err = run(capsys, str(root))
    assert code == 2
    assert err.startswith("error: .kanon.toml: ")


def test_the_command_line_wins_over_the_file(capsys, make_repo):
    root = str(
        make_repo(
            {
                "LICENSE": "",
                "docs/a.md": "[x](missing.md)\n",
                ".kanon.toml": 'profile = "starter"\nexclude = ["docs/*"]\n'
                '[skip]\nDOC-01 = "of the file"\nDOC-02 = "of the file"\n',
            }
        )
    )
    out = run(capsys, root)[1]
    assert "Profile **starter**" in out
    assert "to begin with" not in out  # the file has chosen the profile
    assert "Left out: DOC-01, DOC-02." in out
    found = statuses(capsys, root, "--profile", "core", "--skip", "DOC-01: of the line")
    assert found["DOC-01"] == ("skip", "left out: of the line")
    assert found["DOC-02"] == ("skip", "left out: of the file")
    assert len(found) > 25
    assert "missing.md" not in json.dumps(found)


# --------------------------------------------------------------------------- the baseline


@pytest.mark.parametrize(
    ("detail", "number"),
    [
        ("README.md is missing", 1),
        ("a; b; c", 3),
        ("a; b; c; d; e; f; and 4 more", 10),
        ("a; b; c; d; e; f; and 14 more; run scripts/pin_actions.py", 21),
        ("docker has no cooldown.default-days of 7 or more", 1),
        ("no hook gitleaks, ruff, ty", 3),
        ("13 commit(s) pushed to main without a pull request since the last one", 13),
        ("GitHub finds 2 error(s) in CODEOWNERS; no owner for a, b, c", 5),
        ("Renovate waits 1 of 7 days: set minimumReleaseAge", 1),
    ],
)
def test_the_problems_of_a_detail_are_counted(detail, number):
    assert audit.problems_in(detail) == number


def test_the_rest_of_a_long_list_counts_what_it_names():
    items = [f"item {number}" for number in range(kanon_reader.MAX_LISTED)]
    before = kanon_reader.listing([*items, "no hook a, b", "no key"])
    after = kanon_reader.listing([*items, "no hook a, b, c, d", "no key"])
    assert audit.problems_in(before) == kanon_reader.MAX_LISTED + 3
    assert audit.problems_in(after) == kanon_reader.MAX_LISTED + 5


WORKFLOW = """\
on: push
permissions: {{}}
jobs:
  a:
    runs-on: ubuntu-26.04
    timeout-minutes: 5
    steps:
{steps}
"""


def workflow(*actions: str) -> str:
    return WORKFLOW.format(steps="\n".join(f"      - uses: {name}" for name in actions))


def test_a_known_failure_passes_until_it_gets_worse(capsys, make_repo):
    path = ".github/workflows/ci.yml"
    root = make_repo({path: workflow("actions/checkout@v7", "actions/cache@v6")})
    argv = (str(root), "--only", "SEC-01", "--fail-on", "must")
    assert run(capsys, *argv)[0] == 1

    code, out, err = run(capsys, *argv, "--write-baseline")
    assert (code, err) == (0, ".kanon.toml: a baseline of 1 rule(s)\n")
    assert "• known 1" in out
    assert "Do first" not in out

    # one problem less, or the same ones on other lines, is still known
    (root / path).write_text("# moved\n" + workflow("actions/checkout@v7"))
    assert run(capsys, *argv)[0] == 0

    three = workflow("actions/checkout@v7", "actions/cache@v6", "actions/labeler@v6")
    (root / path).write_text(three)
    code, out, _ = run(capsys, *argv)
    assert code == 1
    assert "more than the " in out
    assert "## Do first" in out


def test_a_solved_rule_is_named_and_leaves_the_baseline(capsys, make_repo):
    root = make_repo(
        {
            "README.md": "# demo\n",
            "LICENSE": "MIT License\n\nCopyright (c) 2026 Someone\n",
            ".kanon.toml": "[baseline]\nDOC-01 = 1\nCI-09 = 3\n",
        }
    )
    argv = (str(root), "--only", "DOC-01")
    assert "In the baseline, but solved: DOC-01" in run(capsys, *argv)[1]
    # a run on a part of the history does not say that a rule is solved
    assert "but solved" not in run(capsys, *argv, "--commits-since", "HEAD")[1]
    run(capsys, *argv, "--write-baseline")
    text = (root / ".kanon.toml").read_text()
    assert "DOC-01" not in text
    assert "CI-09 = 3" in text  # this run did not look at it


def test_a_rule_that_needs_github_keeps_its_number(make_repo):
    rule = next(rule for rule in audit.RULES if rule.rule_id == "GH-06")
    unread = [audit.Result(rule=rule, status="manual", detail="add --github")]
    assert audit.new_baseline(unread, {"GH-06": 2}) == {"GH-06": 2}
    read = [audit.Result(rule=rule, status="pass", detail="")]
    assert audit.new_baseline(read, {"GH-06": 2}) == {}


def test_the_baseline_leaves_the_rest_of_the_file(reader, tmp_path):
    before = """\
# mine
profile = "core"  # because

[baseline]
{note}DOC-03 = 2
CI-05 = 1

# why these do not apply
[skip]
GH-13 = "one maintainer"
"""
    path = tmp_path / ".kanon.toml"
    path.write_text(before.format(note=audit.BASELINE_NOTE))
    audit.write_baseline(tmp_path, "strict", {"DOC-07": 4})
    text = path.read_text()
    assert text.startswith('# mine\nprofile = "core"  # because\n')
    assert '# why these do not apply\n[skip]\nGH-13 = "one maintainer"\n' in text
    assert audit.read_config(text).baseline == {"DOC-07": 4}
    assert text.count("[baseline]") == 1
    # the same baseline again changes nothing, and an empty one leaves no table
    audit.write_baseline(tmp_path, "strict", {"DOC-07": 4})
    assert path.read_text() == text
    audit.write_baseline(tmp_path, "strict", {})
    assert "baseline" not in path.read_text()


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_only_the_numbers_of_the_baseline_change(reader, tmp_path, end):
    before = """\
exclude = ["a"]
[baseline] # accepted
# until spring
DOC-03 = 9 # the old pages
"CI-05"=1
SEC-01 = 2

# not ours: DOC-03 = 9
[skip]
GH-13 = "DOC-03 = 9"
# the end"""
    after = before.replace("DOC-03 = 9 #", "DOC-03 = 4 #").replace(
        "SEC-01 = 2\n", "SEC-01 = 2\nLAY-01 = 3\n"
    )
    after = after.replace('"CI-05"=1\n', "")
    path = tmp_path / ".kanon.toml"
    path.write_bytes(before.replace("\n", end).encode())
    new = {"DOC-03": 4, "SEC-01": 2, "LAY-01": 3}
    audit.write_baseline(tmp_path, "core", new)
    assert path.read_bytes().decode() == after.replace("\n", end)


@pytest.mark.parametrize(
    "before", ['profile = "core"', 'profile = "core"\n', "[baseline]"]
)
def test_a_file_without_a_last_line_break_gets_one(reader, tmp_path, before):
    path = tmp_path / ".kanon.toml"
    path.write_text(before)
    audit.write_baseline(tmp_path, "core", {"DOC-03": 4})
    text = path.read_text()
    assert text.startswith(f"{before.strip()}\n")
    assert text.endswith("\nDOC-03 = 4\n")
    assert audit.read_config(text).baseline == {"DOC-03": 4}


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("baseline = { DOC-03 = 2 }\n", id="a table in a line"),
        pytest.param('["baseline"]\nDOC-03 = 2\n', id="a quoted name"),
        pytest.param("baseline.DOC-03 = 2\n", id="a dotted key"),
        pytest.param("[baseline]\nDOC-03 = 2\n[baseline]\n", id="two tables"),
        pytest.param("[baseline]\nDOC-03 = 2\nDOC-03 = 2\n", id="a key twice"),
        pytest.param("[baseline]\nDOC-03 = 0x2\n", id="another way to write 2"),
        pytest.param("\ufeff[baseline]\nDOC-03 = 2\n", id="a byte order mark"),
        pytest.param(
            '[skip]\nDOC-04 = """\n[baseline]\n"""\n', id="a text of several lines"
        ),
    ],
)
def test_what_is_no_plain_table_is_not_written(reader, tmp_path, text):
    path = tmp_path / ".kanon.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=r"."):
        audit.write_baseline(tmp_path, "core", {"DOC-03": 4})
    assert path.read_text(encoding="utf-8") == text


def test_the_first_baseline_keeps_the_profile_of_the_run(tmp_path):
    audit.write_baseline(tmp_path, "strict", {"DOC-07": 4})
    config = audit.read_config((tmp_path / ".kanon.toml").read_text())
    assert config == audit.Config(profile="strict", baseline={"DOC-07": 4})


def test_a_baseline_it_cannot_replace_is_left_alone(capsys, make_repo):
    text = "baseline = { DOC-03 = 2 }\n"
    root = make_repo({".kanon.toml": text, "README.md": "# demo\n"})
    code, _, err = run(capsys, str(root), "--write-baseline")
    assert code == 2
    assert err.startswith("error: .kanon.toml: ")
    assert (root / ".kanon.toml").read_text() == text


def test_a_symbolic_link_is_not_written(capsys, make_repo, tmp_path):
    other = tmp_path / "other.toml"
    other.write_text('profile = "core"\n')
    root = make_repo({"README.md": "# demo\n"})
    (root / ".kanon.toml").symlink_to(other)
    code, _, err = run(capsys, str(root), "--write-baseline")
    assert code == 2
    assert "symbolic link" in err
    assert other.read_text() == 'profile = "core"\n'
