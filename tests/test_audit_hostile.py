"""Odd and hostile repositories: the audit ends soon, does not crash, and says what it could not read.

The audit runs on the code of strangers. Each input here once held it for minutes, filled the
memory or ended it with a traceback. It runs as its own process, so that a new one of its kind
fails a test and does not stop the suite.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import types

import pytest

import audit
import kanon_reader

SECONDS = 20  # each takes less than one; a busy machine of CI needs room
LARGEST = 60_000  # characters of a report
PACKAGE = {
    "tests/test_a.py": "def test_a():\n    pass\n",
    "pyproject.toml": '[build-system]\n[project]\nname = "x"\nrequires-python = ">=3.9"\n',
}
DEEP = "[" * 1000


def ci(*lines: str) -> dict[str, str]:
    script = "".join(f"          {line}\n" for line in lines)
    head = "on: push\njobs:\n  a:\n    steps:\n      - run: |\n"
    return {".github/workflows/ci.yml": head + script}


HOSTILE = {
    "a pair in a list": {"lefthook.yml": "pre-commit:\n  jobs: [a: b]\n"},
    "wrong brackets": {
        ".github/workflows/ci.yml": "on: push\nx: [}]\ny: {]}\nz: [:]\njobs: {}\n"
    },
    "a list that never ends": {
        ".github/workflows/ci.yml": "on: [\n" + "  a,\n" * 40_000,
        "pyproject.toml": "x = [\n" + '"a",\n' * 40_000,
    },
    "a line of spaces": ci("turbo" + " " * 20_000 + "!"),
    "a very long line": PACKAGE | ci("pytest " + "A" * 500_000),
    "a file of empty lines": PACKAGE | ci("tox") | {"tox.ini": "\n" * 60_000},
    "a range without end": (
        PACKAGE | ci("tox") | {"tox.ini": "[tox]\nenv_list = py3.{9-8000000000}\n"}
    ),
    "more commands than re remembers": (
        PACKAGE
        | {"Makefile": "".join(f"t{i}:\n\techo {i}\n" for i in range(700))}
        | ci(*(f"command {i}" for i in range(1500)))
    ),
    "aliases of aliases": {
        ".github/workflows/ci.yml": "a0: &a0\n  - x\n"
        + "".join(
            f"a{i}: &a{i}\n{f'  - *a{i - 1}{chr(10)}' * 9}" for i in range(1, 40)
        ),
    },
    "deep YAML": {
        "lefthook.yml": f"pre-commit: {DEEP}\n",
        ".github/workflows/ci.yml": "".join(" " * i + "a:\n" for i in range(3000)),
    },
    "deep TOML": dict.fromkeys(
        ("pyproject.toml", "ruff.toml"), f"x = {DEEP}{']' * 1000}\n"
    ),
    "deep JSON": (
        ci("turbo run test")
        | dict.fromkeys(
            ("package.json", "packages/a/package.json", ".simple-git-hooks.json"), DEEP
        )
    ),
    "folders in any place": {
        "a/" * 60 + "AGENTS.md": "x\n",
        "CODEOWNERS": "**/a/" * 200 + "x @owner\n",
    },
    "a workspace of stars": (
        {
            "package.json": json.dumps(
                {
                    "name": "A" * 300_000,
                    "workspaces": [
                        "{a,b}" * 60,
                        *["/".join(["**", "*a*a*a*a*a*a*b"] * 40)] * 400,
                        *[f"**/{'*/' * depth}**/a?a" for depth in range(8)],
                    ],
                }
            ),
            "pyproject.toml": "[tool.uv.workspace]\nmembers = [\n"
            + '"**/a*a*a*a*b/**",\n' * 5000
            + "]\n",
        }
        | {
            f"a{number}/{'aaa/' * 5}{manifest}": text
            for number in range(150)
            for manifest, text in (
                ("package.json", "{}"),
                ("pyproject.toml", "[tool.x]\n"),
            )
        }
    ),
    "half a character": {
        ".github/workflows/ci.yml": 'on: push\njobs:\n  "a \\ud800":\n    steps:\n      - uses: x/y@main\n'
    },
}


@pytest.mark.parametrize("name", HOSTILE)
def test_the_audit_ends_soon_and_without_a_traceback(make_repo, name):
    root = make_repo(HOSTILE[name])
    result = subprocess.run(
        [sys.executable, "-I", audit.__file__, str(root), "--json"],
        capture_output=True,
        encoding="utf-8",
        timeout=SECONDS,
        check=False,
    )
    assert (result.returncode, result.stderr) == (0, "")
    assert len(result.stdout) < LARGEST
    assert json.loads(result.stdout)["results"]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("x: [a: b, c]", [{"a": "b"}, "c"]),
        ("x: [a: [1, 2]]", [{"a": [1, 2]}]),
        ("x: {a: b, c}", {"a": "b", "c": None}),
        ("x: [a, }, b]", ["a", "b"]),
        ("x: [\n  a,  # one\n  'b]',\n  c\n]", ["a", "b]", "c"]),
    ],
)
def test_a_flow_collection_is_read_to_its_end(text, value):
    assert kanon_reader.YamlReader(text).document() == {"x": value}


def test_a_file_that_is_too_deep_is_named(make_repo, capsys):
    root = make_repo({".github/workflows/ci.yml": f"on: {DEEP}\n"})
    assert audit.main([str(root)]) == 0
    assert (
        "- `.github/workflows/ci.yml` is nested too deep to read"
        in capsys.readouterr().out
    )


def test_a_file_that_grows_without_end_is_named(make_repo, capsys):
    root = make_repo(HOSTILE["aliases of aliases"])
    assert audit.main([str(root)]) == 0
    assert "- `.github/workflows/ci.yml` is too long to read" in capsys.readouterr().out


def test_a_file_read_in_part_is_named(make_repo, capsys):
    """What comes after is not judged: silence would look like a pass."""
    root = make_repo({".github/workflows/ci.yml": "on: push\n!odd\njobs: {}\n"})
    assert audit.main([str(root)]) == 0
    assert (
        "- `.github/workflows/ci.yml` is not read after line 1"
        in capsys.readouterr().out
    )


def test_a_terminal_without_a_character_gets_its_number(make_repo):
    result = subprocess.run(
        [sys.executable, "-X", "utf8=0", audit.__file__, str(make_repo({}))],
        capture_output=True,
        env={"PYTHONIOENCODING": "ascii", "PATH": "/usr/bin:/bin"},
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert b"\\u2717 fail" in result.stdout


HOSTILE_KEY = '"x\\n::warning::taken\\r\\u2028::error::y" = 1\n'
ONE_LINE = (
    "error: .kanon.toml: unknown key x ::warning::taken ::error::y: "
    "it holds profile, exclude, skip and baseline\n"
)
# tomllib reads the escapes of a key; the reader for Python 3.9 and 3.10 leaves such a line out
NEEDS_TOMLLIB = pytest.mark.skipif(
    sys.version_info < (3, 11), reason="the key is read with tomllib only"
)


@NEEDS_TOMLLIB
def test_an_error_is_one_line_whatever_a_file_says(make_repo, capsys):
    """A line of its own in the log of CI is a command to the runner when it starts with `::`."""
    assert audit.main([str(make_repo({".kanon.toml": HOSTILE_KEY}))]) == 2
    assert capsys.readouterr() == ("", ONE_LINE)


def test_an_error_is_one_line_on_every_python(make_repo, capsys, monkeypatch):
    """The same with the key as tomllib gives it, where there is no tomllib."""
    key = "x\n::warning::taken\r\u2028::error::y"
    monkeypatch.setattr(audit, "parse_toml", lambda _: {key: 1})
    assert audit.main([str(make_repo({".kanon.toml": HOSTILE_KEY}))]) == 2
    assert capsys.readouterr() == ("", ONE_LINE)


def test_a_program_is_never_taken_from_the_current_folder(tmp_path, monkeypatch):
    """PATH with an empty entry names the current folder: the git of a repository would run."""
    planted = tmp_path / "git"
    planted.write_text("#!/bin/sh\necho taken\n", encoding="utf-8")
    planted.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", os.environ["PATH"]]))
    found = kanon_reader.tool("git")
    assert found is not None
    assert Path(found).is_absolute()
    assert Path(found).parent != tmp_path
    assert kanon_reader.tool("no-such-program") is None
    assert kanon_reader.git_output(tmp_path, "--version") != "taken\n"


def test_on_windows_a_program_is_never_taken_from_the_current_folder(
    tmp_path, monkeypatch
):
    """Windows looks in the current folder before PATH: a git.bat of a pull request would run."""
    real = tmp_path / "bin" / "git.exe"
    planted = tmp_path / "repo" / "git.bat"
    for path in (real, planted):
        path.parent.mkdir()
        path.write_text("", encoding="utf-8")
        path.chmod(0o755)
    monkeypatch.chdir(planted.parent)
    windows = types.SimpleNamespace(
        name="nt", get_exec_path=lambda: ["", ".", str(real.parent)]
    )
    monkeypatch.setattr(kanon_reader, "os", windows)
    assert kanon_reader.tool("git") == str(real)
    assert kanon_reader.tool("gh") is None
