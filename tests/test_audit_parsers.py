"""The small parsers audit.py carries: YAML, TOML, Markdown, Makefile, changelog, commits."""

from __future__ import annotations

import importlib.util
import sys
import textwrap

import pytest

import audit
import kanon_reader


def dedent(text: str) -> str:
    return textwrap.dedent(text).lstrip("\n")


# --------------------------------------------------------------------------- YAML


def test_yaml_reads_a_workflow_with_on_as_a_key_not_a_boolean():
    text = dedent("""
        name: CI
        on:
          push:
            branches: [main]
          pull_request:
        permissions: {}
        jobs:
          test:
            runs-on: ubuntu-latest
            steps:
              - uses: actions/checkout@v5
                with:
                  persist-credentials: false
              - run: make test
    """)
    assert kanon_reader.YamlReader(text).document() == {
        "name": "CI",
        "on": {"push": {"branches": ["main"]}, "pull_request": None},
        "permissions": {},
        "jobs": {
            "test": {
                "runs-on": "ubuntu-latest",
                "steps": [
                    {
                        "uses": "actions/checkout@v5",
                        "with": {"persist-credentials": False},
                    },
                    {"run": "make test"},
                ],
            }
        },
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a: true", {"a": True}),
        ("a: False", {"a": False}),
        ("a: null", {"a": None}),
        ("a: ~", {"a": None}),
        ("a:", {"a": None}),
        ("a: 42", {"a": 42}),
        ("a: -7", {"a": -7}),
        ("a: 3.12", {"a": "3.12"}),
        ('a: "x # not a comment"', {"a": "x # not a comment"}),
        ("a: x # a comment", {"a": "x"}),
        ("a: x#y", {"a": "x#y"}),
        ('a: "tab\\tthere"', {"a": "tab\tthere"}),
        ("a: 'it''s'", {"a": "it's"}),
        ('a: "\\q"', {"a": "\\q"}),
        ('"quoted key": 1', {"quoted key": 1}),
        ("a: [1, 'two', \"three\", four]", {"a": [1, "two", "three", "four"]}),
        ("a: {b: 1, c: [x, y]}", {"a": {"b": 1, "c": ["x", "y"]}}),
        ("a: []", {"a": []}),
        ("a: [x, {b: c}]", {"a": ["x", {"b": "c"}]}),
    ],
)
def test_yaml_scalars_and_flow_collections(text, expected):
    assert kanon_reader.YamlReader(text).document() == expected


def test_yaml_flow_collection_over_several_lines():
    text = dedent("""
        branches: [
          main,  # the default
          "release/*",
        ]
        next: 1
    """)
    assert kanon_reader.YamlReader(text).document() == {
        "branches": ["main", "release/*"],
        "next": 1,
    }


def test_yaml_block_scalars_keep_their_lines_without_the_indent():
    text = dedent("""
        run: |
          echo one

            indented
          echo two
        folded: >
          a
          b
        after: x
    """)
    assert kanon_reader.YamlReader(text).document() == {
        "run": "echo one\n\n  indented\necho two",
        "folded": "a\nb",
        "after": "x",
    }


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("a:\n  [\n    b,\n    c,  # one\n  ]\nz: 1", ["b", "c"]),
        ("a:\n  { b: 1,\n    c: 2 }\nz: 1", {"b": 1, "c": 2}),
        ('a:\n  "b"\nz: 1', "b"),
        ('a: "b\n  c # d"  # e\nz: 1', "b c # d"),
        ("a: 'it''s\n  long'\nz: 1", "it's long"),
        ("a:\n  -Db=c\n  -Dd=e\nz: 1", "-Db=c -Dd=e"),
        ('a: "say \\"b"\nz: 1', 'say "b'),
        ("a: [don't, 'b # c', \"d]\"]\nz: 1", ["don't", "b # c", "d]"]),
    ],
)
def test_yaml_values_that_start_or_end_on_another_line(text, value):
    """Prettier writes a long list so: the reader once stopped there and lost the rest."""
    assert kanon_reader.YamlReader(text).document() == {"a": value, "z": 1}


def test_yaml_anchors_and_aliases_are_written_out():
    """As GitHub reads them: on a value, on an item, on a whole job, and used more than once."""
    text = dedent("""
        env: &env  # the first use
          A: 1
        jobs:
          a: &job
            env: *env
            steps: &steps
              - &checkout
                uses: actions/checkout@v5
              - run: make test
          b: *job
          c:
            steps: *steps
          d:
            steps:
              - *checkout
              - run: &command make lint
              - run: *command  # again
    """)
    steps = [{"uses": "actions/checkout@v5"}, {"run": "make test"}]
    job = {"env": {"A": 1}, "steps": steps}
    lint = {"run": "make lint"}
    assert kanon_reader.YamlReader(text).document() == {
        "env": {"A": 1},
        "jobs": {
            "a": job,
            "b": job,
            "c": {"steps": steps},
            "d": {"steps": [steps[0], lint, lint]},
        },
    }


def test_yaml_merge_key_gives_way_to_the_keys_of_the_mapping():
    text = "base: &base\n  a: 1\n  b: 1\nnext:\n  b: 2\n  <<: *base\n"
    assert kanon_reader.YamlReader(text).document() == {
        "base": {"a": 1, "b": 1},
        "next": {"a": 1, "b": 2},
    }


@pytest.mark.parametrize("text", ["a: *nobody\n", "a: *.md\n", "a: &a\n  b: *a\n"])
def test_yaml_alias_of_nothing_comes_back_as_text(text):
    assert "*" in str(kanon_reader.YamlReader(text).document())


def test_yaml_plain_scalar_goes_on_over_the_next_lines():
    text = dedent("""
        if: github.event_name == 'push' &&
          github.ref == 'refs/heads/main'
        then: done
    """)
    assert kanon_reader.YamlReader(text).document() == {
        "if": "github.event_name == 'push' && github.ref == 'refs/heads/main'",
        "then": "done",
    }


def test_yaml_sequence_at_the_indent_of_its_key_and_nested_sequences():
    text = dedent("""
        needs:
        - lint
        - test
        matrix:
          - - a
            - b
          - c
    """)
    assert kanon_reader.YamlReader(text).document() == {
        "needs": ["lint", "test"],
        "matrix": [["a", "b"], "c"],
    }


def test_yaml_skips_comments_and_document_markers():
    text = "---\n# a comment\n\na: 1 # one\n...\n"
    assert kanon_reader.YamlReader(text).document() == {"a": 1}


@pytest.mark.parametrize("text", ["", "# only a comment\n", "---\n"])
def test_yaml_empty_document_is_none(text):
    assert kanon_reader.YamlReader(text).document() is None


def test_yaml_a_lone_scalar_document():
    assert kanon_reader.YamlReader("just text").document() == "just text"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"a": 1, 2: "b"}, {"a": 1, "2": "b"}),
        ([1], {}),
        (None, {}),
    ],
)
def test_as_dict_keys_become_text_and_anything_else_empty(value, expected):
    assert kanon_reader.as_dict(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, []), ("one", ["one"]), ([1, 2], [1, 2])],
)
def test_as_list_turns_a_scalar_into_a_list_of_one(value, expected):
    assert kanon_reader.as_list(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, ""), (True, "true"), (False, "false"), (7, "7"), ("x", "x")],
)
def test_text_of_writes_booleans_as_yaml_does(value, expected):
    assert kanon_reader.text_of(value) == expected


def test_dig_reaches_deep_values_and_gives_none_on_the_way_out():
    data = {"tool": {"ruff": {"lint": {"select": ["E"]}}}}
    assert kanon_reader.dig(data, "tool", "ruff", "lint", "select") == ["E"]
    assert kanon_reader.dig(data, "tool", "mypy", "strict") is None
    assert kanon_reader.dig("text", "a") is None


# --------------------------------------------------------------------------- TOML

PYPROJECT = dedent("""
    # a comment
    [project]
    name = "demo"  # the name
    version = '1.2.0'
    requires-python = ">=3.10"
    classifiers = [
        "Programming Language :: Python :: 3.10",  # oldest
        "Programming Language :: Python :: 3.13",
    ]

    [project.scripts]
    demo = "demo.cli:main"

    [tool.ruff.lint]
    select = ["E", "F", "PGH"]

    [tool.pytest.ini_options]
    addopts = ["--strict-config", "--strict-markers"]
    filterwarnings = ["error"]

    [tool.coverage.run]
    branch = true
    fail_under = 90
    note = "a # in text"
""")

PYPROJECT_DATA = {
    "project": {
        "name": "demo",
        "version": "1.2.0",
        "requires-python": ">=3.10",
        "classifiers": [
            "Programming Language :: Python :: 3.10",
            "Programming Language :: Python :: 3.13",
        ],
        "scripts": {"demo": "demo.cli:main"},
    },
    "tool": {
        "ruff": {"lint": {"select": ["E", "F", "PGH"]}},
        "pytest": {
            "ini_options": {
                "addopts": ["--strict-config", "--strict-markers"],
                "filterwarnings": ["error"],
            }
        },
        "coverage": {"run": {"branch": True, "fail_under": 90, "note": "a # in text"}},
    },
}


def without_tomllib(monkeypatch):
    """Make the scripts take the path of Python 3.9 and 3.10, which lack tomllib."""
    real = importlib.util.find_spec

    def find_spec(name, package=None):
        return None if name == "tomllib" else real(name, package)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)


def test_parse_toml_reads_what_the_checks_need():
    assert kanon_reader.parse_toml(PYPROJECT) == PYPROJECT_DATA


def test_toml_fallback_reads_the_same_as_tomllib():
    assert kanon_reader.toml_fallback(PYPROJECT) == PYPROJECT_DATA


def test_parse_toml_uses_the_fallback_without_tomllib(monkeypatch):
    without_tomllib(monkeypatch)
    assert kanon_reader.parse_toml(PYPROJECT) == PYPROJECT_DATA


def test_toml_fallback_dotted_keys_and_arrays_of_tables():
    text = dedent("""
        tool.uv.package = false
        [[tool.mypy.overrides]]
        module = "x"
        ["quoted"]
        "a.b" = 1
    """)
    assert kanon_reader.toml_fallback(text) == {
        "tool": {"uv": {"package": False}},
        "quoted": {"a": {"b": 1}},
    }


def test_parse_toml_of_nothing_is_empty():
    assert kanon_reader.parse_toml("") == {}


@pytest.mark.skipif(sys.version_info < (3, 11), reason="tomllib from Python 3.11")
def test_parse_toml_raises_value_error_on_invalid_toml():
    with pytest.raises(ValueError, match="line 1"):
        kanon_reader.parse_toml("[project\nname = 1\n")


def test_toml_fallback_reads_what_it_can_of_invalid_toml(monkeypatch):
    without_tomllib(monkeypatch)
    assert kanon_reader.parse_toml("[project\nname = 1\n") == {"name": 1}


@pytest.mark.skipif(sys.version_info < (3, 11), reason="tomllib from Python 3.11")
def test_load_toml_gives_nothing_for_invalid_toml():
    assert kanon_reader.load_toml("[project\nname = 1\n") == {}


# --------------------------------------------------------------------------- Markdown

DOCUMENT = dedent("""
    # Title

    <!-- ## Hidden heading -->

    Setext title
    ============

    Second level
    ------------

    ```sh
    # not a heading
    make lint
    ```

    ## What's _new_? [Link](https://example.com) <code>x</code>

    ## Repeat
    ## Repeat
    ## Repeat

    - a list item
    ---

    <a id="Custom-Anchor"></a>
""")


def test_headings_atx_and_setext_outside_code_and_comments():
    assert [(level, text) for _, level, text in kanon_reader.headings(DOCUMENT)] == [
        (1, "Title"),
        (1, "Setext title"),
        (2, "Second level"),
        (2, "What's _new_? [Link](https://example.com) <code>x</code>"),
        (2, "Repeat"),
        (2, "Repeat"),
        (2, "Repeat"),
    ]


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("Quick start", "quick-start"),
        ("What's _new_? [Link](https://x) <b>x</b>", "whats-new-link-x"),
        ("snake_case_name", "snake_case_name"),
        ("CI/CD: 2 jobs", "cicd-2-jobs"),
        ("Émigré café", "émigré-café"),
        ("✨ Features", "-features"),
    ],
)
def test_slugify_gives_the_anchor_github_gives(heading, anchor):
    assert kanon_reader.slugify(heading) == anchor


def test_anchors_number_repeated_headings_and_read_html_ids():
    found = kanon_reader.anchors(DOCUMENT)
    assert {"repeat", "repeat-1", "repeat-2", "custom-anchor", "title"} <= found
    assert "hidden-heading" not in found


def test_links_outside_code_with_their_line():
    text = dedent("""
        See [the guide](docs/guide.md#setup "Title") and ![logo](img/logo.png).
        `[not a link](nowhere.md)` and <a href="page.html">page</a>
        [ref]: <docs/ref.md>
        ```
        [in a fence](fence.md)
        ```
        [nested [brackets]](nested.md)
    """)
    assert list(kanon_reader.links(text)) == [
        (1, "docs/guide.md#setup"),
        (1, "img/logo.png"),
        (2, "page.html"),
        (3, "docs/ref.md"),
        (7, "nested.md"),
    ]


def test_code_texts_are_the_spans_and_the_fenced_blocks():
    text = "Run `make lint` or ``make `x` test``.\n\n~~~\nmake check\n~~~\n"
    assert kanon_reader.code_texts(text) == ["make lint", "make `x` test", "make check"]


# --------------------------------------------------------------------------- Makefile

MAKEFILE = dedent("""
    # comment: not a target
    UV := uv
    PRECOMMIT ?= $(UV) run pre-commit
    PRECOMMIT ?= echo
    FLAGS = --a
    FLAGS += --b
    override LATE = ${FLAGS} --c
    export SHELL := bash

    .PHONY: setup lint \\
    \tcheck
    .DEFAULT_GOAL := help

    setup: ## Install the hooks
    \t$(PRECOMMIT) install $(LATE) $(UNKNOWN)

    lint check: setup ## Two targets in one rule
    \t$(UV) run pre-commit run --all-files

    test: TARGET_VAR = 1
    .hidden:
    \techo hidden
""")


def test_parse_makefile_targets_descriptions_and_default():
    makefile = kanon_reader.parse_makefile(MAKEFILE)
    assert sorted(makefile.targets) == ["check", "lint", "setup"]
    assert makefile.phony == {"setup", "lint", "check"}
    assert makefile.default == "help"
    assert makefile.targets["setup"].description == "Install the hooks"
    assert makefile.targets["check"].prerequisites == ["setup"]
    assert makefile.targets["lint"].description == "Two targets in one rule"


def test_parse_makefile_variables_conditional_and_appended():
    variables = kanon_reader.parse_makefile(MAKEFILE).variables
    assert variables["PRECOMMIT"] == "$(UV) run pre-commit"  # ?= does not override
    assert variables["FLAGS"] == "--a --b"  # += appends
    assert variables["LATE"] == "${FLAGS} --c"
    assert variables["SHELL"] == "bash"
    assert "TARGET_VAR" not in variables


def test_parse_makefile_expands_the_variables_of_the_recipes():
    makefile = kanon_reader.parse_makefile(MAKEFILE)
    assert makefile.targets["setup"].recipe == [
        "uv run pre-commit install --a --b --c $(UNKNOWN)"
    ]
    assert makefile.targets["lint"].recipe == ["uv run pre-commit run --all-files"]


def test_parse_makefile_first_target_is_the_default_without_default_goal():
    makefile = kanon_reader.parse_makefile("build:\n\techo\nhelp:\n\techo\n")
    assert makefile.default == "build"


@pytest.mark.parametrize(
    ("text", "variables", "expected"),
    [
        ("$(A) and ${A}", {"A": "x"}, "x and x"),
        ("$(A)", {"A": "$(B)", "B": "$(C)", "C": "deep"}, "deep"),
        ("$(MISSING)", {}, "$(MISSING)"),
        ("$(A)", {"A": "$(A)"}, "$(A)"),
    ],
)
def test_expand_make(text, variables, expected):
    assert kanon_reader.expand_make(text, variables) == expected


@pytest.mark.parametrize(
    ("text", "calls"),
    [
        ("make lint test", ["lint", "test"]),
        ("uv sync && make check", ["check"]),
        ("$(MAKE) build", ["build"]),
        ("VERSION=1.0.0 make release-check", ["release-check"]),
        ("$ make help", ["help"]),
        ("make -C docs html", []),
        ("make lint # and make nothing", ["lint"]),
        ("the files that make the schema", []),
        ("(cd x; make test) | tee log", ["test"]),
        ("gmake check\nmake build", ["check", "build"]),
    ],
)
def test_make_calls_counts_make_only_where_a_command_starts(text, calls):
    assert kanon_reader.make_calls(text) == calls


# --------------------------------------------------------------------------- workflows


@pytest.mark.parametrize(
    ("on", "expected"),
    [
        ("push", {"push": None}),
        (["push", "pull_request"], {"push": None, "pull_request": None}),
        ({"push": {"tags": ["v*"]}}, {"push": {"tags": ["v*"]}}),
        (None, {}),
    ],
)
def test_triggers_of_every_form_of_on(on, expected):
    assert kanon_reader.triggers({"on": on}) == expected


@pytest.mark.parametrize(
    ("permissions", "expected"),
    [
        ("write-all", dict.fromkeys(kanon_reader.WRITE_SCOPES, "write")),
        ("read-all", dict.fromkeys(kanon_reader.WRITE_SCOPES, "read")),
        ({"contents": "write"}, {"contents": "write"}),
        (None, {}),
    ],
)
def test_permissions_of(permissions, expected):
    assert kanon_reader.permissions_of({"permissions": permissions}) == expected


def test_concurrency_of_text_and_mapping():
    assert audit.concurrency_of({"concurrency": "ci"}) == ("ci", None)
    assert audit.concurrency_of(
        {"concurrency": {"group": "g", "cancel-in-progress": True}}
    ) == ("g", True)
    assert audit.concurrency_of({}) == ("", None)


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        ({"a": 1}, {"a": 1, "extra": 2}, False),
        ({"a": 1}, {"a": 2}, True),
        ({"a": 1}, [1], True),
        (
            [{"type": "x"}, {"type": "y"}],
            [{"type": "y", "id": 1}, {"type": "x"}],
            False,
        ),
        ([1, 2], [1], True),
        ([1], "1", True),
        ("x", "x", False),
    ],
)
def test_differs_ignores_extra_keys_and_the_order_of_lists(expected, actual, result):
    assert kanon_reader.differs(expected, actual) is result


def test_listing_names_a_few_and_counts_the_rest():
    items = [f"f{number}" for number in range(9)]
    assert kanon_reader.listing(items) == "f0; f1; f2; f3; f4; f5; and 3 more"
    assert kanon_reader.listing(["a", "b"]) == "a; b"


def test_cell_escapes_pipes_and_joins_lines():
    assert audit.cell("a|b\nc") == "a\\|b c"


# --------------------------------------------------------------------------- changelog

CHANGELOG = dedent("""
    # Changelog

    ## [Unreleased]

    ## [1.10.0] - 2026-03-01

    ### Added

    - Ten.

    ## [1.9.0] - 2026-02-01

    ### Fixed

    - Nine.

    [Unreleased]: https://github.com/o/r/compare/v1.10.0...HEAD
    [1.10.0]: https://github.com/o/r/compare/v1.9.0...v1.10.0
    [1.9.0]: https://github.com/o/r/releases/tag/v1.9.0
""")


def test_changelog_sections_cut_the_links_off_the_last_body():
    sections = kanon_reader.changelog_sections(CHANGELOG)
    assert [(version, date) for version, date, _ in sections] == [
        ("Unreleased", None),
        ("1.10.0", "2026-03-01"),
        ("1.9.0", "2026-02-01"),
    ]
    assert "[Unreleased]:" not in sections[-1][2]


def test_changelog_problems_of_a_good_changelog():
    assert kanon_reader.changelog_problems(CHANGELOG) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("## [Unreleased]\n", "", "the first section is not '## [Unreleased]'"),
        ("## [1.9.0] - 2026-02-01", "## 1.9.0", "'## 1.9.0' is not a section heading"),
        (
            "[1.9.0] - 2026-02-01",
            "[1.9] - 2026-02-01",
            "[1.9] is not a semantic version",
        ),
        ("2026-02-01", "2026-02-30", "[1.9.0] has no valid date"),
        ("- Nine.", "Nine.", "[1.9.0] has no entry"),
        ("## [1.10.0]", "## [1.8.0]", "not listed from the newest to the oldest"),
        ("[1.9.0]: https", "[x]: https", "[1.9.0] has no link at the bottom"),
        ("### Fixed", "### Misc", "[1.9.0] unknown category '### Misc'"),
    ],
)
def test_changelog_problems_of_a_broken_changelog(old, new, problem):
    issues = kanon_reader.changelog_problems(CHANGELOG.replace(old, new))
    assert any(problem in issue for issue in issues), issues


def test_semver_key_sorts_versions_as_numbers():
    assert kanon_reader.semver_key("1.10.0-rc.1") == (1, 10, 0)
    assert sorted(["1.10.0", "1.9.0"], key=kanon_reader.semver_key) == [
        "1.9.0",
        "1.10.0",
    ]


@pytest.mark.parametrize(
    ("text", "result"), [("2026-02-28", True), ("2026-02-30", False), ("soon", False)]
)
def test_is_a_date(text, result):
    assert kanon_reader.is_a_date(text) is result


# --------------------------------------------------------------------------- commits


@pytest.mark.parametrize(
    "message",
    [
        "✨ feat(cli): add a command",
        "fix: a bug\n\nThe body.",
        "♻️ refactor!: rename",
        ":sparkles: feat: a gitmoji code",
        "Merge pull request #3 from o/feat/x",
        'Revert "feat: x"',
        "fixup! feat: x",
        "# a comment line\nfeat: after the comment",
    ],
)
def test_commit_error_accepts_the_convention(message):
    assert audit.commit_error(message) is None


@pytest.mark.parametrize(
    ("message", "error"),
    [
        ("", "empty"),
        ("update things", "is not <type>(<scope>): <summary>"),
        ("feat: " + "x" * 100, "a subject of 106 characters"),
        ("feat: x\nbody", "no empty second line"),
    ],
)
def test_commit_error_says_why(message, error):
    assert error in (audit.commit_error(message) or "")


@pytest.mark.parametrize(
    "message",
    [
        "✨ feat: x",
        "✨💥 feat!: x",
        "♻️ refactor: with the variation selector",
        "🚀 chore(release): 1.0.0",
        "🔧 chore: x",
        ":sparkles: feat: a code, not checked",
        "not conventional",
        "Merge branch 'x'",
        "",
    ],
)
def test_emoji_error_accepts_the_emoji_of_the_type(message):
    assert audit.emoji_error(message) is None


@pytest.mark.parametrize(
    ("message", "error"),
    [
        ("feat: x", "should start with ✨"),
        ("🐛 feat: x", "should start with ✨"),
        ("🔧 chore(release): 1.0.0", "should start with 🚀"),
        ("✨ feat!: x", "is breaking and lacks 💥"),
    ],
)
def test_emoji_error_says_which_emoji_the_type_wants(message, error):
    assert error in (audit.emoji_error(message) or "")
