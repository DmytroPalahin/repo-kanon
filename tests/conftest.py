"""Fixtures of the tests: synthetic Git repositories.

The scripts are files, not a package: pytest imports them from their folders
(pythonpath in pyproject.toml), and test modules import no helper from here, they ask
for fixtures.
"""

from __future__ import annotations

import itertools
import os
from pathlib import Path
import shutil
import subprocess

import pytest

PROJECT = Path(__file__).resolve().parent.parent

# the variables Git sets for a hook: a test run from a hook must not reach that repository
GIT_LOCATION = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_PREFIX",
)
IDENTITY = (
    "-c",
    "user.name=t",
    "-c",
    "user.email=t@example.com",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "tag.gpgsign=false",
)
HIDDEN_TOOLS = frozenset({"gh", "gitleaks"})
REAL_WHICH = shutil.which


def hidden_which(cmd, mode=os.F_OK | os.X_OK, path=None):
    """shutil.which without gh and gitleaks: no test reaches GitHub or scans a history."""
    if Path(cmd).name in HIDDEN_TOOLS:
        return None
    return REAL_WHICH(cmd, mode, path)


@pytest.fixture(autouse=True, scope="session")
def hermetic(tmp_path_factory):
    """Git without the configuration of the machine, and neither gh nor gitleaks."""
    base: Path = tmp_path_factory.getbasetemp().resolve()
    with pytest.MonkeyPatch.context() as patch:
        for name in GIT_LOCATION:
            patch.delenv(name, raising=False)
        patch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        # a folder of a test that is not a repository is not part of one above it
        patch.setenv("GIT_CEILING_DIRECTORIES", str(base))
        patch.setattr(shutil, "which", hidden_which)
        yield


def run_git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """The output of a git command in a repository of a test; AssertionError when it fails."""
    result = subprocess.run(
        ["git", *IDENTITY, *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env={**os.environ, **(env or {})},
    )
    if result.returncode != 0:
        message = f"git {' '.join(args)} failed: {result.stderr}"
        raise AssertionError(message)
    return result.stdout


def write_files(root: Path, files: dict[str, str | bytes]) -> None:
    """Write the files of a repository; bytes are written as they are."""
    for name, content in files.items():
        path: Path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # bytes: the line endings stay as written (write_text has no newline= before 3.10)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())


def build_repo(
    root: Path,
    files: dict[str, str | bytes],
    *,
    template: Path,
    message: str | None = None,
    git: bool = True,
) -> Path:
    """A folder with these files: a Git repository on main, with a commit of this message.

    Without a message the files stay untracked: the audit lists them all the same, and a
    repository without a commit takes 2 ms instead of 60. The repository is a copy of an
    empty one, which is faster than `git init`.
    """
    root.mkdir(parents=True, exist_ok=True)
    write_files(root=root, files=files)
    if git:
        shutil.copytree(template, root / ".git")
        if message is not None:
            run_git(root, "add", "-A")
            run_git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", message)
    return root


@pytest.fixture(scope="session")
def git_template(tmp_path_factory):
    """The .git folder of an empty repository on main, without hooks, to copy."""
    root: Path = tmp_path_factory.mktemp("template")
    run_git(root, "init", "-q", "-b", "main", "--template=")
    return root / ".git"


@pytest.fixture
def git():
    """run_git(root, *args): git in a repository of a test."""
    return run_git


@pytest.fixture
def make_repo(tmp_path, git_template):
    """make_repo(files, message=None, git=True): a new repository under tmp_path.

    With a message, the files are committed (tests of the history, of the index or of
    `git grep`); without, they stay untracked.
    """
    numbers = itertools.count()

    def make(
        files: dict[str, str | bytes],
        *,
        message: str | None = None,
        git: bool = True,
    ) -> Path:
        return build_repo(
            tmp_path / f"repo{next(numbers)}",
            files,
            template=git_template,
            message=message,
            git=git,
        )

    return make


@pytest.fixture(scope="session")
def project():
    """The root of this repository."""
    return PROJECT
