"""Read and check CHANGELOG.md (Keep a Changelog), and whether HEAD can be tagged.

    python3 tools/changelog.py check                  validate the structure (hook, CI)
    python3 tools/changelog.py notes 1.2.0            print the notes of a release (Release workflow)
    python3 tools/changelog.py release-check 1.2.0    can HEAD be tagged v1.2.0? (make release-check)

The version of the project is read from pyproject.toml ([project] version) or package.json.
A project that builds no package (no [build-system], or "private": true) may keep 0.0.0 there:
its tag carries the version.
Copied from repo-kanon (rules DOC-06, FLOW-10, FLOW-11). It needs nothing but Python 3.9 or
newer and git.
"""

from __future__ import annotations

import datetime as dt
import importlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT: Path = Path(__file__).resolve().parent.parent
CHANGELOG: Path = ROOT / "CHANGELOG.md"
MANIFESTS: tuple[str, ...] = ("pyproject.toml", "package.json")
DEFAULT_BRANCH = "origin/main"
UNVERSIONED = "0.0.0"  # the manifest of a project that is no package

SECTION: re.Pattern[str] = re.compile(
    pattern=r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?\s*$",
    flags=re.MULTILINE,
)
HEADING: re.Pattern[str] = re.compile(pattern=r"^## .*$", flags=re.MULTILINE)
ENTRY: re.Pattern[str] = re.compile(pattern=r"^- \S", flags=re.MULTILINE)
LINK: re.Pattern[str] = re.compile(
    pattern=r"^\[(?P<version>[^\]]+)\]: (?P<url>\S+)\s*$", flags=re.MULTILINE
)
SEMVER: re.Pattern[str] = re.compile(pattern=r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
CATEGORIES = frozenset(
    {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
)
# [project] ... version = "1.2.0", read without tomllib, which Python 3.9 and 3.10 lack:
# the lines after [project] up to the next table, whose header starts a line with [
PROJECT_VERSION: re.Pattern[str] = re.compile(
    pattern=r"^\[project\][^\n]*\n(?:(?!\[)[^\n]*\n)*?version\s*=\s*[\"'](?P<version>[^\"']+)[\"']",
    flags=re.MULTILINE,
)
USAGE = (
    "usage: python3 tools/changelog.py check\n"
    "       python3 tools/changelog.py notes X.Y.Z\n"
    "       python3 tools/changelog.py release-check X.Y.Z\n"
)


def sections(text: str) -> list[tuple[str, str | None, str]]:
    """(version, date, body) for every "## [version] - date" section, in file order."""
    matches: list[re.Match[str]] = list(SECTION.finditer(string=text))
    out: list[tuple[str, str | None, str]] = []
    for index, match in enumerate(matches):
        end: int = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body: str = text[match.end() : end]
        links: re.Match[str] | None = LINK.search(string=body)
        if links:
            body = body[: links.start()]
        out.append((match["version"], match["date"], body.strip()))
    return out


def notes(text: str, version: str) -> str:
    """The body of the section of a version; ValueError when it is missing or empty."""
    version = version.removeprefix("v")
    for name, _date, body in sections(text=text):
        if name == version:
            if not body:
                raise ValueError(f"the section of {version} is empty")
            return body + "\n"
    raise ValueError(
        f"no section for {version} in CHANGELOG.md; add '## [{version}] - YYYY-MM-DD' first"
    )


def semver_key(version: str) -> tuple[int, ...]:
    """1.10.0 sorts after 1.9.0."""
    return tuple(
        int(part) for part in version.split(sep="-", maxsplit=1)[0].split(sep=".")
    )


def expected_link_suffixes(versions: list[str]) -> dict[str, str]:
    """What each link reference must end with: a comparison with the previous release's tag."""
    if not versions:
        return {}
    expected: dict[str, str] = {"Unreleased": f"/compare/v{versions[0]}...HEAD"}
    for index in range(1, len(versions)):
        newer, older = versions[index - 1], versions[index]
        expected[newer] = f"/compare/v{older}...v{newer}"
    expected[versions[-1]] = f"/releases/tag/v{versions[-1]}"
    return expected


def is_a_date(text: str) -> bool:
    """2026-02-30 is not a date."""
    try:
        dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def release_problems(releases: list[tuple[str, str | None, str]]) -> list[str]:
    """What is wrong with the sections of the releases, each on its own."""
    issues: list[str] = []
    for version, date, body in releases:
        if not SEMVER.match(string=version):
            issues.append(f"[{version}] is not a semantic version")
        if date is None:
            issues.append(f"[{version}] has no date (## [{version}] - YYYY-MM-DD)")
        elif not is_a_date(text=date):
            issues.append(f"[{version}] has a date that does not exist: {date}")
        if not ENTRY.search(string=body):
            issues.append(f"[{version}] has no entry: a release lists what it changes")
    return issues


def problems(text: str) -> list[str]:
    """Every way the changelog departs from Keep a Changelog, as the release relies on it."""
    found: list[tuple[str, str | None, str]] = sections(text=text)
    # a heading that misses the format would be read as text of the section above it
    issues: list[str] = [
        f"'{heading.strip()}' is not the heading of a section: ## [X.Y.Z] - YYYY-MM-DD"
        for heading in HEADING.findall(string=text)
        if not SECTION.match(string=heading)
    ]
    if not found or found[0][0] != "Unreleased":
        issues.append("the first section must be '## [Unreleased]'")
    releases = [section for section in found if section[0] != "Unreleased"]
    issues.extend(release_problems(releases=releases))
    versions: list[str] = [
        version for version, _, _ in releases if SEMVER.match(string=version)
    ]
    if versions != sorted(versions, key=semver_key, reverse=True):
        issues.append("releases must be listed from the newest to the oldest")
    links: dict[str, str] = {
        match["version"]: match["url"] for match in LINK.finditer(string=text)
    }
    expected: dict[str, str] = expected_link_suffixes(versions=versions)
    for version, _date, body in found:
        if version not in links:
            issues.append(
                f"[{version}] has no link reference at the bottom of the file"
            )
        elif version in expected and not links[version].endswith(expected[version]):
            issues.append(f"[{version}] link should end with {expected[version]}")
        issues.extend(
            f"[{version}] unknown category '### {heading}'; use one of {sorted(CATEGORIES)}"
            for heading in re.findall(
                pattern=r"^### (.+)$", string=body, flags=re.MULTILINE
            )
            if heading.strip() not in CATEGORIES
        )
    return issues


def project_version(root: Path) -> tuple[str, str]:
    """(manifest, version) of the project; ValueError when no manifest names one."""
    for name in MANIFESTS:
        path: Path = root / name
        if not path.is_file():
            continue
        text: str = path.read_text(encoding="utf-8")
        if name == "package.json":
            version: object = json.loads(text).get("version")
            if isinstance(version, str):
                return name, version
            continue
        found: str | None = toml_version(text=text)
        if found:
            return name, found
    raise ValueError(f"no version in {' or '.join(MANIFESTS)}")


def builds_package(root: Path, manifest: str) -> bool:
    """Whether the manifest describes a package that others install."""
    text: str = (root / manifest).read_text(encoding="utf-8")
    if manifest == "package.json":
        return json.loads(text).get("private") is not True
    return re.search(r"^\[build-system\]", text, flags=re.MULTILINE) is not None


def toml_version(text: str) -> str | None:
    """[project] version of pyproject.toml: with tomllib from Python 3.11, else by pattern."""
    if importlib.util.find_spec("tomllib") is None:  # Python 3.9 and 3.10
        match: re.Match[str] | None = PROJECT_VERSION.search(string=text)
        return match["version"] if match else None
    data: dict[str, object] = importlib.import_module("tomllib").loads(text)
    project: object = data.get("project")
    version: object = project.get("version") if isinstance(project, dict) else None
    return version if isinstance(version, str) else None


def git(*args: str) -> subprocess.CompletedProcess[str]:
    """Run git in the repository, without a shell."""
    executable: str | None = shutil.which("git")
    if executable is None:
        raise ValueError("git is not installed")
    return subprocess.run(
        args=[executable, *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


def release_check(version: str) -> list[str]:
    """Why HEAD cannot be tagged v<version>, or nothing when it can.

    The manifest and the changelog are read in the folder, and a tag names HEAD: they
    have to be committed as they stand, or the answer is about a commit nobody made.
    """
    version = version.removeprefix("v")
    try:
        manifest, current = project_version(root=ROOT)
    except ValueError as error:
        return [str(error)]
    issues: list[str] = []
    if git("diff", "--quiet", "HEAD", "--", manifest, CHANGELOG.name).returncode != 0:
        issues.append(f"{manifest} or CHANGELOG.md has changes that are not committed")
    unversioned: bool = current == UNVERSIONED and not builds_package(ROOT, manifest)
    if current != version and not unversioned:
        issues.append(f"{manifest} is at version {current}, not {version}")
    try:
        notes(text=CHANGELOG.read_text(encoding="utf-8"), version=version)
    except (OSError, ValueError) as error:
        issues.append(str(error))
    if git("merge-base", "--is-ancestor", "HEAD", DEFAULT_BRANCH).returncode != 0:
        issues.append(
            f"HEAD is not a commit of {DEFAULT_BRANCH}: a release is tagged on main"
        )
    return issues


def run(command: str, version: str | None) -> int:
    """One command of the command line; the exit status."""
    if command == "check" and version is None:
        issues: list[str] = problems(text=CHANGELOG.read_text(encoding="utf-8"))
        if issues:
            sys.stderr.write("".join(f"✗ CHANGELOG.md: {issue}\n" for issue in issues))
            return 1
        sys.stdout.write("✓ CHANGELOG.md follows Keep a Changelog\n")
        return 0
    if command == "notes" and version is not None:
        try:
            sys.stdout.write(
                notes(text=CHANGELOG.read_text(encoding="utf-8"), version=version)
            )
        except ValueError as error:
            sys.stderr.write(f"error: {error}\n")
            return 1
        return 0
    if command == "release-check" and version is not None:
        issues = release_check(version=version)
        if issues:
            sys.stderr.write("".join(f"✗ {issue}\n" for issue in issues))
            return 1
        sys.stdout.write(f"✓ HEAD can be tagged v{version.removeprefix('v')}\n")
        return 0
    sys.stderr.write(USAGE)
    return 2


def main(argv: list[str] | None = None) -> int:
    """The command line: check, notes X.Y.Z or release-check X.Y.Z."""
    args: list[str] = sys.argv[1:] if argv is None else argv
    command, rest = args[:1], args[1:]
    if not command or len(rest) > 1:  # a command, and at most its version
        sys.stderr.write(USAGE)
        return 2
    try:
        return run(command=command[0], version=rest[0] if rest else None)
    except ValueError as error:  # git is not installed
        sys.stderr.write(f"✗ {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
