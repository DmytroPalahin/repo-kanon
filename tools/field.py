"""Audit real repositories with two versions of the audit, and show which rules changed their mind.

    python3 tools/field.py [--against v0.1.3] [--profile core] [--rule DOC-06]

The repositories are in tools/field.txt, each at a fixed commit, so that a difference comes from
the audit and not from them. They are cloned once, with a part of their history, into .field/,
which Git ignores. Nothing of them is run: the audit reads files. The result judges the audit:
it counts rules, and --rule shows the details that a person has to compare with the files.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = "skills/repo-kanon/scripts"
AUDIT = f"{SCRIPTS}/audit.py"
READER = f"{SCRIPTS}/kanon_reader.py"  # the other half of the audit, since 0.6.0
LIST = ROOT / "tools" / "field.txt"
CACHE = ROOT / ".field"
DEPTH = 50  # enough commits for the rules that read the history
JOBS = 6

Results = dict[str, dict[str, str]]


def git(*args: str, cwd: Path = ROOT) -> str:
    """The output of a git command; the hooks and the filters of the repositories never run."""
    executable: str | None = shutil.which("git")
    if executable is None:
        raise SystemExit("error: git is not installed")
    result = subprocess.run(
        [executable, "-c", f"core.hooksPath={os.devnull}", *args],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1", "GIT_TERMINAL_PROMPT": "0"},
        check=False,
    )
    if result.returncode:
        raise SystemExit(f"error: git {args[0]}: {result.stderr.strip()}")
    return result.stdout


def repositories(text: str) -> list[tuple[str, str]]:
    """(address, commit) of each line of the list; # starts a comment."""
    found: list[tuple[str, str]] = []
    for line in text.splitlines():
        words: list[str] = line.partition("#")[0].split()
        if words:
            address, commit = words
            found.append((address, commit))
    return found


def fetched(address: str, commit: str) -> Path:
    """The repository at its commit, in the cache."""
    folder: Path = CACHE / "_".join(address.removesuffix(".git").split("/")[-2:])
    if not (folder / ".git").is_dir():
        folder.mkdir(parents=True, exist_ok=True)
        git("init", "-q", cwd=folder)
        git("remote", "add", "origin", address, cwd=folder)
    head: Path = folder / ".git" / "HEAD"
    if head.read_text(encoding="utf-8").strip() != commit:
        git("fetch", "-q", "--depth", str(DEPTH), "origin", commit, cwd=folder)
        git("checkout", "-q", "--force", "--detach", commit, cwd=folder)
    return folder


def released(revision: str) -> Path:
    """The audit of a revision, in the cache: one file up to 0.5.0, two after it."""
    script: Path = CACHE / "audit.py"
    script.write_text(git("show", f"{revision}:{AUDIT}"), encoding="utf-8")
    reader: Path = CACHE / "kanon_reader.py"
    names: str = git("ls-tree", "--name-only", revision, f"{SCRIPTS}/")
    if READER in names.splitlines():
        reader.write_text(git("show", f"{revision}:{READER}"), encoding="utf-8")
    else:
        # the one of another revision must not stay next to a script that has none
        reader.unlink(missing_ok=True)
    return script


def audited(script: Path, profile: str, folder: Path) -> dict[str, dict[str, str]]:
    """{rule: its line of the report} of one repository."""
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(script),
            str(folder),
            "--profile",
            profile,
            "--json",
        ],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        raise SystemExit(f"error: {script.name} on {folder.name}: {result.stderr}")
    return {item["id"]: item for item in json.loads(result.stdout)["results"]}


def report(before: list[Results], after: list[Results]) -> str:
    """The averages of both versions, and how often each rule changed its status."""
    lines: list[str] = []
    for title, runs in (("before", before), ("after", after)):
        items = [item for run in runs for item in run.values()]
        counted = Counter(item["status"] for item in items)
        must: int = sum(
            item["status"] == "fail" and item["level"] == "must" for item in items
        )
        numbers: list[str] = [
            f"{status} {count / len(runs):.1f}"
            for status, count in sorted(counted.items())
        ]
        lines.append(
            f"{title:7}{', '.join(numbers)}; must that fail {must / len(runs):.1f}"
        )
    changes: Counter[tuple[str, str, str]] = Counter(
        (rule, old[rule]["status"], item["status"])
        for old, new in zip(before, after)
        for rule, item in new.items()
        if rule in old and old[rule]["status"] != item["status"]
    )
    lines.append("")
    lines += [
        f"{rule}: {was} -> {now} in {count} of {len(after)}"
        for (rule, was, now), count in sorted(changes.items())
    ] or ["no rule changed its status"]
    return "\n".join(lines)


def details(
    rule: str, names: list[str], before: list[Results], after: list[Results]
) -> str:
    """What both versions say of one rule in every repository."""
    lines: list[str] = []
    for name, old, new in zip(names, before, after):
        lines.append(name)
        for title, run in (("before", old), ("after", new)):
            item = run.get(rule)
            if item:
                lines.append(f"  {title:7}{item['status']:7}{item['detail']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Clone what is missing, audit everything twice, and print the comparison."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--against", metavar="REV", help="default: the latest release")
    parser.add_argument("--profile", default="core", help="default: core")
    parser.add_argument("--rule", help="show the details of one rule instead")
    parser.add_argument(
        "--list", type=Path, default=LIST, help="default: tools/field.txt"
    )
    options: argparse.Namespace = parser.parse_args(argv)
    revision: str = (
        options.against
        or git("describe", "--tags", "--abbrev=0", "--match", "v*").strip()
    )
    CACHE.mkdir(exist_ok=True)
    before_script: Path = released(revision)
    listed: list[tuple[str, str]] = repositories(
        options.list.read_text(encoding="utf-8")
    )
    with ThreadPoolExecutor(JOBS) as pool:
        folders: list[Path] = list(pool.map(lambda pair: fetched(*pair), listed))
        before, after = (
            list(pool.map(partial(audited, script, options.profile), folders))
            for script in (before_script, ROOT / AUDIT)
        )
    if options.rule:
        names: list[str] = [folder.name for folder in folders]
        sys.stdout.write(details(options.rule, names, before, after) + "\n")
    else:
        sys.stdout.write(f"{len(folders)} repositories, {revision} and this copy\n\n")
        sys.stdout.write(report(before, after) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
