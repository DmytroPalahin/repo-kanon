"""pin_actions.py, with `git ls-remote` answered from a table: no network."""

from __future__ import annotations

import subprocess
import sys

import pytest

import pin_actions


def sha(number: int) -> str:
    """A commit hash that is easy to tell apart."""
    return f"{number:040x}"


# what `git ls-remote --tags https://github.com/<repository>` prints
LS_REMOTE = {
    "actions/checkout": [
        (sha(1), "v4.0.0"),
        (sha(2), "v4.1.0"),
        (sha(3), "v4.1.7"),
        (sha(3), "v4"),
        (sha(4), "v5.0.0"),
        (sha(4), "v5"),
        (sha(90), "v3.6.0"),
        (sha(5), "v3.6.0^{}"),
        (sha(6), "latest"),
    ],
    "github/codeql-action": [(sha(7), "v3.29.0"), (sha(7), "v3")],
    "owner/only-major": [(sha(8), "v2")],
}


class Completed:
    """What subprocess.run gives back."""

    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@pytest.fixture
def github(monkeypatch):
    """github.com answering `git ls-remote` from LS_REMOTE; the calls are recorded."""
    calls = []

    def run(args, **options):
        calls.append((args, options))
        repository = args[-1].removeprefix("https://github.com/")
        if repository not in LS_REMOTE:
            return Completed(
                128,
                "",
                f"remote: Not Found\nfatal: repository '{args[-1]}/' not found\n",
            )
        lines = "".join(
            f"{commit}\trefs/tags/{name}\n" for commit, name in LS_REMOTE[repository]
        )
        return Completed(0, lines)

    monkeypatch.setattr(subprocess, "run", run)
    return calls


@pytest.fixture
def tags(github):
    return pin_actions.Tags()


@pytest.fixture
def report():
    return pin_actions.Report(pinned=[], loose=[], notes=[], errors=[])


# --------------------------------------------------------------------------- helpers


def test_numbers_sort_tags_as_versions():
    assert pin_actions.numbers("v10.4.2") == (10, 4, 2)
    assert max(["v9.9.9", "v10.0.0", "v1.10.0"], key=pin_actions.numbers) == "v10.0.0"


@pytest.mark.parametrize(
    ("tag", "ref", "fits"),
    [
        ("v4.1.7", "v4", True),
        ("v4.1.7", "v4.1", True),
        ("v4.1.7", "v4.2", False),
        ("v5.0.0", "v4", False),
        ("v4.1.7", "4", True),
    ],
)
def test_fits_compares_the_major_and_the_minor(tag, ref, fits):
    wanted = pin_actions.VERSION.match(ref)
    assert wanted
    assert pin_actions.fits(tag=tag, wanted=wanted) is fits


@pytest.mark.parametrize(
    ("comment", "expected"),
    [
        (None, "# v4.1.7"),
        ("", "# v4.1.7"),
        ("v4", "# v4.1.7"),
        ("v4.1.0 the checkout", "# v4.1.7 the checkout"),
        ("keep the token out", "# v4.1.7 keep the token out"),
    ],
)
def test_comment_with_replaces_the_version_and_keeps_the_rest(comment, expected):
    assert pin_actions.comment_with("v4.1.7", comment) == expected


# --------------------------------------------------------------------------- Tags


def test_tags_of_reads_ls_remote_without_a_prompt(tags, github):
    found = tags.of("actions/checkout")
    assert found["v4.1.7"] == sha(3)
    assert found["latest"] == sha(6)
    [(args, options)] = github
    assert args[1:] == ["ls-remote", "--tags", "https://github.com/actions/checkout"]
    assert options["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert options["timeout"] == pin_actions.TIMEOUT


def test_an_annotated_tag_gives_its_commit(tags):
    assert tags.of("actions/checkout")["v3.6.0"] == sha(5)


def test_tags_are_read_once_per_repository(tags, github):
    tags.of("actions/checkout")
    tags.of("actions/checkout")
    assert len(github) == 1


def test_tags_of_an_unknown_repository(tags):
    with pytest.raises(
        pin_actions.PinError,
        match=r"cannot read the tags of nobody/none: fatal: repository",
    ):
        tags.of("nobody/none")


def test_tags_of_without_an_answer(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda *_args, **_options: Completed(1, "", "")
    )
    with pytest.raises(
        pin_actions.PinError, match=r"^cannot read the tags of a/b: no answer$"
    ):
        pin_actions.Tags().of("a/b")


def test_tags_of_when_github_does_not_answer_in_time(monkeypatch):
    def run(args, **options):
        raise subprocess.TimeoutExpired(cmd=args, timeout=options["timeout"])

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(
        pin_actions.PinError, match=r"^github.com did not answer for a/b$"
    ):
        pin_actions.Tags().of("a/b")


def test_tags_of_without_git(tags):
    tags.git = None
    with pytest.raises(pin_actions.PinError, match=r"^git is not installed$"):
        tags.of("actions/checkout")


@pytest.mark.parametrize(
    ("repository", "ref", "pin"),
    [
        pytest.param(
            "actions/checkout",
            "v4",
            pin_actions.Pin(sha(3), "v4.1.7", "v5.0.0"),
            id="major",
        ),
        pytest.param(
            "actions/checkout",
            "v4.1",
            pin_actions.Pin(sha(3), "v4.1.7", "v5.0.0"),
            id="minor",
        ),
        pytest.param(
            "actions/checkout",
            "v4.0.0",
            pin_actions.Pin(sha(1), "v4.0.0", "v5.0.0"),
            id="exact",
        ),
        pytest.param(
            "actions/checkout",
            "v5",
            pin_actions.Pin(sha(4), "v5.0.0"),
            id="newest major",
        ),
        pytest.param(
            "actions/checkout",
            "v3",
            pin_actions.Pin(sha(5), "v3.6.0", "v5.0.0"),
            id="annotated",
        ),
        pytest.param(
            "owner/only-major",
            "v2",
            pin_actions.Pin(sha(8), "v2"),
            id="only a major tag",
        ),
    ],
)
def test_resolve_finds_the_newest_tag_of_the_ref(tags, repository, ref, pin):
    assert tags.resolve(repository, ref) == pin


@pytest.mark.parametrize(
    ("ref", "message"),
    [
        ("main", r"^actions/checkout@main is a branch or not a version: name a tag"),
        ("v9", r"^actions/checkout has no tag v9$"),
        ("v4.9", r"^actions/checkout has no tag v4.9$"),
    ],
)
def test_resolve_refuses_a_branch_and_a_missing_tag(tags, ref, message):
    with pytest.raises(pin_actions.PinError, match=message):
        tags.resolve("actions/checkout", ref)


def test_resolve_refuses_an_exact_tag_that_does_not_exist(tags):
    with pytest.raises(pin_actions.PinError, match=r"has no tag v4\.1\.3"):
        tags.resolve("actions/checkout", "v4.1.3")


def test_name_of_gives_the_most_precise_tag_of_a_commit(tags):
    assert tags.name_of("actions/checkout", sha(3)) == "v4.1.7"
    assert tags.name_of("actions/checkout", sha(5)) == "v3.6.0"
    assert tags.name_of("actions/checkout", sha(6)) is None
    assert tags.name_of("actions/checkout", sha(99)) is None


# --------------------------------------------------------------------------- pin_line


PINNED = [
    pytest.param(
        "      - uses: actions/checkout@v5",
        f"      - uses: actions/checkout@{sha(4)} # v5.0.0",
        id="a step",
    ),
    pytest.param(
        "    uses: 'actions/checkout@v5'",
        f"    uses: 'actions/checkout@{sha(4)}' # v5.0.0",
        id="single quotes",
    ),
    pytest.param(
        '      - uses: "actions/checkout@v5"  # the checkout',
        f'      - uses: "actions/checkout@{sha(4)}" # v5.0.0 the checkout',
        id="double quotes and a comment",
    ),
    pytest.param(
        "      - uses: github/codeql-action/init@v3",
        f"      - uses: github/codeql-action/init@{sha(7)} # v3.29.0",
        id="an action in a folder",
    ),
    pytest.param(
        f"      - uses: actions/checkout@{sha(3)}",
        f"      - uses: actions/checkout@{sha(3)} # v4.1.7",
        id="a commit without its version",
    ),
    pytest.param(
        f"      - uses: actions/checkout@{sha(3)} # pinned by hand",
        f"      - uses: actions/checkout@{sha(3)} # v4.1.7 pinned by hand",
        id="a commit with another comment",
    ),
]


@pytest.mark.parametrize(("line", "expected"), PINNED)
def test_pin_line_pins_the_action(tags, report, line, expected):
    assert pin_actions.pin_line(line, "ci.yml:3", tags, report, check=False) == expected
    assert len(report.pinned) == 1
    assert report.pinned[0].startswith("ci.yml:3: ")
    assert report.errors == []


def test_pin_line_says_when_a_newer_major_exists(tags, report):
    pin_actions.pin_line(
        "  - uses: actions/checkout@v4", "ci.yml:3", tags, report, check=False
    )
    assert report.pinned == [f"ci.yml:3: actions/checkout@v4 → {sha(3)[:12]} # v4.1.7"]
    assert report.notes == [
        "ci.yml:3: actions/checkout has a newer major, v5.0.0: read its release notes"
    ]


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(f"      - uses: actions/checkout@{sha(4)} # v5.0.0", id="pinned"),
        pytest.param("      - uses: ./.github/actions/setup", id="local"),
        pytest.param(
            "      - uses: $/.github/actions/setup@main", id="same repository"
        ),
        pytest.param("      - uses: ../other@v1", id="a parent folder"),
        pytest.param(
            "      - run: echo uses: actions/checkout@v4", id="not a uses line"
        ),
        pytest.param("# uses: actions/checkout@v4", id="a comment"),
        pytest.param("      - uses: docker://alpine@sha256:abc", id="docker by digest"),
    ],
)
def test_pin_line_leaves_the_line_alone(tags, report, github, line):
    assert pin_actions.pin_line(line, "ci.yml:3", tags, report, check=False) == line
    assert report == pin_actions.Report(pinned=[], loose=[], notes=[], errors=[])
    assert github == []


def test_pin_line_reports_a_docker_image_to_pin_by_hand(tags, report):
    line = "      - uses: docker://alpine:3"
    assert pin_actions.pin_line(line, "ci.yml:3", tags, report, check=False) == line
    assert report.notes == ["ci.yml:3: docker://alpine:3 — pin it by digest by hand"]


@pytest.mark.parametrize(
    ("line", "error"),
    [
        (
            "  - uses: actions/checkout@main",
            "ci.yml:3: actions/checkout@main is a branch or not a version",
        ),
        (
            "  - uses: nobody/none@v1",
            "ci.yml:3: cannot read the tags of nobody/none: fatal:",
        ),
        ("  - uses: actions/checkout@v9", "ci.yml:3: actions/checkout has no tag v9"),
    ],
)
def test_pin_line_reports_what_it_cannot_pin(tags, report, line, error):
    assert pin_actions.pin_line(line, "ci.yml:3", tags, report, check=False) == line
    [found] = report.errors
    assert found.startswith(error)


def test_pin_line_notes_a_commit_without_a_tag(tags, report):
    line = f"  - uses: actions/checkout@{sha(99)}"
    assert pin_actions.pin_line(line, "ci.yml:3", tags, report, check=False) == line
    assert report.notes == [
        f"ci.yml:3: actions/checkout@{sha(99)[:12]} names no version tag"
    ]


def test_pin_line_in_check_mode_asks_nothing_of_github(tags, report, github):
    lines = [
        "  - uses: actions/checkout@v4",
        f"  - uses: actions/checkout@{sha(3)}",
        f"  - uses: actions/checkout@{sha(3)} # v4.1.7",
    ]
    for line in lines:
        assert pin_actions.pin_line(line, "ci.yml:1", tags, report, check=True) == line
    assert report.loose == [
        "ci.yml:1: actions/checkout@v4",
        f"ci.yml:1: actions/checkout@{sha(3)} (no version comment)",
    ]
    assert github == []


# --------------------------------------------------------------------------- files


WORKFLOW = "on: push\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v5\n      - run: make\n"


def test_pin_file_writes_the_pinned_file(tmp_path, tags, report):
    path = tmp_path / "ci.yml"
    path.write_text(WORKFLOW, encoding="utf-8")
    pin_actions.pin_file(path, tags, report, check=False)
    assert path.read_text(encoding="utf-8") == WORKFLOW.replace(
        "actions/checkout@v5", f"actions/checkout@{sha(4)} # v5.0.0"
    )
    assert report.pinned == [f"{path}:5: actions/checkout@v5 → {sha(4)[:12]} # v5.0.0"]


def test_pin_file_in_check_mode_writes_nothing(tmp_path, tags, report):
    path = tmp_path / "ci.yml"
    path.write_text(WORKFLOW, encoding="utf-8")
    pin_actions.pin_file(path, tags, report, check=True)
    assert path.read_text(encoding="utf-8") == WORKFLOW
    assert report.loose == [f"{path}:5: actions/checkout@v5"]


def test_pin_file_leaves_a_pinned_file_untouched(tmp_path, tags, report):
    path = tmp_path / "ci.yml"
    path.write_bytes(b"steps:\r\n  - run: make\r\n")
    pin_actions.pin_file(path, tags, report, check=False)
    assert path.read_bytes() == b"steps:\r\n  - run: make\r\n"


def test_pin_file_keeps_crlf_line_endings(tmp_path, tags, report):
    path = tmp_path / "ci.yml"
    path.write_bytes(b"steps:\r\n  - uses: actions/checkout@v5\r\n")
    pin_actions.pin_file(path, tags, report, check=False)
    assert (
        path.read_bytes()
        == f"steps:\r\n  - uses: actions/checkout@{sha(4)} # v5.0.0\r\n".encode()
    )


def test_pin_file_leaves_a_locked_action_with_its_tag(tmp_path, tags, report):
    """The lock file names the ref of the workflow: another ref would not be in it."""
    folder = tmp_path / ".github" / "workflows"
    folder.mkdir(parents=True)
    (folder / "actions.lock").write_text(
        "version: 'v0.0.3'\nworkflows:\n"
        "    '.github/workflows/ci.yml':\n        - 'actions/checkout@v4.1.7'\n"
        "    '.github/workflows/other.yml':\n        - 'owner/only-major@v2'\n"
        "dependencies:\n    'actions/checkout@v4.1.7':\n        ref: 'v4.1.7'\n",
        "utf-8",
    )
    path = folder / "ci.yml"
    path.write_text(
        "      - uses: actions/checkout@v4.1.7\n"
        "      - uses: Actions/checkout/sub@v4.1.7\n"
        "      - uses: owner/only-major@v2\n"
        "    uses: actions/checkout/.github/workflows/a.yml@v4.1.7\n",
        "utf-8",
    )
    pin_actions.pin_file(path, tags, report, check=True)
    assert [line.partition(": ")[2] for line in report.loose] == [
        "owner/only-major@v2",
        "actions/checkout/.github/workflows/a.yml@v4.1.7",
    ]
    pin_actions.pin_file(path, tags, report, check=False)
    assert path.read_text("utf-8") == (
        "      - uses: actions/checkout@v4.1.7\n"
        "      - uses: Actions/checkout/sub@v4.1.7\n"
        f"      - uses: owner/only-major@{sha(8)} # v2\n"
        f"    uses: actions/checkout/.github/workflows/a.yml@{sha(3)} # v4.1.7\n"
    )


def test_files_of_finds_the_yaml_of_folders(tmp_path):
    (tmp_path / "workflows").mkdir()
    (tmp_path / "actions/setup").mkdir(parents=True)
    for name in (
        "workflows/b.yml",
        "workflows/a.yaml",
        "workflows/README.md",
        "actions/setup/action.yml",
    ):
        (tmp_path / name).write_text("", encoding="utf-8")
    single = tmp_path / "single.txt"
    single.write_text("", encoding="utf-8")
    found = pin_actions.files_of(
        [
            str(tmp_path / "workflows"),
            str(tmp_path / "actions"),
            str(single),
            str(tmp_path / "missing"),
        ]
    )
    assert [path.relative_to(tmp_path).as_posix() for path in found] == [
        "workflows/a.yaml",
        "workflows/b.yml",
        "actions/setup/action.yml",
        "single.txt",
    ]


# --------------------------------------------------------------------------- main


@pytest.fixture
def workflows(tmp_path, monkeypatch):
    """A repository with one workflow, as the current folder."""
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    return folder


def test_main_without_a_workflow_exits_with_2(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert pin_actions.main([]) == 2
    assert capsys.readouterr().err == "error: no workflow found (.github/workflows)\n"


def test_main_pins_the_default_folders(workflows, github, capsys):
    (workflows / "ci.yml").write_text(WORKFLOW, encoding="utf-8")
    assert pin_actions.main([]) == 0
    out = capsys.readouterr().out
    assert out.endswith("✓ 1 action(s) pinned in 1 file(s)\n")
    assert f"actions/checkout@{sha(4)} # v5.0.0" in (workflows / "ci.yml").read_text(
        encoding="utf-8"
    )


def test_main_check_exits_with_1_on_a_loose_ref(workflows, github, capsys):
    (workflows / "ci.yml").write_text(WORKFLOW, encoding="utf-8")
    assert pin_actions.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert out == (
        "  .github/workflows/ci.yml:5: actions/checkout@v5\n"
        "✗ 1 action(s) not pinned: python3 pin_actions.py\n"
    )
    assert github == []


def test_main_check_passes_when_every_action_is_pinned(workflows, capsys):
    pinned = WORKFLOW.replace(
        "actions/checkout@v5", f"actions/checkout@{sha(4)} # v5.0.0"
    )
    (workflows / "ci.yml").write_text(pinned, encoding="utf-8")
    assert pin_actions.main(["--check", str(workflows / "ci.yml")]) == 0
    assert capsys.readouterr().out == "✓ every action is pinned in 1 file(s)\n"


def test_main_exits_with_1_on_an_error(workflows, github, capsys):
    (workflows / "ci.yml").write_text(
        "steps:\n  - uses: actions/checkout@main\n", encoding="utf-8"
    )
    assert pin_actions.main([]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(
        "✗ .github/workflows/ci.yml:2: actions/checkout@main is a branch"
    )


def test_the_script_runs_as_a_program_in_check_mode(project, tmp_path):
    path = tmp_path / "ci.yml"
    path.write_text(WORKFLOW, encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(project / "skills/repo-kanon/scripts/pin_actions.py"),
            "--check",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 1
    assert "1 action(s) not pinned" in result.stdout
