"""Commit messages: Conventional Commits, optionally preceded by one emoji.

    python3 tools/commit_msg.py <file>                     the commit-msg hook: one message
    python3 tools/commit_msg.py --range origin/main..HEAD  the commits a branch adds, as CI checks them

    ✨ feat(cli): add the collect command
    fix: read a posting without a location
    ✨💥 feat(cli)!: rename the collect command

Merge, revert, fixup!, squash! and amend! messages written by Git itself are accepted.
An emoji is made of symbols: a word in another alphabet is not one.

Copied from repo-kanon (rule FLOW-04). It needs nothing but Python 3.9 or newer.
"""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys

TYPES = (
    "feat",
    "fix",
    "perf",
    "refactor",
    "docs",
    "test",
    "style",
    "ci",
    "build",
    "chore",
    "revert",
)
HEADER: re.Pattern[str] = re.compile(
    pattern=r"^(?:(?:(?:(?!\w)[^\x00-\x7F])+|:[a-z0-9_+-]+:) )*"
    rf"(?P<type>{'|'.join(TYPES)})"
    r"(?:\((?P<scope>[\w./-]+)\))?(?P<breaking>!)?: (?P<subject>\S.*)$"
)
GENERATED: re.Pattern[str] = re.compile(
    pattern=r"^(?:Merge (?:branch|branches|commit|pull request|remote-tracking branch|tag) "
    r"|Merge [0-9a-f]{7,40} into |Revert \"|(?:fixup|squash|amend)! )"
)
MAX_HEADER = 100
USAGE = (
    "usage: python3 tools/commit_msg.py <commit-message-file>\n"
    "       python3 tools/commit_msg.py --range <revisions>\n"
)


def validate(message: str) -> str | None:
    """Return an error message, or None if the commit message is valid."""
    lines: list[str] = [
        line for line in message.splitlines() if not line.startswith("#")
    ]
    # git drops the empty lines before the subject
    while lines and not lines[0].strip():
        del lines[0]
    header: str = lines[0].strip() if lines else ""
    if not header:
        return "the commit message is empty"
    if GENERATED.match(string=header):
        return None
    if len(header) > MAX_HEADER:
        return f"the first line has {len(header)} characters; {MAX_HEADER} at most"
    if not HEADER.match(string=header):
        return (
            f"'{header}' does not follow Conventional Commits.\n"
            f"Expected: [emoji ]<type>[(scope)][!]: <subject>, with type in {', '.join(TYPES)}\n"
            "Example:  ✨ feat(cli): add the collect command"
        )
    if len(lines) > 1 and lines[1].strip():
        return "leave the second line empty between the subject and the body"
    return None


def messages_of(revisions: str, cwd: Path) -> list[tuple[str, str]]:
    """(short hash, message) of each commit of a range of revisions, oldest first."""
    git: str | None = shutil.which("git")
    if git is None:
        raise ValueError("git is not installed")
    # git by its full path; "--end-of-options": a range is never read as an option
    result: subprocess.CompletedProcess[str] = subprocess.run(
        args=[
            git,
            "log",
            "-z",
            "--reverse",
            "--format=%h%n%B",
            "--end-of-options",
            revisions,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(result.stderr.strip() or f"git log {revisions} failed")
    commits: list[tuple[str, str]] = []
    for entry in filter(None, result.stdout.split(sep="\0")):
        commit, _, message = entry.partition("\n")
        commits.append((commit, message))
    return commits


def check_range(revisions: str, cwd: Path) -> int:
    """Check every commit of a range; 0 when all follow the convention."""
    try:
        commits: list[tuple[str, str]] = messages_of(revisions=revisions, cwd=cwd)
    except ValueError as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    refused: list[str] = []
    for commit, message in commits:
        error: str | None = validate(message=message)
        if error:
            refused.append(f"✗ {commit}: {error}")
    if refused:
        sys.stderr.write("\n".join(refused) + "\n")
        return 1
    sys.stdout.write(
        f"✓ {len(commits)} commit message(s) of {revisions} follow the convention\n"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """The command line: a file, or --range and its revisions."""
    args: list[str] = sys.argv[1:] if argv is None else argv
    option, values = args[:1], args[1:]
    if option == ["--range"] and len(values) == 1:
        return check_range(revisions=values[0], cwd=Path.cwd())
    if len(args) == 1 and not args[0].startswith("-"):
        path = Path(args[0])
        if not path.is_file():
            sys.stderr.write(f"✗ no file {path}\n")
            return 2
        error: str | None = validate(message=path.read_text(encoding="utf-8"))
        if error:
            sys.stderr.write(f"✗ {error}\n")
            return 1
        return 0
    sys.stderr.write(USAGE)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
