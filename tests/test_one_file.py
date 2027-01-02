"""The audit in one file: the same report as the script, from a file that holds all it needs."""

from __future__ import annotations

import io
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

import pytest

import one_file
import one_file_main

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "repo-kanon" / "scripts" / "audit.py"
WORKFLOW = "on: pull_request_target\njobs:\n  test:\n    steps: [{uses: actions/checkout@v4}]\n"
FAULTY = {"README.md": "# demo\n", ".github/workflows/ci.yml": WORKFLOW}


def working_files() -> dict[str, bytes]:
    """What the archive holds, from the folder: the tests run before a commit too."""
    texts = (ROOT / one_file.REFERENCES).glob("*.md")
    return {
        **{name: (ROOT / path).read_bytes() for name, path in one_file.FILES.items()},
        **{f"references/{path.name}": path.read_bytes() for path in texts},
    }


@pytest.fixture(scope="module")
def one(tmp_path_factory):
    """repo-kanon.pyz, alone in a folder, as somebody has it who downloaded it."""
    path = tmp_path_factory.mktemp("download") / "repo-kanon.pyz"
    path.write_bytes(one_file.packed(working_files()))
    return path


def run(*command, cwd=None, **more):
    """A run of Python without a word of its environment about where modules are."""
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, *map(str, command)],
        cwd=cwd,
        env={**env, **more},
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


# --------------------------------------------------------------------------- the report


@pytest.mark.parametrize(
    "options",
    [[], ["--json"], ["--profile", "strict"], ["--only", "ci", "--fail-on", "must"]],
    ids=["markdown", "json", "strict", "fails"],
)
def test_the_report_is_the_one_of_the_script(make_repo, one, options):
    root = make_repo(FAULTY, message="feat: x")
    of_script = run(SCRIPT, root, *options)
    assert of_script.stdout
    for isolated in ([], ["-I"]):
        of_file = run(*isolated, one, root, *options)
        assert of_file.stdout == of_script.stdout
        assert of_file.stderr == of_script.stderr
        assert of_file.returncode == of_script.returncode
    assert of_script.returncode == int("must" in options)


def test_the_report_says_why_and_how_to_fix_it(make_repo, one):
    """Without the texts of the rules it would send the reader to GitHub."""
    report = run(one, make_repo(FAULTY)).stdout
    assert len(re.findall(r"^   - Why: ", report, re.MULTILINE)) == 5
    assert len(re.findall(r"^   - Fix: ", report, re.MULTILINE)) == 5
    assert "Why, and how to fix it" not in report


@pytest.mark.skipif(os.name != "posix", reason="a terminal of POSIX")
def test_the_screen_is_the_one_of_the_script(make_repo, one):
    root = make_repo(FAULTY)

    def screen(program: Path) -> bytes:
        ours, theirs = os.openpty()
        shown = b""
        with subprocess.Popen(
            [sys.executable, str(program), str(root)],
            stdin=subprocess.DEVNULL,
            stdout=theirs,
            stderr=theirs,
        ):
            os.close(theirs)
            while True:
                try:
                    part = os.read(ours, 4096)
                except OSError:  # Linux: nobody writes to this terminal any more
                    break
                if not part:  # macOS says it with an empty read
                    break
                shown += part
        os.close(ours)
        return shown

    shown = screen(one)
    assert b"Every rule: --full." in shown
    assert b"| --- |" not in shown
    assert shown == screen(SCRIPT)


def test_the_help_names_the_file(one):
    result = run(one, "--help", COLUMNS="200", NO_COLOR="1")
    assert result.returncode == 0
    assert "repo-kanon.pyz" in result.stdout.splitlines()[0]


# --------------------------------------------------------------------------- where it runs


def test_it_writes_nothing_beside_itself(make_repo, one):
    before = one.read_bytes()
    run(one, make_repo(FAULTY))
    assert [path.name for path in one.parent.iterdir()] == ["repo-kanon.pyz"]
    assert one.read_bytes() == before


def test_it_takes_no_module_from_the_folder_it_is_started_in(make_repo, one):
    """The folder is often the repository of somebody else."""
    planted = "raise SystemExit('planted')\n"
    names = ("audit", "kanon_reader", "json", "argparse", "zipfile")
    root = make_repo({**FAULTY, **{f"{name}.py": planted for name in names}})
    result = run(one, ".", cwd=root)
    assert result.returncode == 0
    assert "planted" not in result.stdout + result.stderr


def test_its_own_scripts_win_over_other_modules(make_repo, one, tmp_path):
    (tmp_path / "audit.py").write_text("raise SystemExit('another')\n")
    result = run(one, make_repo(FAULTY), PYTHONPATH=str(tmp_path))
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.skipif(os.name != "posix", reason="links and modes of POSIX")
def test_it_runs_as_a_command_and_through_a_link(make_repo, one, tmp_path):
    one.chmod(0o755)
    command = tmp_path / "repo-kanon"
    command.symlink_to(one)
    root = make_repo(FAULTY)
    started = [[str(one), str(root)], [str(command), str(root)]]
    reports = [
        subprocess.run(line, capture_output=True, encoding="utf-8", check=True).stdout
        for line in started
    ]
    assert reports == [run(SCRIPT, root).stdout] * 2


def test_an_older_python_is_told_which_one_it_needs(one):
    older = (
        "import runpy, sys; sys.version_info = (3, 8, 20); sys.argv = sys.argv[1:]; "
        "runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    result = run("-c", older, one, "--help")
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr == (
        "error: repo-kanon needs Python 3.9 or newer, and this is 3.8\n"
    )


def test_it_needs_the_python_the_project_names():
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    needed = ".".join(map(str, one_file_main.NEEDED))
    assert re.search(
        rf'^requires-python = ">={re.escape(needed)}"', project, re.MULTILINE
    )


# --------------------------------------------------------------------------- the build


def test_the_archive_holds_the_audit_its_texts_and_the_license(one):
    with zipfile.ZipFile(one) as archive:
        names = archive.namelist()
        assert archive.testzip() is None
    texts = [name for name in names if name.startswith("references/")]
    assert sorted(set(names) - set(texts)) == [
        "LICENSE",
        "__main__.py",
        "scripts/audit.py",
        "scripts/kanon_reader.py",
    ]
    assert len(texts) == len(list((ROOT / one_file.REFERENCES).glob("*.md")))
    assert names == sorted(names)


def test_the_same_files_give_the_same_bytes_on_every_machine():
    files = working_files()
    data = one_file.packed(files)
    assert data == one_file.packed(dict(reversed(files.items())))
    assert data.startswith(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            # neither the clock, nor the system, nor its zlib is in the bytes
            assert entry.date_time == (1980, 1, 1, 0, 0, 0)
            assert entry.create_system == 3
            assert entry.external_attr == 0o100644 << 16
            assert entry.compress_type == zipfile.ZIP_STORED


@pytest.fixture
def project(make_repo, monkeypatch):
    """A commit of the files the build reads, and one word of each changed after it."""
    files = {path: f"{name}\r\n" for name, path in one_file.FILES.items()}
    files |= {f"{one_file.REFERENCES}{name}": name for name in ("ci.md", "a.png")}
    root = make_repo(files, message="feat: x")
    for path in files:
        (root / path).write_text("changed")
    (root / one_file.REFERENCES / "new.md").write_text("not in Git")
    monkeypatch.setattr(one_file, "ROOT", root)
    return root


def test_the_build_reads_the_commit_and_not_the_folder(project, tmp_path, capsys):
    out = tmp_path / "new" / "repo-kanon.pyz"
    assert one_file.main(["--out", str(out)]) == 0
    with zipfile.ZipFile(out) as archive:
        held = {name: archive.read(name).decode() for name in archive.namelist()}
    assert held == {
        **{name: f"{name}\r\n" for name in one_file.FILES},
        "references/ci.md": "ci.md",
    }
    assert re.search(r": 5 files, sha256 [0-9a-f]{64}\n$", capsys.readouterr().out)
    if os.name == "posix":
        assert os.access(out, os.X_OK)


def test_the_build_stops_at_a_commit_without_the_files(project, git):
    with pytest.raises(SystemExit, match=r"error: git ls-tree: .*no-such"):
        one_file.main(["--revision", "no-such"])
    git(project, "rm", "-rq", "--cached", one_file.REFERENCES)
    git(project, "commit", "-q", "--no-verify", "-m", "fix: x")
    with pytest.raises(SystemExit, match="error: HEAD has no skills/repo-kanon/ref"):
        one_file.main([])
    assert not (project / "dist").exists()


def test_the_build_needs_git(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _name: None)
    with pytest.raises(SystemExit, match="error: git is not installed"):
        one_file.contents("HEAD")


def test_a_release_attests_every_file_it_publishes():
    """Both lists name the two files that `make package` builds."""
    workflow = ROOT / ".github" / "workflows" / "release.yml"
    text = workflow.read_text(encoding="utf-8")
    attested = text.partition("subject-path:")[2].partition("- name:")[0]
    published = text.partition('gh release create "$TAG"')[2].partition("--repo")[0]
    files = {"dist/repo-kanon.zip", "dist/repo-kanon.pyz"}
    assert set(re.findall(r"dist/[\w.-]+", attested)) == files
    assert set(re.findall(r"dist/[\w.-]+", published)) == files
