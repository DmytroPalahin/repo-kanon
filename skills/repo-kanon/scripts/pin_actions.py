"""Pin every action of the workflows to the commit of its tag, with the version in a comment.

    python3 pin_actions.py [PATH ...] [--check]

PATH is a workflow, an action.yml or a folder; by default .github/workflows and
.github/actions. Each `uses: owner/repo@ref` becomes `uses: owner/repo@<commit> # vX.Y.Z`:

    @v7        the newest tag v7.x.y
    @v7.2      the newest tag v7.2.x
    @v7.2.1    the tag v7.2.1 itself

A ref that is already a commit keeps it, and gets its version comment when it has none.
An action that .github/workflows/actions.lock holds for the workflow keeps its tag: the
lock file has its commit, and a new ref would no longer match it.
A branch is refused: it moves, and a pin is meant not to. Actions of the same repository
(./, $/) need no pin. A docker:// image is only reported, to be pinned by digest by hand.
The tags are read with `git ls-remote` from github.com, with no token.

--check changes nothing and exits with 1 when a ref is not pinned (rule SEC-01 of repo-kanon).
It needs nothing but Python 3.9 or newer and git.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

DEFAULT_PATHS = (".github/workflows", ".github/actions")
TIMEOUT = 60
USES = re.compile(
    r"""^(?P<head>\s*(?:-\s+)?uses:\s*)(?P<quote>['"]?)(?P<target>[^\s'"#@]+)"""
    r"""@(?P<ref>[^\s'"#]+)(?P=quote)\s*(?:#\s*(?P<comment>.*?))?\s*$"""
)
DOCKER = re.compile(r"""^\s*(?:-\s+)?uses:\s*['"]?docker://(?P<image>[^\s'"#]+)""")
SHA = re.compile(r"^[0-9a-f]{40}$")
LOCKED = re.compile(r"""^\s*-\s+['"]?(?P<ref>[^\s'"]+@[^\s'"]+)""")
VERSION = re.compile(
    r"^(?P<prefix>v?)(?P<major>\d+)(?:\.(?P<minor>\d+))?(?:\.(?P<patch>\d+))?$"
)
FULL = re.compile(r"^v?\d+\.\d+\.\d+$")
VERSION_COMMENT = re.compile(r"^v?\d+(?:\.\d+){0,2}\b")


class PinError(Exception):
    """A ref that cannot be pinned, and why."""


@dataclass(frozen=True)
class Pin:
    """The commit a ref resolves to, its tag, and a newer major if one exists."""

    sha: str
    tag: str
    newer: str | None = None


def tool(name: str) -> str | None:
    """A program of PATH: never one of the current folder, where Windows looks first."""
    ends = os.environ.get("PATHEXT", "").split(os.pathsep) if os.name == "nt" else [""]
    for path in (Path(d, name + e) for d in os.get_exec_path() for e in ends):
        if path.is_absolute() and shutil.which(path):
            return str(path)
    return None


def numbers(tag: str) -> tuple[int, ...]:
    """v10.4.2 → (10, 4, 2), to sort tags as versions."""
    return tuple(int(part) for part in tag.lstrip("v").split("."))


class Tags:
    """The tags of the repositories on github.com, read once each."""

    def __init__(self) -> None:
        self.cache: dict[str, dict[str, str]] = {}
        self.git: str | None = tool("git")

    def of(self, repository: str) -> dict[str, str]:
        """{tag: commit} of a repository; an annotated tag gives its commit, not itself."""
        if repository in self.cache:
            return self.cache[repository]
        if self.git is None:
            message = "git is not installed"
            raise PinError(message)
        url: str = f"https://github.com/{repository}"
        try:
            result = subprocess.run(
                [self.git, "ls-remote", "--tags", url],
                capture_output=True,
                text=True,
                check=False,
                timeout=TIMEOUT,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            )
        except subprocess.TimeoutExpired as error:
            message = f"github.com did not answer for {repository}"
            raise PinError(message) from error
        if result.returncode != 0:
            reason: str = (result.stderr.strip().splitlines() or ["no answer"])[-1]
            message = f"cannot read the tags of {repository}: {reason}"
            raise PinError(message)
        tags: dict[str, str] = {}
        peeled: dict[str, str] = {}
        for line in result.stdout.splitlines():
            sha, _, ref = line.partition("\t")
            name: str = ref.removeprefix("refs/tags/")
            if name.endswith("^{}"):
                peeled[name[:-3]] = sha
            else:
                tags[name] = sha
        tags.update(peeled)
        self.cache[repository] = tags
        return tags

    def resolve(self, repository: str, ref: str) -> Pin:
        """The commit and the exact tag of a version ref."""
        tags: dict[str, str] = self.of(repository=repository)
        wanted: re.Match[str] | None = VERSION.match(ref)
        if wanted is None:
            message = f"{repository}@{ref} is a branch or not a version: name a tag (v1, v1.2, v1.2.3)"
            raise PinError(message)
        full: list[str] = [tag for tag in tags if FULL.match(tag)]
        matching: list[str] = [tag for tag in full if fits(tag=tag, wanted=wanted)]
        if wanted["patch"] is not None:  # an exact version names its own tag only
            matching = [ref] if ref in tags else []
        elif not matching and ref in tags:  # v4 with no v4.x.y beside it
            matching = [ref]
        if not matching:
            message = f"{repository} has no tag {ref}"
            raise PinError(message)
        tag: str = max(matching, key=numbers)
        newest: str | None = max(full, key=numbers) if full else None
        newer: str | None = (
            newest if newest and numbers(newest)[0] > int(wanted["major"]) else None
        )
        return Pin(sha=tags[tag], tag=tag, newer=newer)

    def name_of(self, repository: str, sha: str) -> str | None:
        """The most precise version tag that names this commit."""
        tags: dict[str, str] = self.of(repository=repository)
        names: list[str] = [tag for tag, commit in tags.items() if commit == sha]
        versions: list[str] = [tag for tag in names if VERSION.match(tag)]
        if not versions:
            return None
        return max(versions, key=lambda tag: (tag.count("."), numbers(tag)))


def fits(tag: str, wanted: re.Match[str]) -> bool:
    """Whether a tag vX.Y.Z belongs to the major (and minor) a ref asks for."""
    parts: tuple[int, ...] = numbers(tag)
    if parts[0] != int(wanted["major"]):
        return False
    return wanted["minor"] is None or parts[1] == int(wanted["minor"])


def comment_with(tag: str, comment: str | None) -> str:
    """The comment of a pinned line: the version, then whatever else it said."""
    rest: str = comment or ""
    old: re.Match[str] | None = VERSION_COMMENT.match(rest)
    rest = rest[old.end() :].strip() if old else rest.strip()
    return f"# {tag}" + (f" {rest}" if rest else "")


@dataclass
class Report:
    """What a run found and did."""

    pinned: list[str]
    loose: list[str]
    notes: list[str]
    errors: list[str]


def locked_in(path: Path) -> frozenset[str]:
    """The actions the lock file beside a workflow holds for it, as owner/repo@ref.

    `gh actions-lock` writes the file, always in the same form: a line for the workflow, and
    under it a line `- 'owner/repo@ref'` for each action.
    """
    lock: Path = path.parent / "actions.lock"
    found: set[str] = set()
    inside = False
    for line in lock.read_text("utf-8").splitlines() if lock.is_file() else []:
        item: re.Match[str] | None = LOCKED.match(line)
        if item is None:
            inside = line.strip(" '\":") == f".github/workflows/{path.name}"
        elif inside:
            found.add(item["ref"].lower())
    return frozenset(found)


def pin_line(
    line: str,
    where: str,
    tags: Tags,
    report: Report,
    *,
    check: bool,
    locked: frozenset[str] = frozenset(),
) -> str:
    """The line with its action pinned; the line itself when there is nothing to do."""
    docker: re.Match[str] | None = DOCKER.match(line)
    if docker:
        if "@sha256:" not in docker["image"]:
            report.notes.append(
                f"{where}: docker://{docker['image']} — pin it by digest by hand"
            )
        return line
    match: re.Match[str] | None = USES.match(line)
    if match is None or match["target"].startswith(("./", "$/", "../")):
        return line
    target, ref, comment = match["target"], match["ref"], match["comment"]
    repository: str = "/".join(target.split("/")[:2])
    # a lock file holds no reusable workflow: that one still needs its commit
    if f"{repository}@{ref}".lower() in locked and "/.github/" not in target:
        return line
    if SHA.match(ref) and comment and VERSION_COMMENT.match(comment):
        return line
    if check:  # what is wrong shows on the line: no need to ask github.com
        report.loose.append(
            f"{where}: {target}@{ref}"
            + (" (no version comment)" if SHA.match(ref) else "")
        )
        return line
    try:
        if SHA.match(ref):
            tag: str | None = tags.name_of(repository=repository, sha=ref)
            if tag is None:
                report.notes.append(
                    f"{where}: {target}@{ref[:12]} names no version tag"
                )
                return line
            pin = Pin(sha=ref, tag=tag)
        else:
            pin = tags.resolve(repository=repository, ref=ref)
    except PinError as error:
        report.errors.append(f"{where}: {error}")
        return line
    if pin.newer:
        report.notes.append(
            f"{where}: {repository} has a newer major, {pin.newer}: read its release notes"
        )
    report.pinned.append(f"{where}: {target}@{ref} → {pin.sha[:12]} # {pin.tag}")
    quote: str = match["quote"]
    return f"{match['head']}{quote}{target}@{pin.sha}{quote} {comment_with(pin.tag, comment)}"


def pin_file(path: Path, tags: Tags, report: Report, *, check: bool) -> None:
    """Pin the actions of one file, and write it back when something changed."""
    # bytes, not read_text: newline translation would turn CRLF into LF
    text: str = path.read_bytes().decode("utf-8")
    lines: list[str] = text.splitlines(keepends=True)
    changed: list[str] = []
    locked: frozenset[str] = locked_in(path)
    for number, line in enumerate(lines, start=1):
        body: str = line.rstrip("\r\n")
        ending: str = line[len(body) :]
        changed.append(
            pin_line(body, f"{path}:{number}", tags, report, check=check, locked=locked)
            + ending
        )
    if not check and changed != lines:
        path.write_bytes("".join(changed).encode("utf-8"))


def files_of(paths: list[str]) -> list[Path]:
    """The workflows and actions under these paths."""
    found: list[Path] = []
    for name in paths:
        path = Path(name)
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found += sorted(
                item
                for item in path.rglob("*")
                if item.suffix in {".yml", ".yaml"} and item.is_file()
            )
    return found


def main(argv: list[str] | None = None) -> int:
    """Pin, or with --check say what is not pinned; 1 when something is wrong."""
    parser = argparse.ArgumentParser(
        description="Pin the actions of the workflows to commits."
    )
    parser.add_argument("paths", nargs="*", help="workflows, actions or folders")
    parser.add_argument(
        "--check",
        action="store_true",
        help="change nothing; exit 1 when a ref is not pinned",
    )
    options: argparse.Namespace = parser.parse_args(argv)
    files: list[Path] = files_of(paths=options.paths or list(DEFAULT_PATHS))
    if not files:
        sys.stderr.write("error: no workflow found (.github/workflows)\n")
        return 2
    report = Report(pinned=[], loose=[], notes=[], errors=[])
    tags = Tags()
    for path in files:
        pin_file(path=path, tags=tags, report=report, check=options.check)
    lines: list[str] = report.loose if options.check else report.pinned
    sys.stdout.write("".join(f"  {line}\n" for line in lines))
    sys.stdout.write("".join(f"  note: {line}\n" for line in report.notes))
    sys.stderr.write("".join(f"✗ {line}\n" for line in report.errors))
    if options.check and report.loose:
        sys.stdout.write(
            f"✗ {len(report.loose)} action(s) not pinned: python3 pin_actions.py\n"
        )
        return 1
    if not report.errors:
        done: str = (
            f"{len(report.pinned)} action(s) pinned"
            if report.pinned
            else "every action is pinned"
        )
        sys.stdout.write(f"✓ {done} in {len(files)} file(s)\n")
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
