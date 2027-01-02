"""What the audit of repo-kanon reads: the files of a repository, its history, GitHub.

The half of the audit that knows the formats: YAML, TOML, Markdown, a Makefile, the workflows,
the changelog, what `git` and `gh api` answer, and the class Repo, which the rules ask. audit.py,
next to this file, holds the rules and the report, and is the script to run: this file does
nothing on its own. It reads, and writes nothing.

Copied from repo-kanon into a project with audit.py, it keeps its name: tools/kanon_reader.py,
next to tools/kanon_audit.py. It needs nothing but Python 3.9 or newer and git.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import datetime as dt
import fnmatch
from functools import cached_property
import importlib
import importlib.util
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import TYPE_CHECKING
import unicodedata

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    Data = dict[str, object]
    Outcome = tuple[str, str]

# ---- what both halves use: the statuses, the limits, the patterns

PASS, FAIL, KNOWN, SKIP, MANUAL = "pass", "fail", "known", "skip", "manual"


def words(names: str) -> tuple[str, ...]:
    """Names written in one text, with a space between them."""
    return tuple(names.split())


MAX_FILE = 1024 * 1024
MAX_LISTED = 6
RECENT_COMMITS = 30
RECENT_MAIN = 20
LISTED = 100
GH_TIMEOUT = 60
OK, NO_CONTENT, FORBIDDEN, NOT_FOUND = 200, 204, 403, 404

CODE_SUFFIXES = words(".py .ts .tsx .js .mjs .cjs .go .rs .rb .java")
LOCK_FILES = words(
    "uv.lock poetry.lock pdm.lock Pipfile.lock package-lock.json pnpm-lock.yaml "
    "yarn.lock bun.lock bun.lockb"
)
TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
)
WORKFLOW_FILE = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")
VENDORED = re.compile(
    r"^(vendor|third_party|node_modules|\.claude/skills|\.agents/skills)/"
)
ENV_READ = re.compile(
    r"""os\.environ(?:\.get)?\s*[\[(]\s*["']([A-Z][A-Z0-9_]*)["']"""
    r"""|os\.getenv\(\s*["']([A-Z][A-Z0-9_]*)["']"""
    r"""|process\.env\.([A-Z][A-Z0-9_]*)|process\.env\[\s*["']([A-Z][A-Z0-9_]*)["']"""
)
# what the system, the shell, a runner of CI or a tool sets, which no .env file of a project holds
SYSTEM_ENV = re.compile(
    r"PATH|HOME|USER|LOGNAME|SHELL|PWD|TMPDIR|TE?MP|LANG|LANGUAGE|LC_[A-Z]+|TZ|HOSTNAME|DISPLAY"
    r"|WAYLAND_DISPLAY|BROWSER|EDITOR|VISUAL|PAGER|LESS|MANPAGER|XDG_[A-Z_]+|SSH_(?:AUTH_SOCK|CLIENT|CONNECTION|TTY)"
    r"|TERM|TERM_PROGRAM|COLORTERM|COLUMNS|LINES|NO_COLOR|FORCE_COLOR|CLICOLOR(?:_FORCE)?|TMUX|STY"
    r"|COMP_(?:WORDS|CWORD|LINE|POINT)|COMSPEC|WINDIR|SYSTEMROOT|SYSTEMDRIVE|(?:LOCAL)?APPDATA|PROGRAMFILES"
    r"|PROGRAMDATA|USERPROFILE|PATHEXT|WSL_DISTRO_NAME|WSL_INTEROP|(?:HTTPS?|ALL|NO|FTP)_PROXY"
    r"|SSL_CERT_(?:FILE|DIR)|SSLKEYLOGFILE|(?:CURL|REQUESTS)_CA_BUNDLE|NETRC|VIRTUAL_ENV|CONDA_PREFIX"
    r"|PYTHON[A-Z0-9]+|PYTEST_[A-Z_]+|NODE_(?:ENV|OPTIONS|PATH|V8_COVERAGE|EXTRA_CA_CERTS)|NPM_CONFIG_[A-Z_]+"
    r"|VITEST(?:_[A-Z_]+)?|JEST_WORKER_ID|CI|CONTINUOUS_INTEGRATION|RUNNER_[A-Z]+"
    r"|GITHUB_(?:ACTIONS?|ACTOR|(?:API|SERVER|GRAPHQL)_URL|(?:BASE|HEAD)_REF|ENV|EVENT_(?:NAME|PATH)|JOB|OUTPUT"
    r"|PATH|REF(?:_NAME|_TYPE)?|REPOSITORY(?:_OWNER)?|RUN_(?:ID|NUMBER|ATTEMPT)|SHA|STATE|STEP_SUMMARY"
    r"|WORKFLOW|WORKSPACE)"
    r"|VERCEL(?:_(?:ENV|TARGET_ENV|REGION|(?:BRANCH_|PROJECT_PRODUCTION_)?URL|GIT_[A-Z_]+))?"
    r"|NETLIFY|NEXT_(?:RUNTIME|PHASE)"
)
ENV_ANY = re.compile(
    r"\bos\.environ\b|\bos\.getenv\b|\bprocess\.env\b|import\.meta\.env\b"
)
# the environment handed on to a child process whole, which reads no setting by itself
ENV_PASSED = re.compile(
    r"\*\*os\.environ\b|\benv\s*=\s*os\.environ\b|\.\.\.process\.env\b"
)
WRITE_SCOPES = ("contents", "id-token", "attestations", "artifact-metadata")
# a command that uploads to a registry; pnpm takes its options before the word too (pnpm -r publish),
# and changeset and lerna publish every package of a workspace
PUBLISH_STEP = re.compile(
    r"pypa/gh-action-pypi-publish|\bnpm (?:stage )?publish\b"
    r"|\bpnpm(?: -{1,2}[\w-]+(?:[ =][^\s;|&-]\S*)?){0,6} publish\b"
    r"|\byarn npm publish\b|\b(?:changeset|lerna) publish\b|\btwine upload\b|\buv publish\b"
)
# what follows a publishing command on its line; an expression, or a command in it, can hold anything
REST_OF_COMMAND = re.compile(r"(?:[^;&|\n\\$]+|\\[\s\S]|\$(?![({]))*")
# the option with which a publishing command uploads nothing
DRY_RUN = re.compile(r"(?:^|\s)--dry-run(?:=true)?(?=\s|$|['\"])")
# a script file that a command line names: bash .github/scripts/publish.sh, tsx scripts/publishCI.ts
SCRIPT_PATH = re.compile(
    r"(?<![\w./@~$-])((?:[\w.@+-]+/){0,8}[\w.@+-]+\.(?:sh|bash|py|[cm]?[jt]s))(?![\w/-])"
)
# named for publishing: publish, ci-publish, publish:npm, release-publish, publishCI; not publish-docs
PUBLISH_NAME = re.compile(
    r"(?:(?:ci|npm|pypi|release|pkg|packages?)[:._-]?)?publish"
    r"(?:[:._-]?(?:ci|npm|pypi|release|pkg|packages?|all))?",
    flags=re.IGNORECASE,
)
REGISTRY_SECRET = re.compile(
    r"secrets\.\w*(?:NPM|PYPI|NODE_AUTH|TWINE)\w*", flags=re.IGNORECASE
)
MANY_SCRIPTS = (
    50  # the script files that the workflows and the commands are followed into
)
LONGEST_SCRIPT = 20_000  # of what is read of one command or script, in characters
MOST_CALLED = 400_000  # of all that is read of them together
DEEPEST_CALL = 6  # a command that calls a command that calls one that publishes
# the commands whose call names them: any call of tox or of nox stands for all their environments
FOLLOWED = frozenset({"make", "package.json", "just", "Taskfile", "scripts/"})
RELEASE_STEP = re.compile(
    r"\bgh release (create|upload)\b|softprops/action-gh-release|ncipollo/release-action"
)
# what a job does that has to write to the repository: a commit, a pull request, a release
WRITES_CODE = re.compile(
    RELEASE_STEP.pattern
    + r"|\bgit push\b|\bgh (?:pr|release) (?:create|edit|merge)\b|/create-pull-request@"
    r"|/git-auto-commit-action@|changesets/action@|/release-please-action@|/goreleaser-action@"
)
# the actions that prove the identity of their job: Scorecard, GitHub Pages, and the registries
# that take the token of the run for a stored one (crates.io, RubyGems, NuGet)
PROVES_IDENTITY = re.compile(
    r"ossf/scorecard-action|actions/deploy-pages|rust-lang/crates-io-auth-action"
    r"|rubygems/(?:release-gem|configure-rubygems-credentials)|nuget/login",
    flags=re.IGNORECASE,
)

# documents, in any case of letters, with the endings GitHub renders
DOCUMENT_NAME = re.compile(r"^[\w-]+(?:\.(?:md|rst|txt|adoc))?$", flags=re.IGNORECASE)
LICENSE_NAME = re.compile(
    r"^(?:(?:un)?licen[sc]e|copying)(?:-[\w.]+?)?(?:\.(?:md|rst|txt|adoc))?$",
    flags=re.IGNORECASE,
)
TEST_RUNNER = re.compile(r"\b(?:pytest|unittest|vitest|jest|mocha|ava|node --test)\b")
# what a command of a project is for: by its name, else by what it runs
ROLE_NAME = {
    "test": re.compile(r"^(?:tests?|unit|specs?|pytest)(?:$|[:._-])"),
    "lint": re.compile(
        r"^(?:lint|check|style|format|fmt|typecheck|typing)(?:$|[:._-])"
    ),
    "coverage": re.compile(r"(?:^|[:._-])cov(?:erage)?(?:$|[:._-])"),
}
ROLE_BODY = {
    "test": TEST_RUNNER,
    "lint": re.compile(
        r"\b(?:eslint|biome|oxlint|xo|standard|prettier|ruff|flake8|pylint|mypy|pyright|black"
        r"|pre-commit|prek)\b"
    ),
    "coverage": re.compile(r"--cov\b|--coverage\b|\bcoverage run\b|\b(?:c8|nyc)\b"),
}
# commands a person works with: they start the tests, but not to check them once
WORKING_COMMAND = re.compile(
    r"^(?:dev|debug|watch|start|bench|docs?|release|publish)\b"
)
NODE_RUNNERS = r"npm|pnpm|yarn|bun|nr"
# the managers of Git hooks that do in core what pre-commit does
GIT_HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "pre-push")
LEFTHOOK_FILES = ("lefthook.yml", "lefthook.yaml", ".lefthook.yml", ".lefthook.yaml")
COMMAND_NAME = re.compile(r"[\w:.@/+-]{1,80}")
LONGEST_LINE = 2000  # of a script: what follows says nothing about its commands
# the part of a line that names a tool and does not run it: it installs or prints
IDLE = re.compile(
    r"(?:^|(?<=[;|&]))\s*(?:sudo )?(?:(?:echo|printf)\b(?:[^;|&>$`]|\$(?!\())*"
    r"|(?:python[\d.]* -m )?(?:pip[\dx.]*|uv(?: tool| pip)?|poetry|pdm|conda|apt(?:-get)?|brew"
    r"|npm|pnpm|yarn(?: global)?|bun|cargo|go|gem)(?: -\S+)* (?:install|add|i|get)\b[^;|&]*)"
)
# a line of a husky hook that does nothing
IDLE_HOOK = re.compile(r"\s*(?:#.*|\. .*husky\.sh.*)?$")
STAGED = re.compile(r"\b(?:lint|nano)-staged\b")
STAGED_FILE = re.compile(
    r"^(?:\.lintstagedrc(?:\.\w+)?|(?:lint|nano)-staged\.config\.\w+)$"
)
# a task that a tool runs in every package of a monorepo: turbo run lint test, pnpm -r build
WORKSPACE_TASK = re.compile(
    r"\b(?:turbo(?: run)?|lerna run|nx (?:run-many|affected) (?:-t|--targets?)"
    r"|pnpm (?:-r|--recursive|(?:-F|--filter)[= ]\S+)(?: (?:run|--\w[\w-]*))*"
    r"|yarn workspaces (?:foreach .*?)?run)[ =](.*)"
    r"|\bnpm (?:run )?(\w\S*) (?:.* )?(?:--workspaces|-ws)\b"
)
# tox for every environment, not `tox -e lint`; and a tox that tests the source tree
TOX_ALL = re.compile(
    r"^(?!.*\binstall\b)(?!\w+\s*=\s)(?:.*\s)?tox(?!\S)(?!.*\s(?:-e|-f|-m|--?env)\b)"
)
# a command that takes the version of a tool from the lock file
LOCKED = re.compile(
    r"(?:^|&&|;)\s*(?:uv run|poetry run|pdm run|hatch run|pnpm|npm|npx|yarn|bun|bunx)\b"
)
TEST_COMMAND = re.compile(
    r"\b(?:pytest|tox|nox|vitest|jest|mocha|ava|rspec|gotestsum|gradlew?|mvnw?)\b"
    r"|\b(?:npm|pnpm|yarn|bun|deno|vp|go|cargo|hatch|just|make|rake|task|uv run|bundle exec)\b"
    r"[^\n;|&]*?\b(?:test\w*|check|ci|spec|nextest)\b"
    r"|^\s*[\w-]+ run test\w*\b",
    flags=re.MULTILINE,
)

PR_TEMPLATE = re.compile(
    r"^(?:\.github/|docs/)?pull_request_template(?:/[^/]+)?(?:\.(?:md|txt))?$",
    flags=re.IGNORECASE,
)
ISSUE_FORM = re.compile(
    r"^\.github/ISSUE_TEMPLATE/(?!config\.)[^/]+\.ya?ml$", flags=re.IGNORECASE
)
RELEASE_LEVEL = 2  # a changelog names its releases in headings of the first two levels

# Keep a Changelog, as tools/changelog.py reads it
CHANGELOG_NAME = re.compile(
    r"^(?:changelog|changes|history|news|release[-_]?notes|releases)(?:\.(?:md|rst|txt|adoc))?$",
    flags=re.IGNORECASE,
)
# "0.2.0 (3 May 2026)", "v0.2.0", "Version 0.2.0", "[0.2.0] - 2026-05-03"
RELEASE_HEADING = re.compile(
    r"^\W*(?:(?:version|release)\s+)?\[?v?(?P<version>\d+\.\d+[\w.+-]*)",
    flags=re.IGNORECASE,
)
CL_SECTION = re.compile(
    r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?\s*$", re.MULTILINE
)
CL_HEADING = re.compile(r"^## .*$", re.MULTILINE)
CL_ENTRY = re.compile(r"^- \S", re.MULTILINE)
CL_LINK = re.compile(r"^\[(?P<version>[^\]]+)\]: (?P<url>\S+)\s*$", re.MULTILINE)
SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
CL_CATEGORIES = frozenset(
    {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
)


class SettledError(Exception):
    """Ends a check early: GitHub gave no answer, or the rule does not apply."""

    def __init__(self, outcome: Outcome) -> None:
        super().__init__(*outcome)
        self.outcome: Outcome = outcome


def passed(detail: str = "") -> Outcome:
    """The rule holds."""
    return PASS, detail


def failed(detail: str) -> Outcome:
    """The rule does not hold, and why."""
    return FAIL, detail


def skipped(reason: str) -> Outcome:
    """The rule does not apply, and why."""
    return SKIP, reason


def manual(detail: str) -> Outcome:
    """A person has to look."""
    return MANUAL, detail


def plain_name(name: str) -> str:
    """CODE_OF_CONDUCT.md and code-of-conduct.rst have the same plain name."""
    stem = re.sub(r"\.(?:md|rst|txt|adoc)$", "", name, flags=re.IGNORECASE)
    return stem.lower().replace("-", "_")


def weight(problem: str) -> int:
    """How many problems one text names: the parts of "no hook a, b", the 13 of "13 commit(s)"."""
    counted = re.findall(r"\b(\d+) \w+\(s\)", problem)
    return max([1 + problem.count(", "), *map(int, counted)])


def naming(text: str, names: list[str]) -> list[str]:
    """One problem that names several things, or none: "no target lint, test"."""
    return [f"{text} {', '.join(names)}"] if names else []


def listing(items: list[str]) -> str:
    """A few items, and how many more."""
    shown = "; ".join(items[:MAX_LISTED])
    rest = sum(map(weight, items[MAX_LISTED:]))
    return f"{shown}; and {rest} more" if rest > 0 else shown


def verdict(problems: list[str], success: str = "", about: str = "") -> Outcome:
    """Failed with the problems, after a word about them, or passed."""
    return failed(about + listing(problems)) if problems else passed(success)


# ---- YAML


TOO_DEEP = "nested too deep to read"
TOO_LONG = "too long to read, with its aliases written out"
YAML_VALUES = 200_000  # a hostile file repeats an alias in an alias, without end


def as_dict(value: object) -> Data:
    """A mapping, or an empty one."""
    return (
        {str(key): item for key, item in value.items()}
        if isinstance(value, dict)
        else {}
    )


def as_list(value: object) -> list[object]:
    """A sequence; a scalar becomes a sequence of one."""
    if value is None:
        return []
    return list(value) if isinstance(value, list) else [value]


def dicts(value: object) -> list[Data]:
    """The mappings of a sequence."""
    return [as_dict(item) for item in as_list(value)]


def texts(value: object) -> list[str]:
    """The scalars of a sequence, as texts."""
    return [text_of(item) for item in as_list(value)]


def text_of(value: object) -> str:
    """A scalar as text; nothing as an empty text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


YAML_KEY = re.compile(
    r"""^(?P<key>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s"'#\[\]{}&*!|>%@`,][^#]*?)\s*:(?:[ \t]+|$)(?P<rest>.*)$"""
)

YAML_NODE = re.compile(r"(?P<mark>[&*])(?P<name>[^\s,\[\]{}]+)(?:\s+(?P<rest>.*))?$")


def is_item(text: str) -> bool:
    """A line that starts an item of a sequence."""
    return text == "-" or text.startswith("- ")


def strip_comment(text: str) -> str:
    """A plain scalar without its comment."""
    if text.startswith("#"):
        return ""
    cut = text.find(" #")
    return (text[:cut] if cut >= 0 else text).strip()


def yaml_scalar(text: str) -> object:
    """A scalar: quoted text, true, false, null, a whole number or plain text."""
    value = text.strip()
    if not value:
        return None
    if len(value) > 1 and value[0] == '"' and value[-1] == '"':
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    if len(value) > 1 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    lower = value.lower()
    if lower in {"true", "false"}:
        return lower == "true"
    if lower in {"null", "~"}:
        return None
    if re.fullmatch(pattern=r"[-+]?\d+", string=value):
        return int(value)
    return value


def skip_spaces(text: str, index: int) -> int:
    """The index of the next character that is not a space."""
    while index < len(text) and text[index] in " \t":
        index += 1
    return index


def flow_plain(text: str, index: int) -> tuple[object, int]:
    """A plain scalar inside a flow collection."""
    end = index
    while end < len(text) and text[end] not in ",]}":
        if text[end] == ":" and (end + 1 >= len(text) or text[end + 1] in " ,]}"):
            break
        end += 1
    return yaml_scalar(text[index:end]), end


def flow_quoted(text: str, index: int) -> tuple[object, int]:
    """A quoted scalar inside a flow collection."""
    quote = text[index]
    end = index + 1
    while end < len(text):
        if quote == '"' and text[end] == "\\":
            end += 2
            continue
        if text[end] == quote:
            if quote == "'" and end + 1 < len(text) and text[end + 1] == "'":
                end += 2
                continue
            break
        end += 1
    return yaml_scalar(text[index : end + 1]), end + 1


def flow_value(text: str, index: int) -> tuple[object, int]:
    """One value of a flow collection: [a, b], {a: b}, a quoted or a plain scalar."""
    index = skip_spaces(text, index)
    if index >= len(text):
        return None, index
    if text[index] in "[{":
        closing = "]" if text[index] == "[" else "}"
        items: list[object] = []
        mapping: Data = {}
        index += 1
        while True:
            index = skip_spaces(text, index)
            if index >= len(text) or text[index] == closing:
                return (items if closing == "]" else mapping), index + 1
            if text[index] == ",":
                index += 1
                continue
            start = index
            item, index = flow_value(text, index)
            index = skip_spaces(text, index)
            pair = index < len(text) and text[index] == ":"
            value: object = None
            if pair:
                value, index = flow_value(text, index + 1)
            if index == start:
                index += 1  # a bracket that closes nothing
            elif closing == "}":
                mapping[text_of(item)] = value
            else:  # [a: b] holds a mapping of one key
                items.append({text_of(item): value} if pair else item)
    if text[index] in "\"'":
        return flow_quoted(text, index)
    return flow_plain(text, index)


def still_open(text: str, depth: int = 0, quote: str = "") -> tuple[str, int, str]:
    """A line of a flow value without its comment, its open brackets and its open quote."""
    before = " "
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
        elif quote:
            escaped = char == "\\" and quote == '"'
            quote = "" if char == quote else quote
        elif char in "\"'" and before in " [{,:'":  # not the one of a word: [don't]
            quote = char
        elif char == "#" and before == " ":
            return text[:index], depth, quote
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        before = char
    return text, depth, quote


class YamlReader:
    """The subset of YAML that workflows and configuration files use.

    Block mappings and sequences, flow collections over one line or a few, quoted and plain
    scalars, block scalars, anchors and aliases outside a flow collection, merge keys. Not
    tags or several documents: what it cannot read comes back as text.
    """

    def __init__(self, text: str) -> None:
        self.lines: list[str] = [
            line.rstrip() for line in text.expandtabs(2).splitlines()
        ]
        self.pos: int = 0
        self.values: int = 0
        # a value, and how many values it holds
        self.anchors: dict[str, tuple[object, int]] = {}

    def document(self) -> object:
        """The value of the whole document; ValueError when it is too deep or too long."""
        head = self.peek()
        try:
            return None if head is None else self.block(indent=head[0])
        except RecursionError:
            raise ValueError(TOO_DEEP) from None

    def peek(self) -> tuple[int, str] | None:
        """The indent and the text of the next line that holds something."""
        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            stripped = line.strip()
            if (
                stripped
                and not stripped.startswith("#")
                and stripped not in {"---", "..."}
            ):
                return len(line) - len(line.lstrip(" ")), stripped
            self.pos += 1
        return None

    def block(self, indent: int) -> object:
        """A mapping, a sequence or a scalar that starts at this indent."""
        head = self.peek()
        if head is None:
            return None
        if is_item(head[1]):
            return self.sequence(indent=indent)
        if YAML_KEY.match(head[1]):
            return self.mapping(indent=indent)
        self.pos += 1
        return self.value(rest=head[1], indent=indent - 1)

    def mapping(self, indent: int) -> Data:
        """The keys at this indent."""
        result: Data = {}
        while (
            (head := self.peek()) is not None
            and head[0] == indent
            and not is_item(head[1])
        ):
            match = YAML_KEY.match(head[1])
            if match is None:
                break
            self.pos += 1
            result[text_of(yaml_scalar(match["key"]))] = self.value(
                rest=match["rest"], indent=indent
            )
        merged = result.pop("<<", None)
        return {**merged, **result} if isinstance(merged, dict) else result

    def sequence(self, indent: int) -> list[object]:
        """The items at this indent."""
        items: list[object] = []
        while (
            (head := self.peek()) is not None and head[0] == indent and is_item(head[1])
        ):
            rest = head[1][1:].lstrip()
            if YAML_KEY.match(rest) or is_item(rest):
                column = indent + len(head[1]) - len(rest)
                self.lines[self.pos] = (
                    " " * column + rest
                )  # the item read as a block of its own
                items.append(self.block(indent=column))
            else:
                self.pos += 1
                items.append(self.value(rest=rest, indent=indent))
        return items

    def value(self, rest: str, indent: int) -> object:
        """The value after a key or a dash, which may go on over the next lines."""
        text = rest.strip()
        self.values += 1
        if self.values > YAML_VALUES:
            raise ValueError(TOO_LONG)
        if node := YAML_NODE.match(text):
            before = self.values
            if node["mark"] == "*":
                value, count = self.anchors.get(node["name"], (text, 0))
                self.values += count
            else:
                value = self.value(rest=node["rest"] or "", indent=indent)
                self.anchors[node["name"]] = value, self.values - before
            return value
        if not text or text.startswith("#"):
            head = self.peek()
            if head is not None and head[0] > indent:
                return self.block(indent=head[0])
            if head is not None and head[0] == indent and is_item(head[1]):
                return self.sequence(indent=indent)
            return None
        if text[0] in "|>":
            return self.block_scalar(indent=indent)
        if text[0] in "[{\"'":
            text, depth, quote = still_open(text)
            parts = [text]
            while (depth > 0 or quote) and self.pos < len(self.lines):
                line = self.lines[self.pos].strip()
                text, depth, quote = still_open(line, depth, quote)
                parts.append(text)
                self.pos += 1
            return flow_value(" ".join(parts), index=0)[0]
        parts = [strip_comment(text)]
        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            stripped = line.strip()
            if (
                not stripped
                or stripped.startswith("#")
                or len(line) - len(line.lstrip(" ")) <= indent
            ):
                break
            if YAML_KEY.match(stripped) or is_item(stripped):
                break
            parts.append(strip_comment(stripped))
            self.pos += 1
        return yaml_scalar(" ".join(parts))

    def block_scalar(self, indent: int) -> str:
        """The lines of a | or > scalar, without their common indent."""
        kept: list[str] = []
        block_indent: int | None = None
        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            if line.strip():
                current = len(line) - len(line.lstrip(" "))
                if current <= indent or (
                    block_indent is not None and current < block_indent
                ):
                    break
                block_indent = current if block_indent is None else block_indent
                kept.append(line[block_indent:])
            else:
                kept.append("")
            self.pos += 1
        while kept and not kept[-1]:
            kept.pop()
        return "\n".join(kept)


# ---- TOML

TOML_TABLE = re.compile(r"^\[\s*([^\[\]]+?)\s*\]\s*(?:#.*)?$")
TOML_KEY = re.compile(r"""^([A-Za-z0-9_."' -]+?)\s*=\s*(.*)$""")


def toml_uncomment(line: str) -> str:
    """A line of TOML without its comment."""
    quote = ""
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
        elif quote:
            escaped = char == "\\" and quote == '"'
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char == "#":
            return line[:index].rstrip()
    return line.rstrip()


def toml_value(text: str) -> object:
    """A value of the TOML that pyproject.toml uses: text, a boolean, a number, a list of texts."""
    value = text.strip()
    if value.startswith("["):
        return [
            first or second
            for first, second in re.findall(r'"([^"]*)"|\'([^\']*)\'', value)
        ]
    if value[:1] in {'"', "'"}:
        try:
            return json.loads(value)  # the escapes of "a \"b\"" are those of JSON
        except ValueError:
            return value[1:-1] if len(value) > 1 else ""
    if value in {"true", "false"}:
        return value == "true"
    return int(value) if re.fullmatch(pattern=r"[-+]?\d+", string=value) else value


def toml_fallback(text: str) -> Data:
    """The tables and simple keys of a TOML file, for Python 3.9 and 3.10, which lack tomllib."""
    root: Data = {}
    table: Data = root
    raw = text.splitlines()
    lines = [toml_uncomment(line).strip() for line in raw]
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        header = TOML_TABLE.match(line)
        if line.startswith("[["):
            table = {}  # an array of tables: not needed here
        elif header:
            table = toml_path(root, header[1])
        elif match := TOML_KEY.match(line):
            value = match[2]
            keys = [key.strip().strip("\"'") for key in match[1].split(".")]
            target = toml_path(table, ".".join(keys[:-1]))
            if value[:3] in {'"""', "'''"}:
                # a text of several lines: what looks like a table in it is none
                rest = "\n".join([raw[index - 1].split(value[:3], 1)[1], *raw[index:]])
                held = rest.partition(value[:3])[0]
                index += held.count("\n")
                target[keys[-1]] = held.removeprefix("\n")
                continue
            rows = [value]
            depth = value.count("[") - value.count("]")
            while value[:1] in {"[", "{"} and depth > 0 and index < len(lines):
                rows.append(lines[index])
                depth += rows[-1].count("[") - rows[-1].count("]")
                index += 1
            target[keys[-1]] = toml_value(" ".join(rows))
    return root


def toml_path(root: Data, dotted: str) -> Data:
    """The table at a dotted path, created when missing."""
    table: Data = root
    for raw in filter(None, dotted.split(".")):
        key = raw.strip().strip("\"'")
        child: object = table.get(key)
        if not isinstance(child, dict):
            child = {}
            table[key] = child
        table = child
    return table


def parse_toml(text: str) -> Data:
    """A TOML document: with tomllib from Python 3.11, else with toml_fallback.

    ValueError (tomllib.TOMLDecodeError) when the document is not valid TOML.
    """
    if not text:
        return {}
    if text[0] == "\ufeff":
        raise ValueError("it starts with a byte order mark")
    if importlib.util.find_spec("tomllib") is None:
        return toml_fallback(text)
    try:
        return as_dict(importlib.import_module("tomllib").loads(text))
    except RecursionError:
        raise ValueError(TOO_DEEP) from None


def load_toml(text: str) -> Data:
    """A TOML document, or nothing when it is not valid."""
    try:
        return parse_toml(text)
    except ValueError:
        return {}


def dig(data: object, *keys: str) -> object:
    """A value deep in nested mappings, or None."""
    for key in keys:
        data = as_dict(data).get(key)
    return data


def said(data: object, *keys: str) -> str:
    """The text found under a path of keys, or an empty one."""
    return text_of(dig(data, *keys))


# ---- Markdown

FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
ATX = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
INLINE_LINK = re.compile(
    r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)"
)
REFERENCE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)")
HTML_LINK = re.compile(r"""\b(?:href|src)\s*=\s*["']([^"']+)["']""")
HTML_ANCHOR = re.compile(r"""\b(?:id|name)\s*=\s*["']([^"']+)["']""")
CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1")


def without_comments(text: str) -> str:
    """The text with its HTML comments blanked, the lines kept."""
    return re.sub(
        pattern=r"<!--.*?-->",
        repl=lambda match: "\n" * match.group(0).count("\n"),
        string=text,
        flags=re.DOTALL,
    )


def prose_lines(text: str) -> Iterator[tuple[int, str]]:
    """(number, line) of the lines outside fenced code blocks."""
    fence = ""
    for number, line in enumerate(without_comments(text).splitlines(), start=1):
        opening = FENCE.match(line)
        if fence:
            if opening and opening[1][0] == fence[0] and len(opening[1]) >= len(fence):
                fence = ""
            continue
        if opening:
            fence = opening[1]
            continue
        yield number, line


def code_texts(text: str) -> list[str]:
    """The inline code spans and the fenced blocks of a document."""
    found: list[str] = []
    fence = ""
    block: list[str] = []
    for line in text.splitlines():
        opening = FENCE.match(line)
        if fence:
            if opening and opening[1][0] == fence[0] and len(opening[1]) >= len(fence):
                found.append("\n".join(block))
                fence, block = "", []
            else:
                block.append(line)
            continue
        if opening:
            fence = opening[1]
            continue
        found.extend(match.group(0).strip("`") for match in CODE_SPAN.finditer(line))
    return found


def setext_title(text: str) -> bool:
    """A line that a line of = or - under it turns into a heading."""
    stripped = text.strip()
    return (
        bool(stripped)
        and not is_item(stripped)
        and not stripped.startswith(("#", ">", "|"))
    )


def headings(text: str) -> list[tuple[int, int, str]]:
    """(line, level, text) of every heading, ATX or setext."""
    found: list[tuple[int, int, str]] = []
    previous: tuple[int, str] | None = None
    for number, line in prose_lines(text):
        atx = ATX.match(line)
        if atx:
            found.append((number, len(atx[1]), atx[2]))
        elif (
            previous
            and setext_title(previous[1])
            and re.fullmatch(r"\s{0,3}(=+|-+)\s*", line)
        ):
            found.append((previous[0], 1 if "=" in line else 2, previous[1].strip()))
        previous = (number, line)
    return found


def slugify(heading: str) -> str:
    """The anchor GitHub gives to a heading: lower case, letters, numbers, - and _ kept."""
    text = re.sub(pattern=r"!?\[([^\]]*)\]\([^)]*\)", repl=r"\1", string=heading)
    text = re.sub(pattern=r"<[^>]+>", repl="", string=text)
    text = re.sub(pattern=r"(?<!\w)_(\S(?:.*?\S)?)_(?!\w)", repl=r"\1", string=text)
    kept = [
        char
        for char in text.lower()
        if char in " -"
        or unicodedata.category(char)[0] in "LMN"
        or unicodedata.category(char) == "Pc"
    ]
    return "".join(kept).replace(" ", "-")


def anchors(text: str) -> set[str]:
    """Every anchor of a document: its headings, with -1, -2 for repeats, and HTML ids."""
    seen: dict[str, int] = {}
    found: set[str] = set()
    for _, _, heading in headings(text):
        base = slugify(heading)
        candidate = base
        while candidate in seen:
            seen[base] += 1
            candidate = f"{base}-{seen[base]}"
        seen[candidate] = 0
        found.add(candidate)
    found.update(match.lower() for match in HTML_ANCHOR.findall(text))
    return found


def links(text: str) -> Iterator[tuple[int, str]]:
    """(line, target) of every link and image of a document, outside code."""
    for number, line in prose_lines(text):
        visible = CODE_SPAN.sub("", line)
        for pattern in (INLINE_LINK, HTML_LINK):
            for target in pattern.findall(visible):
                yield number, target
        reference = REFERENCE.match(visible)
        if reference:
            yield number, reference[1]


# ---- Makefile


@dataclass
class MakeTarget:
    """A target of the Makefile."""

    prerequisites: list[str] = field(default_factory=list)
    description: str = ""
    recipe: list[str] = field(default_factory=list)


@dataclass
class Makefile:
    """The targets of a Makefile, its .PHONY list and the target `make` alone runs."""

    targets: dict[str, MakeTarget] = field(default_factory=dict)
    phony: set[str] = field(default_factory=set)
    default: str | None = None
    variables: dict[str, str] = field(default_factory=dict)


MAKE_VARIABLE = re.compile(
    r"^(?:override\s+|export\s+)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*(?P<op>:{1,3}|\?|\+|!)?=\s*(?P<value>.*)$"
)
MAKE_REFERENCE = re.compile(r"\$[({]([A-Za-z_][A-Za-z0-9_]*)[)}]")


def expand_make(text: str, variables: dict[str, str]) -> str:
    """A line with the simple variables of the Makefile replaced by their values."""
    for _ in range(5):
        expanded = MAKE_REFERENCE.sub(
            lambda match: variables.get(match[1], match[0]), text
        )
        if expanded == text:
            break
        text = expanded
    return text


MAKE_RULE = re.compile(
    r"^(?P<names>[^\s:=#][^:=#]*?)\s*:(?![:=])(?P<rest>[^#]*?)\s*(?:##\s*(?P<description>.*))?$"
)


def parse_makefile(text: str) -> Makefile:
    """The targets of a Makefile, read line by line."""
    result = Makefile()
    first: str | None = None
    current: list[str] = []
    for line in re.sub(pattern=r"\\\n", repl=" ", string=text).splitlines():
        if line.startswith("\t"):
            for name in current:
                result.targets[name].recipe.append(line.strip())
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        default = re.match(r"^\.DEFAULT_GOAL\s*:?=\s*(\S+)", line)
        match = MAKE_RULE.match(line)
        variable = MAKE_VARIABLE.match(line)
        current = []
        if default:
            result.default = default[1]
        elif variable and not match:
            value = variable["value"].split(" #")[0].strip()
            if variable["op"] == "+":
                value = f"{result.variables.get(variable['name'], '')} {value}".strip()
            if variable["op"] != "?" or variable["name"] not in result.variables:
                result.variables[variable["name"]] = value
        elif match and not re.search(r"[:?+!]?=", match["rest"]):
            names = match["names"].split()
            prerequisites = match["rest"].split()
            if names == [".PHONY"]:
                result.phony.update(prerequisites)
            elif not names[0].startswith("."):
                first = first or names[0]
                for name in names:
                    target: MakeTarget = result.targets.setdefault(name, MakeTarget())
                    target.prerequisites.extend(prerequisites)
                    target.description = (
                        target.description or (match["description"] or "").strip()
                    )
                current = names
    result.default = result.default or first
    for target in result.targets.values():
        target.recipe = [expand_make(line, result.variables) for line in target.recipe]
    return result


def make_calls(text: str) -> list[str]:
    """The targets that command lines run with make: `make lint test`, `x && make check`.

    make counts only where a command starts, so that prose in a code block (a tree of
    files: "the files that make the schema") names no target.
    """
    found: list[str] = []
    for line in text.replace("$(MAKE)", "make").splitlines():
        for command in re.split(r"&&|\|\||[;|()`]", line.split(" #")[0]):
            words = command.strip().removeprefix("$ ").split()
            while words and re.fullmatch(r"[A-Z_][A-Z0-9_]*=\S*", words[0]):
                words.pop(0)  # VERSION=1.0.0 make release-check
            if not words or words[0] not in {"make", "gmake"}:
                continue
            for word in words[1:]:
                if not re.fullmatch(r"[a-z][a-z0-9_-]*", word):
                    break
                found.append(word)
    return found


@dataclass(frozen=True)
class Called:
    """What a workflow can call in the project: a command of it, or a script file."""

    how: str  # make publish, pnpm run ci-publish, scripts/publish.sh
    call: re.Pattern[str]  # the pattern of a call of it
    body: str  # what it runs
    named: bool  # its name says that it publishes


def uploads(text: str) -> bool:
    """Whether a text holds a publishing command that uploads: with --dry-run it is a rehearsal."""
    at = 0
    while True:
        match = PUBLISH_STEP.search(text, at)
        if not match:
            return False
        rest = REST_OF_COMMAND.match(text, match.end())
        after = rest[0] if rest else ""
        command = re.split(r"\s#", match[0] + after, maxsplit=1)[0]
        if not DRY_RUN.search(command):
            return True
        at = match.end() + len(after)


def searchable(value: object) -> str:
    """A piece of YAML or TOML as JSON with its line breaks: a pattern finds the start of a line."""
    return json.dumps(value).replace("\\n", "\n")


def texts_in(value: object) -> list[str]:
    """Every text that a piece of YAML holds, at any depth: the names and the commands of a job."""
    found: list[str] = []
    left = [value]
    while left:
        item = left.pop()
        if isinstance(item, dict):
            left += item.values()
        elif isinstance(item, list):
            left += item
        elif isinstance(item, str):
            found.append(item)
    return found


def command_text(text: str) -> str:
    """The lines of a script without their comments, and without what only installs or prints."""
    lines: list[str] = []
    for raw in re.sub(r"\\\r?\n", " ", text.replace("$(MAKE)", "make")).splitlines():
        line = " ".join(re.sub(r"(?:^|\s)#.*", "", raw).split())[:LONGEST_LINE]
        lines.append(IDLE.sub("", line))
    return "\n".join(line for line in lines if line)


def commands_of(job: Data) -> list[str]:
    """What the steps of a job run, and the texts they hand to an action: some take a command."""
    found: list[str] = []
    for step in dicts(job.get("steps")):
        found.append(text_of(step.get("run")))
        found += [
            value
            for value in as_dict(step.get("with")).values()
            if isinstance(value, str)
        ]
    return [command_text(text) for text in found if text]


@dataclass(frozen=True)
class Command:
    """One command a project offers: `make test`, `npm run test`, `just test`, tox, scripts/test."""

    runner: str
    name: str
    how: str  # as a person types it
    call: str  # the pattern of a call of it
    body: str = ""  # what it runs

    def does(self, role: str) -> bool:
        """Whether it tests, lints or measures the coverage."""
        if ROLE_NAME[role].search(self.name):
            return True
        return not WORKING_COMMAND.match(self.name) and bool(
            ROLE_BODY[role].search(self.body)
        )


def just_recipes(text: str) -> dict[str, str]:
    """The public recipes of a justfile and their lines."""
    found: dict[str, str] = {}
    name = ""
    for line in text.splitlines():
        header = re.match(
            r"^@?(?P<name>[A-Za-z][\w-]*)(?:\s[^:]*)?:(?!=)(?P<after>.*)$", line
        )
        if header:
            name = header["name"]
            found[name] = header["after"]
        elif line.strip() and not line[0].isspace():
            name = ""  # a setting, a comment, a private recipe
        elif name and line.strip():
            found[name] += f"\n{line.strip()}"
    return found


def nox_sessions(text: str) -> dict[str, str]:
    """The sessions of a noxfile and their code."""
    parts = re.split(r"^@nox\.session", text, flags=re.MULTILINE)[1:]
    return {
        match[1]: part
        for part in parts
        if (match := re.search(r"^def (\w+)\(", part, flags=re.MULTILINE))
    }


# ---- workflows


def triggers(workflow: Data) -> Data:
    """The `on` of a workflow, as a mapping of event to its filters."""
    value: object = workflow.get("on")
    if isinstance(value, str):
        return {value: None}
    if isinstance(value, list):
        return {text_of(event): None for event in value}
    return as_dict(value)


def jobs_of(workflow: Data) -> dict[str, Data]:
    """The jobs of a workflow by their id."""
    return {name: as_dict(job) for name, job in as_dict(workflow.get("jobs")).items()}


def steps_of(workflow: Data) -> list[tuple[str, Data]]:
    """(job id, step) of every step of a workflow."""
    return [
        (name, as_dict(step))
        for name, job in jobs_of(workflow).items()
        for step in as_list(job.get("steps"))
    ]


def step_label(job: str, step: Data) -> str:
    """How a report names a step."""
    return f"{job}: {text_of(step.get('name') or step.get('uses') or 'a step')}"


def permissions_of(holder: Data) -> dict[str, str]:
    """The permissions a workflow or a job asks for; write-all as every scope."""
    value: object = holder.get("permissions")
    if isinstance(value, str):
        level = "write" if value == "write-all" else "read"
        return dict.fromkeys(WRITE_SCOPES, level)
    return {key: text_of(item) for key, item in as_dict(value).items()}


def job_name(job_id: str, job: Data) -> str:
    """The name of a job as a status check sees it."""
    return said(job, "name") or job_id


# ---- Keep a Changelog


def changelog_sections(text: str) -> list[tuple[str, str | None, str]]:
    """(version, date, body) for every "## [version] - date" section."""
    matches: list[re.Match[str]] = list(CL_SECTION.finditer(text))
    found: list[tuple[str, str | None, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end() : end]
        reference = CL_LINK.search(body)
        found.append(
            (
                match["version"],
                match["date"],
                body[: reference.start()] if reference else body,
            )
        )
    return found


def released_versions(text: str) -> list[str]:
    """The versions a changelog names in its headings, in its order, whatever their form."""
    found = [version for version, _, _ in changelog_sections(text)]
    if any(version != "Unreleased" for version in found):
        return [version for version in found if version != "Unreleased"]
    return [
        match["version"]
        for _, level, heading in headings(text)
        if level <= RELEASE_LEVEL and (match := RELEASE_HEADING.match(heading))
    ]


def release_key(version: str) -> tuple[int, ...]:
    """The numbers at the start of a version: v9.0.0.dev reads (9, 0, 0)."""
    numbers = re.match(r"v?(\d+(?:\.\d+)*)", version)
    return tuple(int(part) for part in numbers[1].split(".")) if numbers else ()


def semver_key(version: str) -> tuple[int, ...]:
    """1.10.0 sorts after 1.9.0."""
    return tuple(int(part) for part in version.split("-", maxsplit=1)[0].split("."))


def is_a_date(text: str) -> bool:
    """2026-02-30 is not a date."""
    try:
        dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def changelog_problems(text: str) -> list[str]:
    """Every way the changelog departs from Keep a Changelog."""
    found = changelog_sections(text)
    issues = [
        f"'{heading.strip()}' is not a section heading (## [X.Y.Z] - YYYY-MM-DD)"
        for heading in CL_HEADING.findall(text)
        if not CL_SECTION.match(heading)
    ]
    if not found or found[0][0] != "Unreleased":
        issues.append("the first section is not '## [Unreleased]'")
    releases = [section for section in found if section[0] != "Unreleased"]
    for version, date, body in releases:
        if not SEMVER.match(version):
            issues.append(f"[{version}] is not a semantic version")
        if date is None or not is_a_date(date):
            issues.append(f"[{version}] has no valid date")
        if not CL_ENTRY.search(body):
            issues.append(f"[{version}] has no entry")
    versions = [version for version, _, _ in releases if SEMVER.match(version)]
    if versions != sorted(versions, key=semver_key, reverse=True):
        issues.append("the releases are not listed from the newest to the oldest")
    references = {match["version"] for match in CL_LINK.finditer(text)}
    issues.extend(
        f"[{version}] has no link at the bottom"
        for version, _, _ in found
        if version not in references
    )
    for version, _, body in found:
        issues.extend(
            f"[{version}] unknown category '### {name}'"
            for name in re.findall(r"^### (.+)$", body, flags=re.MULTILINE)
            if name.strip() not in CL_CATEGORIES
        )
    return issues


# ---- GitHub


class GitHub:
    """Read-only requests to GitHub through the gh command line."""

    def __init__(self, name: str, root: Path) -> None:
        self.name = name
        self.owner = name.partition("/")[0]
        self.root = root
        self._cache: dict[tuple[str, ...], tuple[int, object]] = {}

    def run(self, *args: str) -> tuple[int, object]:
        """(HTTP status, JSON) of a gh command; status 0 when gh could not answer."""
        if args in self._cache:
            return self._cache[args]
        executable = tool("gh")
        if executable is None:
            return 0, "gh is not installed"
        try:
            result = subprocess.run(
                [executable, *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
                timeout=GH_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return 0, "gh did not answer in time"
        answer: tuple[int, object]
        if result.returncode != 0:
            status = re.search(r"HTTP (\d{3})", result.stderr)
            answer = (int(status[1]) if status else 0, result.stderr.strip())
        elif not result.stdout.strip():
            answer = (NO_CONTENT, None)
        else:
            try:
                answer = (OK, json.loads(result.stdout))
            except ValueError:
                answer = (OK, result.stdout.strip())
        self._cache[args] = answer
        return answer

    def get(self, suffix: str = "") -> tuple[int, object]:
        """GET repos/OWNER/REPO/<suffix>."""
        path = f"repos/{self.name}" + (f"/{suffix}" if suffix else "")
        return self.run("api", "--method", "GET", path)


def is_repository_name(name: str) -> bool:
    """Whether this is OWNER/REPO, and not a path or an address."""
    return bool(re.fullmatch(r"[\w-]+/(?!\.{1,2}$)[\w.-]+", name))


def detect_repository(root: Path) -> str | None:
    """OWNER/REPO of the repository gh sees in this folder."""
    status, name = GitHub("", root).run(
        "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"
    )
    return text_of(name) if status == OK and "/" in text_of(name) else None


def answered(path: str, status: int, data: object) -> object:
    """The data of an answer; one that GitHub refused ends the check."""
    if status == OK:
        return data
    asked = path.partition("?")[0]
    message = text_of(data).splitlines()[0] if text_of(data) else ""
    raise SettledError(
        manual(
            f"GitHub answered {status or 'nothing'} to {asked}: {message}".rstrip(": ")
        )
    )


def rules_of(rules: object) -> dict[str, Data]:
    """The rules of a ruleset: their parameters, by the kind of rule."""
    return {
        said(rule, "type"): as_dict(rule.get("parameters")) for rule in dicts(rules)
    }


def loose_tags(ruleset: Data) -> list[str]:
    """What release-tags.json lets people do to a tag."""
    forbidden = rules_of(ruleset.get("rules")).keys()
    missing = {"deletion", "non_fast_forward", "update"} - forbidden
    return naming("release-tags.json does not forbid", sorted(missing))


def differs(expected: object, actual: object) -> bool:
    """Whether the live value lacks something of the expected one (extra keys are fine)."""
    if isinstance(expected, dict):
        live = as_dict(actual)
        return not isinstance(actual, dict) or any(
            differs(value, live.get(key)) for key, value in expected.items()
        )
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return True
        return any(all(differs(item, other) for other in actual) for item in expected)
    return expected != actual


# ---- the packages of a monorepo

MANIFESTS = {"package.json": "node", "pyproject.toml": "python"}
# where a manifest names what the package depends on: a table or a list that holds something
DEPENDS = {
    "node": (("dependencies",), ("devDependencies",), ("optionalDependencies",)),
    "python": (
        ("project", "dependencies"),
        ("project", "optional-dependencies"),
        ("dependency-groups",),
        ("tool", "poetry", "dependencies"),
        ("tool", "uv", "dev-dependencies"),
        ("tool", "pdm", "dev-dependencies"),
    ),
}
# what a package is tested or shown with, and the code of others: no package is below one
NOT_A_PACKAGE = re.compile(
    r"(\..*|node_modules|vendor|third_party|tests?|__tests__|e2e|fixtures?|__fixtures__"
    r"|examples?|templates?|playgrounds?|samples?|demos?|bench|benchmarks?)$"
)
MANY_PACKAGES = 1000  # the manifests read below the root: the others are counted
MAX_GLOBS = 50  # of a workspace
LONGEST_GLOB = 200
DEEPEST_MEMBER = 6  # folders down to a member of a workspace
DEEPEST_PROJECT = 3  # folders down to a project that no workspace names
MOST_SCRIPTED = 20  # the projects below the root whose scripts are commands
# the manifests of the stacks the audit does not read: with one at the root, the code is there
OTHER_STACK = re.compile(
    r"(?:go\.mod|Cargo\.toml|pom\.xml|(?:build|settings)\.gradle(?:\.kts)?|Gemfile"
    r"|composer\.json|mix\.exs|Package\.swift|CMakeLists\.txt|meson\.build|build\.sbt"
    r"|pubspec\.yaml|deno\.jsonc?|build\.zig|MODULE\.bazel|WORKSPACE(?:\.bazel)?"
    r"|[^/]+\.(?:csproj|fsproj|sln|gemspec|cabal))$"
)
# a site beside the code is a project, and not what the repository is written in
BESIDE_THE_CODE = re.compile(r"(?:docs?|documentation|website|site|www)$")
BRACES = re.compile(r"\{([^{}/]*,[^{}/]*)\}")


@dataclass(frozen=True)
class Package:
    """A package of the repository: its manifest, and what that says."""

    manifest: str
    kind: str  # node or python
    name: str
    version: str
    builds: bool  # something to install: not private, or with a build system
    workspace: str  # the file that names it a member of a workspace, or nothing

    @property
    def path(self) -> str:
        """Its folder from the root of the repository, which is the folder "."."""
        return self.manifest.rpartition("/")[0] or "."


@dataclass(frozen=True)
class Workspace:
    """A workspace the root declares: where, and the globs of its members."""

    declared: str
    globs: tuple[str, ...]
    left_out: tuple[str, ...]

    def holds(self, folder: str) -> bool:
        """Whether a folder is one of its members."""
        return any(glob_matches(glob, folder) for glob in self.globs) and not any(
            glob_matches(glob, folder) for glob in self.left_out
        )


def unbraced(glob: str) -> list[str]:
    """The globs that a glob with {a,b} stands for; past the limit the rest stay as written."""
    done: list[str] = []
    todo = [glob]
    while todo and len(done) + len(todo) < MAX_GLOBS:
        text = todo.pop()
        match = BRACES.search(text)
        if match is None:
            done.append(text)
            continue
        todo += [
            text[: match.start()] + choice + text[match.end() :]
            for choice in match[1].split(",")
        ]
    return done + todo


def glob_matches(glob: str, folder: str) -> bool:
    """A folder against a glob of a workspace: * stays inside a name, ** crosses folders."""
    parts = [part for part in glob.split("/") if part not in ("", ".")]
    names = folder.split("/")
    if sum(part != "**" for part in parts) > len(names):
        return False
    # reach[n]: the parts read so far match the first n names
    reach = [True] + [False] * len(names)
    for part in parts:
        if part == "**":
            reach = [True in reach[: count + 1] for count in range(len(reach))]
        else:
            reach = [False] + [
                here and fnmatch.fnmatchcase(name, part)
                for here, name in zip(reach, names)
            ]
        if True not in reach:
            return False
    return reach[-1]


def workspace_of(declared: str, listed: object, left_out: object = None) -> Workspace:
    """A workspace from the globs a file lists: a glob that starts with ! takes folders out."""
    globs = [
        glob
        for text in texts(listed)[:MAX_GLOBS]
        if 0 < len(text) <= LONGEST_GLOB
        for glob in unbraced(text)
    ]
    out = [
        text for text in texts(left_out)[:MAX_GLOBS] if 0 < len(text) <= LONGEST_GLOB
    ]
    out += [glob[1:] for glob in globs if glob.startswith("!")]
    kept = [glob for glob in globs if not glob.startswith("!")]
    return Workspace(declared, tuple(kept[:MAX_GLOBS]), tuple(out[:MAX_GLOBS]))


def package_of(manifest: str, data: Data, workspace: str) -> Package:
    """What a manifest says of its package."""
    kind = MANIFESTS[manifest.rpartition("/")[2]]
    if kind == "python":
        poetry: object = dig(data, "tool", "poetry")
        return Package(
            manifest,
            kind,
            said(data, "project", "name") or said(poetry, "name"),
            said(data, "project", "version") or said(poetry, "version"),
            "build-system" in data,
            workspace,
        )
    return Package(
        manifest,
        kind,
        said(data, "name"),
        said(data, "version"),
        data.get("private") is not True,
        workspace,
    )


def a_project(kind: str, data: Data) -> bool:
    """A manifest of a project: not one that only configures a tool or marks a folder."""
    if kind == "python":
        return True  # its name says so
    return any(
        key in data for key in ("version", "dependencies", "devDependencies", "scripts")
    )


# ---- the repository


@dataclass(frozen=True)
class Hook:
    """A hook of .pre-commit-config.yaml."""

    source: str
    hook_id: str
    entry: str
    stages: tuple[str, ...]
    args: tuple[str, ...]

    @property
    def text(self) -> str:
        """Its id and its command, to search in."""
        return f"{self.hook_id} {self.entry}"


def tool(name: str) -> str | None:
    """A program of PATH: never one of the current folder, where Windows looks first."""
    ends = (".exe", ".cmd", ".bat") if os.name == "nt" else ("",)
    for path in (Path(d, name + e) for d in os.get_exec_path() for e in ends):
        if path.is_absolute() and shutil.which(path):
            return str(path)
    return None


def git_output(folder: Path, *args: str) -> str | None:
    """The output of a git command, or None when it fails."""
    executable = tool("git")
    if executable is None:
        return None
    result = subprocess.run(
        [executable, *args],
        cwd=folder,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def runs_in(node: object) -> list[str]:
    """Every `run` of a hook of lefthook: its commands, its jobs and the jobs of a group."""
    if isinstance(node, list):
        return [line for item in node for line in runs_in(item)]
    if not isinstance(node, dict) or said(node, "skip") == "true":
        return []
    found: list[str] = []
    for key, value in node.items():
        found += [text_of(value)] if key == "run" else runs_in(value)
    return found


def workspace_tasks(line: str) -> list[str]:
    """The scripts a line runs in every package of a monorepo: turbo run lint test gives two."""
    found: list[str] = []
    for part in re.split(r"[;|&]+", line):
        match = WORKSPACE_TASK.search(part)
        words = re.split(r"[ ,]+", match[1] or match[2]) if match else []
        found += itertools.takewhile(re.compile(r"\w[\w:.-]*$").match, words)
    return found


class Repo:
    """What the checks read: the files, the history and, with --github, GitHub."""

    def __init__(
        self,
        root: Path,
        profile: str,
        github: GitHub | None,
        since: str | None,
        exclude: tuple[str, ...] = (),
    ) -> None:
        self.root = root
        self.profile = profile
        self.github = github
        self.since = since
        self.exclude = exclude
        self.baseline: dict[str, int] = {}  # of .kanon.toml: {rule: problems accepted}
        self.hidden: int = 0  # how many files --exclude leaves out
        self._texts: dict[str, str] = {}
        self._yaml: dict[str, Data] = {}
        self._manifests: dict[str, Data] = {}
        # files that exist but cannot be read: the rules that read them are unreliable
        self.unreadable: dict[str, str] = {}

    # files

    def git(self, *args: str) -> str | None:
        """The output of a git command, or None when it fails."""
        return git_output(self.root, *args)

    def out(self, *args: str) -> str:
        """The output of a git command, empty when it fails."""
        return self.git(*args) or ""

    @cached_property
    def is_shallow(self) -> bool:
        """Whether the clone holds a part of the history only, or none."""
        return self.out("rev-parse", "--is-shallow-repository").strip() != "false"

    @cached_property
    def is_git(self) -> bool:
        """Whether the folder is a Git repository."""
        return self.git("rev-parse", "--is-inside-work-tree") is not None

    @cached_property
    def files(self) -> list[str]:
        """The files of the repository: tracked, or new and not ignored, minus --exclude."""
        if self.is_git:
            listed = self.out(
                "ls-files", "-z", "--cached", "--others", "--exclude-standard"
            )
            names = {name for name in listed.split("\0") if name}
        else:
            names = {
                path.relative_to(self.root).as_posix()
                for path in self.root.rglob("*")
                if path.is_file() and ".git" not in path.relative_to(self.root).parts
            }
        found = sorted(name for name in names if (self.root / name).is_file())
        kept = [
            name
            for name in found
            if not any(fnmatch.fnmatch(name, pattern) for pattern in self.exclude)
        ]
        self.hidden = len(found) - len(kept)
        return kept

    @cached_property
    def file_set(self) -> frozenset[str]:
        """The files, to test membership."""
        return frozenset(self.files)

    @cached_property
    def folders(self) -> frozenset[str]:
        """Every folder that holds a file."""
        found: set[str] = set()
        for name in self.files:
            parts = name.split("/")[:-1]
            found.update("/".join(parts[: index + 1]) for index in range(len(parts)))
        return frozenset(found)

    def has(self, *names: str) -> str | None:
        """The first of these files that exists."""
        return next((name for name in names if name in self.file_set), None)

    def matching(self, pattern: re.Pattern[str]) -> list[str]:
        """The files whose path this pattern matches."""
        return [name for name in self.files if pattern.match(name)]

    def in_use(self, pattern: re.Pattern[str]) -> list[str]:
        """The files of this pattern that are no sample: not in a folder of tests or examples."""
        return [
            name
            for name in self.matching(pattern)
            if not any(
                NOT_A_PACKAGE.match(folder) and not folder.startswith(".")
                for folder in name.split("/")[:-1]
            )
        ]

    def read(self, name: str | None) -> str:
        """The text of a file, or an empty text."""
        if not name:
            return ""
        if name not in self._texts:
            path = self.root / name
            try:
                self._texts[name] = (
                    path.read_text(encoding="utf-8", errors="replace")
                    if path.is_file()
                    else ""
                )
            except OSError:
                self._texts[name] = ""
        return self._texts[name]

    def yaml(self, name: str | None) -> Data:
        """A YAML file that holds a mapping, read once."""
        if not name:
            return {}
        if name not in self._yaml:
            reader = YamlReader(self.read(name))
            try:
                self._yaml[name] = as_dict(reader.document())
                if reader.peek():
                    self.unreadable[name] = f"not read after line {reader.pos}"
            except ValueError as error:
                self.unreadable[name] = str(error)
                self._yaml[name] = {}
        return self._yaml[name]

    def read_json(self, name: str) -> Data:
        """A JSON file that holds an object."""
        text = self.read(name)
        try:
            return as_dict(json.loads(text)) if text else {}
        except (ValueError, RecursionError) as error:
            self.unreadable[name] = f"not valid JSON: {error}"
            return {}

    def size(self, name: str) -> int:
        """The size of a file in bytes."""
        try:
            return (self.root / name).stat().st_size
        except OSError:
            return 0

    @cached_property
    def text_files(self) -> list[str]:
        """The files that hold text and are under the size limit."""
        found: list[str] = []
        for name in self.files:
            if self.size(name) > MAX_FILE:
                continue
            try:
                with (self.root / name).open("rb") as handle:
                    if b"\0" not in handle.read(1024):
                        found.append(name)
            except OSError:
                continue
        return found

    # the stack

    @cached_property
    def pyproject(self) -> Data:
        """pyproject.toml."""
        try:
            return parse_toml(self.read("pyproject.toml"))
        except ValueError as error:
            self.unreadable["pyproject.toml"] = f"not valid TOML: {error}"
            return {}

    @cached_property
    def package_json(self) -> Data:
        """package.json."""
        return self.read_json("package.json")

    @cached_property
    def at_root(self) -> frozenset[str]:
        """The stacks the root holds a manifest of: python, node."""
        found = {
            "python": self.has("pyproject.toml", "setup.py", "requirements.txt"),
            "node": self.has("package.json"),
        }
        return frozenset(kind for kind, name in found.items() if name)

    @cached_property
    def homes(self) -> dict[str, list[str]]:
        """{python or node: the folders that hold its code}: "" for the root, "backend/" below it.

        A manifest at the root speaks for the whole repository, also the one of a stack the
        audit does not read. Where the root has none, the projects in folders of their own
        stand for it, and each is read as the root would be. The site of the documentation
        is not what a repository is written in.
        """
        found: dict[str, list[str]] = {kind: [] for kind in MANIFESTS.values()}
        for kind in self.at_root:
            found[kind].append("")
        if self.at_root or self.matching(OTHER_STACK):
            return found
        for project in self.projects:
            if not any(map(BESIDE_THE_CODE.match, project.path.split("/"))):
                found[project.kind].append(f"{project.path}/")
        return found

    @cached_property
    def python(self) -> bool:
        """Python code: a manifest at the root, or a project that stands for the root."""
        return bool(self.homes["python"])

    @cached_property
    def node(self) -> bool:
        """Node.js code: a manifest at the root, or a project that stands for the root."""
        return bool(self.homes["node"])

    @property
    def holds_code(self) -> bool:
        """Code with a manifest: at the root, or in the projects that stand for it."""
        return self.python or self.node

    @cached_property
    def lock_files(self) -> list[str]:
        """The lock files at the root."""
        return [name for name in LOCK_FILES if name in self.file_set]

    @cached_property
    def test_files(self) -> list[str]:
        """The files of the test suite."""
        return [
            name
            for name in self.files
            if TEST_FILE.search(name) and not VENDORED.match(name)
        ]

    @cached_property
    def version(self) -> str | None:
        """The version the manifest at the root names."""
        if "python" in self.at_root:
            return said(self.pyproject, "project", "version") or None
        return said(self.package_json, "version") or None

    @cached_property
    def projects(self) -> list[Package]:
        """The projects in folders of their own: below the root, and in no workspace.

        Each installs alone, with a lock file of its own: the members of a workspace share
        the one of the root.
        """
        return [
            package
            for package in self.packages
            if package.path != "." and not package.workspace
        ]

    def depends(self, package: Package) -> bool:
        """Whether the manifest of a package names a dependency."""
        data = self.manifest(package.manifest)
        named = (dig(data, *keys) for keys in DEPENDS[package.kind])
        return any(isinstance(found, (dict, list)) and bool(found) for found in named)

    def locks_of(self, package: Package) -> list[str]:
        """The lock files in the folder of a package."""
        folder = "" if package.path == "." else f"{package.path}/"
        return [folder + name for name in LOCK_FILES if folder + name in self.file_set]

    @cached_property
    def locks(self) -> list[str]:
        """Every lock file a package manager installs from: of the root, and of each project of its own."""
        found = list(self.lock_files)
        for project in self.projects:
            found += self.locks_of(project)
        return found

    @cached_property
    def built(self) -> list[Package]:
        """The packages built to install: the one of the root, and the members of a workspace.

        At the root a Python project decides, not its package.json. A project below the root
        that no workspace holds is named in the report and not judged: its manifest alone
        does not say whether anybody installs it.
        """
        return [
            package
            for package in self.packages
            if package.builds
            and (package.path == "." or package.workspace)
            and not ("python" in self.at_root and package.manifest == "package.json")
        ]

    @property
    def builds_package(self) -> bool:
        """The project builds something to install: at the root, or in a package below it."""
        return bool(self.built)

    # the packages of a monorepo

    @cached_property
    def workspaces(self) -> dict[str, Workspace]:
        """{node or python: the workspace the root declares}, for pnpm, npm, yarn, bun and uv."""
        found: dict[str, Workspace] = {}
        node: object = self.package_json.get("workspaces")
        if "pnpm-workspace.yaml" in self.file_set:
            # pnpm reads its own file, and not the key of package.json
            listed: object = self.yaml("pnpm-workspace.yaml").get("packages")
            found["node"] = workspace_of("pnpm-workspace.yaml", listed)
        elif node:
            # yarn also takes {packages: [...]}
            listed = as_dict(node).get("packages") if isinstance(node, dict) else node
            found["node"] = workspace_of("package.json", listed)
        uv = as_dict(dig(self.pyproject, "tool", "uv", "workspace"))
        if uv:
            found["python"] = workspace_of(
                "pyproject.toml", uv.get("members"), uv.get("exclude")
            )
        return {kind: workspace for kind, workspace in found.items() if workspace.globs}

    @cached_property
    def nested_manifests(self) -> list[str]:
        """The manifests below the root that may be of a package, the nearest to the root first."""
        found: list[str] = []
        for name in self.files:
            *above, file = name.split("/")
            if (
                file in MANIFESTS
                and 0 < len(above) <= DEEPEST_MEMBER
                and not any(map(NOT_A_PACKAGE.match, above[:-1]))
            ):
                found.append(name)
        return sorted(found, key=lambda name: (name.count("/"), name))

    @property
    def unread_manifests(self) -> int:
        """How many manifests below the root the audit did not read: there are too many."""
        return max(0, len(self.nested_manifests) - MANY_PACKAGES)

    def manifest(self, name: str) -> Data:
        """A manifest, read once; nothing when one below the root cannot be read."""
        if name == "package.json":
            return self.package_json
        if name == "pyproject.toml":
            return self.pyproject
        if name not in self._manifests:
            self._manifests[name] = self.manifest_below(name)
        return self._manifests[name]

    def manifest_below(self, name: str) -> Data:
        """What a manifest below the root holds."""
        if self.size(name) > MAX_FILE:
            return {}
        if name.endswith(".toml"):
            return load_toml(self.read(name))
        try:
            return as_dict(json.loads(self.read(name)))
        except (ValueError, RecursionError):
            return {}  # often a broken file that a test needs

    @cached_property
    def packages(self) -> list[Package]:
        """The packages: the root, the members of a workspace, and projects of their own below.

        A member is a folder that a workspace of the root names. A project of its own is a
        manifest with a name near the root, outside every package of its kind. The folders of
        tests, fixtures and examples hold what a package is tested with, and no package.
        """
        found: list[Package] = []
        below: list[Package] = []
        for file, kind in MANIFESTS.items():
            if file in self.file_set:
                data = self.manifest(file)
                declared = (
                    self.workspaces[kind].declared if kind in self.workspaces else ""
                )
                found.append(package_of(file, data, declared))
        taken: dict[str, list[str]] = {kind: [] for kind in MANIFESTS.values()}
        for name in self.nested_manifests[:MANY_PACKAGES]:
            folder, _, file = name.rpartition("/")
            kind = MANIFESTS[file]
            workspace = self.workspaces.get(kind)
            member = workspace is not None and workspace.holds(folder)
            if not member and (
                folder.count("/") >= DEEPEST_PROJECT
                or any(folder.startswith(f"{other}/") for other in taken[kind])
            ):
                continue
            data = self.manifest(name)
            package = package_of(
                name, data, workspace.declared if workspace and member else ""
            )
            if not package.name or not (member or a_project(kind, data)):
                continue
            if NOT_A_PACKAGE.match(folder.rpartition("/")[2]) and not package.builds:
                continue
            taken[kind].append(folder)
            below.append(package)
        return found + sorted(below, key=lambda package: (package.path, package.kind))

    @cached_property
    def runnable(self) -> bool:
        """Something people install or run, not only read: a package, a command, a start script."""
        if self.builds_package:
            return True
        for home in self.homes["python"]:
            if dig(self.manifest(f"{home}pyproject.toml"), "project", "scripts"):
                return True
        for home in self.homes["node"]:
            data = self.manifest(f"{home}package.json")
            if data.get("bin") or dig(data, "scripts", "start"):
                return True
        return False

    @cached_property
    def ecosystems(self) -> set[str]:
        """The Dependabot ecosystems the repository uses."""
        docker = r"(?:^|.*/)(?:Dockerfile|[^/]+\.Dockerfile|Dockerfile\.[^/]+)$"
        compose = r"(?:^|.*/)(?:docker-)?compose(?:\.[\w-]+)?\.ya?ml$"
        uses = {
            "github-actions": self.workflow_files,
            "uv": "uv.lock" in self.file_set,
            # the root alone: SEC-03 asks an entry for the folder of each project below it
            "pip": "python" in self.at_root and "uv.lock" not in self.file_set,
            "npm": "node" in self.at_root,
            "pre-commit": self.precommit is not None,
            "docker": self.in_use(re.compile(docker)),
            "docker-compose": self.in_use(re.compile(compose)),
        }
        return {name for name, used in uses.items() if used}

    @cached_property
    def product_code(self) -> list[str]:
        """The text of each file of code, without the tests and the tools."""
        aside = r"(tests?|tools|scripts|docs|\.github)/"
        return [
            self.read(name)
            for name in self.text_files
            if name.endswith(CODE_SUFFIXES) and not re.match(aside, name)
        ]

    @cached_property
    def env_read(self) -> set[str]:
        """Every environment variable the code (not its tests or tools) reads by name."""
        found: list[tuple[str, ...]] = []
        for text in self.product_code:
            found += ENV_READ.findall(text)
        return {name for groups in found for name in groups if name}

    @cached_property
    def env_names(self) -> set[str]:
        """Those a person sets for this project: not PATH, TERM or what CI sets."""
        return {name for name in self.env_read if not SYSTEM_ENV.fullmatch(name)}

    @cached_property
    def reads_environment(self) -> bool:
        """The code reads a setting from the environment, by name or through a mapping."""

        def unless_of_the_system(match: re.Match[str]) -> str:
            name = next(filter(None, match.groups()), "")
            return "" if SYSTEM_ENV.fullmatch(name) else match[0]

        return any(
            ENV_ANY.search(ENV_READ.sub(unless_of_the_system, ENV_PASSED.sub("", text)))
            for text in self.product_code
        )

    # workflows

    @cached_property
    def workflow_files(self) -> list[str]:
        """The workflows of .github/workflows/."""
        return self.matching(WORKFLOW_FILE)

    @cached_property
    def ci_workflow(self) -> str | None:
        """The workflow of CI: ci.yml, else the one named CI, else the one that tests pull requests."""
        named = self.has(".github/workflows/ci.yml", ".github/workflows/ci.yaml")
        if named:
            return named
        for name in self.workflow_files:
            if text_of(self.yaml(name).get("name")) == "CI":
                return name
        on_pull_requests = [
            name
            for name in self.workflow_files
            if "pull_request" in triggers(self.yaml(name))
        ]
        return next(
            (
                name
                for name in on_pull_requests
                if any(
                    TEST_COMMAND.search(said(step, "run"))
                    for _, step in steps_of(self.yaml(name))
                )
            ),
            on_pull_requests[0] if on_pull_requests else None,
        )

    @cached_property
    def release_workflow(self) -> str | None:
        """The workflow of releases: release.yml, else one a tag starts, publishes or a release starts."""
        named = self.has(
            ".github/workflows/release.yml", ".github/workflows/release.yaml"
        )
        if named:
            return named
        signs: tuple[Callable[[str], bool], ...] = (
            lambda name: "tags" in as_dict(triggers(self.yaml(name)).get("push")),
            lambda name: uploads(self.read(name)),
            lambda name: bool(RELEASE_STEP.search(self.read(name))),
            lambda name: "release" in triggers(self.yaml(name)),
        )
        return next(
            (name for sign in signs for name in self.workflow_files if sign(name)), None
        )

    @cached_property
    def makes_releases(self) -> bool:
        """The project makes releases: a release workflow, a released version, or a v tag."""
        if self.release_workflow:
            return True
        if self.released:
            return True
        return bool(self.out("tag", "--list", "v[0-9]*").strip())

    @cached_property
    def jobs(self) -> list[tuple[str, str, Data]]:
        """(workflow, job id, job) of every job."""
        return [
            (name, *item)
            for name in self.workflow_files
            for item in jobs_of(self.yaml(name)).items()
        ]

    @cached_property
    def steps(self) -> list[tuple[str, Data]]:
        """("workflow: job, step", step) of every step."""
        return [
            (f"{name}: {step_label(job, step)}", step)
            for name in self.workflow_files
            for job, step in steps_of(self.yaml(name))
        ]

    @cached_property
    def called(self) -> list[Called]:
        """What the workflows can call: the commands of the project, and the script files they name."""
        found: list[Called] = []
        room = MOST_CALLED

        def add(how: str, call: str, body: str, name: str) -> str:
            nonlocal room
            read = command_text(body[: min(LONGEST_SCRIPT, room)])
            room -= len(read)
            named = bool(PUBLISH_NAME.fullmatch(name))
            found.append(Called(how, re.compile(call), read, named))
            return read

        targets: dict[str, MakeTarget] = self.makefile.targets
        for command in self.commands:
            if command.runner not in FOLLOWED:
                continue
            body = command.body
            if command.runner == "make" and command.name in targets:
                # a target runs those it needs first
                needed = targets[command.name].prerequisites
                body = "\n".join([*(f"make {name}" for name in needed), body])
            if body and room > 0:
                add(command.how, command.call, body, command.name)
        seen = {item.how for item in found}
        texts = [item.body for item in found]
        texts += [text for _, _, job in self.jobs for text in commands_of(job)]
        scripts = 0
        while texts and scripts < MANY_SCRIPTS and room > 0:
            for match in SCRIPT_PATH.finditer(texts.pop()):
                name = match[1].removeprefix("./")
                if name in seen or name not in self.file_set:
                    continue
                seen.add(name)
                if scripts >= MANY_SCRIPTS or self.size(name) > MAX_FILE:
                    continue
                scripts += 1
                call = rf"(?<![\w./@~$-])(?:\./)?{re.escape(name)}(?![\w/-])"
                stem = name.rpartition("/")[2].rpartition(".")[0]
                texts.append(add(name, call, self.read(name), stem))
        return found

    @cached_property
    def publishers(self) -> tuple[list[Called], list[Called]]:
        """(what holds a publishing step or calls what does, what only its name says to publish)."""
        sure: dict[str, Called] = {}
        named = {item.how: item for item in self.called if item.named}
        for held in (sure, named):
            new = list(held.values())
            for _ in range(DEEPEST_CALL):
                left = [
                    item
                    for item in self.called
                    if item.how not in sure and item.how not in held
                ]
                new = [
                    item
                    for item in left
                    if (held is sure and not sure and uploads(item.body))
                    or any(other.call.search(item.body) for other in new)
                ]
                if not new:
                    break
                held.update((item.how, item) for item in new)
        return list(sure.values()), [
            item for item in named.values() if item.how not in sure
        ]

    def publishing_of(self, job: Data) -> str:
        """What a job publishes with: its text, and what the publishing commands it calls run.

        An empty text when it publishes nothing. What only its name says to publish counts
        in a job that can reach a registry: with id-token: write, or a secret named for one.
        """
        own = json.dumps(job)
        sure, named = self.publishers
        asked = "\n".join(commands_of(job)) if sure or named else ""
        reached = [item for item in sure if item.call.search(asked)]
        by_name = (
            permissions_of(job).get("id-token") == "write"
            or bool(REGISTRY_SECRET.search(own))
        ) and any(item.call.search(asked) for item in named)
        if not (any(map(uploads, texts_in(job))) or reached or by_name):
            return ""
        texts = {"": own}
        while reached:
            item = reached.pop()
            if item.how in texts:
                continue
            texts[item.how] = item.body
            reached += [
                other
                for other in sure
                if other.how not in texts and other.call.search(item.body)
            ]
        return "\n".join(texts.values())

    @cached_property
    def publishes(self) -> list[tuple[str, str, Data]]:
        """The jobs that upload to a package registry: themselves, or through what they call."""
        return [job for job in self.jobs if self.publishing_of(job[2])]

    def step_texts(self, key: str) -> list[str]:
        """What every step of every workflow has under `run` or `uses`."""
        return [text_of(step[key]) for _, step in self.steps if step.get(key)]

    @cached_property
    def run_texts(self) -> list[str]:
        """The commands of every run step of every workflow."""
        return self.step_texts("run")

    @cached_property
    def ci_commands(self) -> str:
        """What the workflows run, with the recipes of the make targets they call."""
        called = [target for run in self.run_texts for target in make_calls(run)]
        recipes = [
            line
            for target in sorted(self.make_closure(called))
            for line in self.makefile.targets[target].recipe
        ]
        return "\n".join(self.run_texts + recipes)

    @property
    def audit_in_ci(self) -> bool:
        """CI runs this audit, as a script or as the action."""
        return bool(
            re.search(r"kanon_audit|repo-kanon.*audit\.py", self.ci_commands)
            or re.search(r"/repo-kanon@", "\n".join(self.step_texts("uses")))
        )

    # Makefile and hooks

    @cached_property
    def makefile(self) -> Makefile:
        """The Makefile."""
        return parse_makefile(
            self.read(self.has("Makefile", "makefile", "GNUmakefile"))
        )

    def make_closure(self, names: Iterable[str]) -> set[str]:
        """These targets and every target they run."""
        seen: set[str] = set()
        stack = list(names)
        while stack:
            name = stack.pop()
            if name in seen or name not in self.makefile.targets:
                continue
            seen.add(name)
            target: MakeTarget = self.makefile.targets[name]
            stack.extend(target.prerequisites)
            stack.extend(call for line in target.recipe for call in make_calls(line))
        return seen

    @cached_property
    def commands(self) -> list[Command]:
        """The commands of the project: Makefile, package.json, just, Task, tox, nox, scripts/, hooks."""
        found: list[Command] = []

        def add(runner: str, call: str, tool: str, bodies: Data) -> None:
            for name, body in bodies.items():
                words = rf"\b(?:{tool})\b[^\n;|&]*?\s{re.escape(name)}(?![\w:-])"
                text = body if isinstance(body, str) else searchable(body)
                found.append(Command(runner, name, f"{call} {name}", words, text))

        targets: dict[str, MakeTarget] = self.makefile.targets
        add(
            "make",
            "make",
            "g?make",
            {k: "\n".join(v.recipe) for k, v in targets.items()},
        )
        # the report tells people to run these: a folder that is more than a name has none
        scripted = [
            home
            for home in self.homes["node"]
            if not home or COMMAND_NAME.fullmatch(home[:-1])
        ]
        for home in scripted[:MOST_SCRIPTED]:
            data = self.manifest(f"{home}package.json")
            manager = said(data, "packageManager").split("@")[0]
            for lock, tool in (
                ("pnpm-lock.yaml", "pnpm"),
                ("yarn.lock", "yarn"),
                ("bun.lock", "bun"),
            ):
                manager = manager or (tool if home + lock in self.file_set else "")
            manager = manager or "npm"
            runners = f"{NODE_RUNNERS}|{re.escape(manager)}"
            call = f"cd {home[:-1]} && {manager} run" if home else f"{manager} run"
            add("package.json", call, runners, as_dict(data.get("scripts")))
        just = self.read(self.has("justfile", "Justfile", ".justfile"))
        add("just", "just", "just", {**just_recipes(just)})
        tasks = self.has("Taskfile.yml", "Taskfile.yaml")
        add("Taskfile", "task", "task", as_dict(self.yaml(tasks).get("tasks")))
        tox = self.read(self.has("tox.ini", "tox.toml")) + (
            searchable(dig(self.pyproject, "tool", "tox") or "").strip('"')
        )
        if tox:
            found.append(Command("tox", "test", "tox", r"\btox\b", tox))
            names = re.findall(r"^\[testenv:([\w.-]+)\]", tox, flags=re.MULTILINE)
            names += as_dict(dig(self.pyproject, "tool", "tox", "env"))
            found += [
                Command(
                    "tox",
                    name,
                    f"tox run -e {name}",
                    rf"\btox\b[^\n;|&]*\b{re.escape(name)}\b",
                )
                for name in names
            ]
        found += [
            Command("nox", name, f"nox -s {name}", r"\bnox\b", body)
            for name, body in nox_sessions(self.read(self.has("noxfile.py"))).items()
        ]
        for path in self.files:
            script = re.match(r"^scripts?/([\w-]+)(?:\.(?:sh|py|[cm]?[jt]s))?$", path)
            if script and any(
                pattern.search(script[1]) for pattern in ROLE_NAME.values()
            ):
                found.append(
                    Command(
                        "scripts/", script[1], path, re.escape(path), self.read(path)
                    )
                )
        if self.precommit is not None:
            hooks = "pre-commit run --all-files"
            found.append(Command("hooks", "lint", hooks, r"\bpre-commit\b|\bprek\b"))
        # the report tells people to run these: a name that is more than a name is none
        return [item for item in found if COMMAND_NAME.fullmatch(item.name)]

    def offered(self, role: str) -> Command | None:
        """The command that tests, lints or measures the coverage: by its name, else by what it runs."""
        fitting = [item for item in self.commands if item.does(role)]
        return min(
            fitting,
            key=lambda item: (item.name != role, not ROLE_NAME[role].search(item.name)),
            default=None,
        )

    @cached_property
    def own_runner(self) -> str | None:
        """Where the project lists its commands when it is not a Makefile: package.json, just, tox…"""
        return next(
            (
                item.runner
                for item in self.commands
                if item.runner not in {"make", "hooks"} and item.does("test")
            ),
            None,
        )

    @cached_property
    def called_in_ci(self) -> set[str]:
        """What the workflows run of the commands of the project, directly or through another one."""
        text = "\n".join([self.ci_commands, *self.step_texts("uses")])
        if self.precommit and "ci" in self.precommit:
            text += "\npre-commit"  # pre-commit.ci runs the hooks
        called: set[str] = set()
        waiting: list[Command] = list(self.commands)
        while waiting:
            now = [item for item in waiting if re.search(item.call, text)]
            if not now:
                break
            called.update(item.how for item in now)
            text = "\n".join(item.body for item in now)
            waiting = [item for item in waiting if item.how not in called]
        return called

    @cached_property
    def precommit(self) -> Data | None:
        """.pre-commit-config.yaml."""
        name = self.has(".pre-commit-config.yaml", ".pre-commit-config.yml")
        return self.yaml(name) if name else None

    @cached_property
    def hooks(self) -> list[Hook]:
        """Every hook of .pre-commit-config.yaml; in core those of husky, lefthook or simple-git-hooks too."""
        found: list[Hook] = []
        if self.profile != "strict":
            manager, stages = self.managed_hooks
            found += [
                Hook(
                    source=manager,
                    hook_id=manager,
                    entry="\n".join(line for line, _ in self.unfold(command)),
                    stages=(stage,),
                    args=(),
                )
                for stage, commands in stages.items()
                for command in commands
            ]
        for entry in as_list((self.precommit or {}).get("repos")):
            source = said(entry, "repo")
            for raw in as_list(as_dict(entry).get("hooks")):
                hook = as_dict(raw)
                found.append(
                    Hook(
                        source=source,
                        hook_id=said(hook, "id"),
                        entry=said(hook, "entry"),
                        stages=tuple(
                            text_of(stage) for stage in as_list(hook.get("stages"))
                        ),
                        args=tuple(text_of(arg) for arg in as_list(hook.get("args"))),
                    )
                )
        return found

    @cached_property
    def managed_hooks(self) -> tuple[str, dict[str, list[str]]]:
        """The manager of Git hooks that is not pre-commit, and the commands of each hook."""
        husky = {
            stage: lines
            for stage in GIT_HOOKS
            if f".husky/{stage}" in self.file_set
            and (lines := self.read(f".husky/{stage}").splitlines())
            and not all(map(IDLE_HOOK.match, lines))
        }
        if husky:
            return "husky", husky
        lefthook = self.has(*LEFTHOOK_FILES)
        if lefthook:
            config = self.yaml(lefthook)
            held = {
                stage: runs_in(config[stage])
                for stage in GIT_HOOKS
                if runs_in(config.get(stage)) or dig(config, stage, "scripts")
            }
            if held or config.get("extends") or config.get("remotes"):
                return "lefthook", held
        simple = as_dict(
            self.package_json.get("simple-git-hooks")
            or self.read_json(".simple-git-hooks.json")
        )
        found = {
            stage: [text_of(simple[stage])] for stage in GIT_HOOKS if simple.get(stage)
        }
        return ("simple-git-hooks" if found else "", found)

    @cached_property
    def staged(self) -> str:
        """What lint-staged runs on the files of a commit."""
        found = [
            text_of(command)
            for value in as_dict(self.package_json.get("lint-staged")).values()
            for command in as_list(value) or [value]
        ]
        found += map(self.read, self.matching(STAGED_FILE))
        return "\n".join(found)

    @cached_property
    def package_scripts(self) -> dict[str, list[str]]:
        """{script: what it runs} over the packages of a monorepo, without the root."""
        found: dict[str, list[str]] = {}
        for name in self.files:
            if name.endswith("/package.json") and "node_modules/" not in name:
                try:
                    data: object = json.loads(self.read(name))
                except (ValueError, RecursionError):
                    continue  # often a broken file that a test needs
                for key, body in as_dict(dig(data, "scripts")).items():
                    found.setdefault(key, []).append(text_of(body))
        return found

    @cached_property
    def tox(self) -> str:
        """The configuration of tox, when CI runs every environment of it."""
        if not any(TOX_ALL.search(line) for line, _ in self.checking):
            return ""
        kept = self.read("tox.ini") or self.read("tox.toml")
        if kept:
            return kept
        legacy = dig(self.pyproject, "tool", "tox", "legacy_tox_ini")
        if isinstance(legacy, str):
            return legacy
        tables = re.split(r"^(?=\[)", self.read("pyproject.toml"), flags=re.MULTILINE)
        return "".join(part for part in tables if re.match(r"\[tool\.tox[].]", part))

    def unfold(self, text: str) -> list[tuple[str, bool]]:
        """The lines of a script and of all it calls; True when the tools come from the lock file."""
        lines: list[tuple[str, bool]] = []
        waiting: list[tuple[str, bool]] = [(text, False)]
        seen: set[str] = set()
        # compiled once: re forgets a pattern when a project has more than 512 commands
        calls = [(command, re.compile(command.call)) for command in self.commands]
        while waiting:
            body, held = waiting.pop(0)
            for raw in re.sub(r"\\\r?\n", " ", body).splitlines():
                words = re.sub(r"(?:^|\s)#.*", "", raw).split()
                line = " ".join(words)[:LONGEST_LINE]
                if not line:
                    continue
                locked = held or bool(LOCKED.search(line))
                line = IDLE.sub("", line)
                lines.append((line, locked))
                if STAGED.search(line) and "lint-staged" not in seen:
                    seen.add("lint-staged")
                    waiting.append((self.staged, True))
                for name in workspace_tasks(line):
                    if f"packages: {name}" not in seen:
                        seen.add(f"packages: {name}")
                        waiting += [
                            (text, locked)
                            for text in self.package_scripts.get(name, [])
                        ]
                for command, call in calls:
                    if command.how not in seen and call.search(line):
                        seen.add(command.how)
                        waiting.append((command.body, locked))
        return lines

    @cached_property
    def checking(self) -> list[tuple[str, bool]]:
        """What the hooks of another manager and the workflows run, down to the last command."""
        _, stages = self.managed_hooks
        texts = [line for lines in stages.values() for line in lines]
        return self.unfold("\n".join(texts + self.run_texts + self.step_texts("uses")))

    def runs(self, *tools: str) -> bool:
        """Whether a hook runs one of these tools; in core another manager or CI may do it."""
        if self.hook(*tools):
            return True
        words: re.Pattern[str] = re.compile(rf"\b(?:{'|'.join(tools)})\b")
        return self.profile != "strict" and any(
            words.search(line)
            for line in [hook.entry for hook in self.hooks]
            + [line for line, _ in self.checking]
        )

    def hook(self, *ids: str) -> Hook | None:
        """The first hook with one of these ids."""
        return next((hook for hook in self.hooks if hook.hook_id in ids), None)

    # GitHub templates

    @cached_property
    def issue_forms(self) -> list[str]:
        """The issue forms, without config.yml."""
        return self.matching(ISSUE_FORM)

    @cached_property
    def pr_template(self) -> str:
        """The text of the template of a pull request: of this repository, else lent by its owner."""
        for name in self.matching(PR_TEMPLATE):
            return self.read(name)
        lent = next(filter(PR_TEMPLATE.match, self.lent), None)
        return self.lent_text(lent) if lent else ""

    @cached_property
    def documents(self) -> dict[str, str]:
        """The documents of .github/, the root and docs/ by their plain name, as GitHub finds them."""
        found: dict[str, str] = {}
        for folder in (".github", "", "docs"):
            for path in self.files:
                place, _, name = path.rpartition("/")
                if place == folder and DOCUMENT_NAME.search(name):
                    found.setdefault(plain_name(name), path)
        return found

    def document(self, name: str) -> str | None:
        """A community file in .github/, at the root or in docs/, whatever its case and ending."""
        return self.documents.get(plain_name(name))

    @cached_property
    def readme(self) -> str:
        """The text of the README: the one of the root first."""
        name = next(
            (
                path
                for path in self.files
                if "/" not in path and plain_name(path) == "readme"
            ),
            None,
        )
        return self.read(name or self.document("README.md"))

    @cached_property
    def license_file(self) -> str | None:
        """The file of the license, at the root."""
        return next(iter(self.matching(LICENSE_NAME)), None)

    @cached_property
    def changelog(self) -> str | None:
        """The changelog: CHANGELOG.md, else a file with another usual name at the root or in docs/.

        HISTORY.md or docs/releases.md may tell something else: only its versions make it one.
        """
        names = sorted(
            (
                path
                for path in self.files
                if CHANGELOG_NAME.match(path.removeprefix("docs/"))
            ),
            key=lambda path: (path != "CHANGELOG.md", "/" in path, path),
        )
        return next(
            (
                path
                for path in names
                if "changelog" in path.lower()
                or released_versions(self.read(path))
                or ("/" not in path and not path.lower().endswith(".md"))
            ),
            None,
        )

    @cached_property
    def released(self) -> list[str]:
        """The versions the changelog names, newest first."""
        return released_versions(self.read(self.changelog))

    @cached_property
    def lent(self) -> dict[str, str]:
        """The files of the public repository OWNER/.github, which GitHub shows for this one too.

        By plain name for the documents, by path for the rest; empty without --github.
        """
        if self.github is None:
            return {}
        owner = self.github.owner
        if self.github.name.lower() == f"{owner}/.github".lower():
            return {}
        path = f"repos/{owner}/.github/git/trees/HEAD?recursive=1"
        status, data = self.github.run("api", "--method", "GET", path)
        names = [
            said(item, "path")
            for item in as_list(as_dict(data).get("tree"))
            if status == OK
        ]
        found = {name: name for name in names}
        for folder in (".github", "", "docs"):
            for name in names:
                place, _, file_name = name.rpartition("/")
                if place == folder and DOCUMENT_NAME.search(file_name):
                    found.setdefault(plain_name(file_name), name)
        return found

    def lent_text(self, path: str) -> str:
        """The text of a file of OWNER/.github."""
        if self.github is None:
            return ""
        path = f"repos/{self.github.owner}/.github/contents/{path}"
        _, data = self.github.run("api", "--method", "GET", path)
        try:
            return base64.b64decode(said(data, "content")).decode(errors="replace")
        except ValueError:
            return ""

    def community(self, name: str) -> tuple[str, str]:
        """(text, where) of a community file: of this repository, else lent by OWNER/.github."""
        own = self.document(name)
        if own:
            return self.read(own), own
        path = self.lent.get(plain_name(name))
        if path and self.github:
            return self.lent_text(path), f"{self.github.owner}/.github: {path}"
        return "", ""

    @cached_property
    def codeowners(self) -> str | None:
        """The file GitHub reads, the first of three places."""
        return self.has(".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")

    def no_document(self, name: str) -> Outcome:
        """A community file found nowhere, with the place that was not looked at."""
        if self.github is None:
            return failed(
                f"{name} is missing (--github also looks in the repository .github of the owner)"
            )
        return failed(f"{name} is missing")

    # history

    @cached_property
    def default_ref(self) -> str | None:
        """The default branch as git log reads it: origin/main, main, or HEAD."""
        head = self.git("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
        if head and head.strip():
            return head.strip().removeprefix("refs/remotes/")
        for ref in ("origin/main", "main", "origin/master", "master", "HEAD"):
            if (
                self.git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
                is not None
            ):
                return ref
        return None

    @cached_property
    def recent_commits(self) -> list[tuple[str, str]]:
        """(short hash, message) of the latest commits that are not merges, newest first."""
        revision = f"{self.since}..HEAD" if self.since else "HEAD"
        output = self.out(
            "log",
            "-z",
            "--no-merges",
            f"-n{RECENT_COMMITS}",
            "--format=%h%n%B",
            revision,
            "--",
        )
        commits: list[tuple[str, str]] = []
        for entry in filter(None, output.split("\0")):
            commit, _, message = entry.strip("\n").partition("\n")
            commits.append((commit, message))
        return commits

    def main_log(self, fmt: str, *, merges: bool = False) -> list[str]:
        """One line per latest commit of the default branch made after --commits-since.

        First parents only (the merges, not the commits of their branches), or with
        merges=True every merge commit.
        """
        if not self.default_ref:
            return []
        revision = self.default_ref
        if self.since:
            revision = f"{self.since}..{self.default_ref}"
        kind = "--merges" if merges else "--first-parent"
        output = self.out(
            "log", kind, f"-n{RECENT_MAIN}", f"--format={fmt}", revision, "--"
        )
        return output.splitlines()

    # GitHub

    def api(self, suffix: str = "") -> tuple[int, object]:
        """GET repos/OWNER/REPO/<suffix>, or (0, None) without --github."""
        return self.github.get(suffix) if self.github else (0, None)

    @property
    def online(self) -> GitHub:
        """GitHub, for a rule that only GitHub can answer."""
        if self.github is None:
            raise SettledError(manual("a setting of GitHub: run with --github"))
        return self.github

    def ask(self, suffix: str) -> object:
        """What GitHub answers to GET repos/OWNER/REPO/<suffix>."""
        return answered(suffix, *self.online.get(suffix))

    def ask_list(
        self, kind: str, state: str, fields: str, limit: int = LISTED
    ) -> list[Data]:
        """gh issue list or gh pr list: the latest ones in a state."""
        github = self.online
        answer = github.run(
            kind, "list", "--repo", github.name, "--state", state,
            "--limit", str(limit), "--json", fields,
        )  # fmt: skip
        return dicts(answered(f"{kind} list", *answer))

    @cached_property
    def gh_repo(self) -> Data | None:
        """The repository as GitHub describes it."""
        status, data = self.api()
        return as_dict(data) if status == OK else None

    @property
    def described(self) -> Data:
        """The same, for a rule that only GitHub can answer."""
        if self.online and self.gh_repo is None:
            raise SettledError(
                manual(
                    "GitHub did not answer for the repository: check gh auth status, "
                    "and that the account can see it"
                )
            )
        return self.gh_repo or {}

    @property
    def visiting(self) -> bool:
        """Whether GitHub says that this account is no admin of the repository.

        It then hides settings: a field is missing, or the answer is the 404 an admin gets for
        what is off. Where GitHub says nothing of the rights, its answers are taken as they are.
        """
        return dig(self.described, "permissions", "admin") is False

    def is_off(self, status: int, what: str) -> bool:
        """Whether an answer says that a setting is off, and not that nobody may see it."""
        if status != NOT_FOUND:
            return False
        if self.visiting:
            raise SettledError(
                manual(f"GitHub shows {what} only to an admin of the repository")
            )
        return True

    @cached_property
    def public(self) -> bool | None:
        """Whether the repository is public; None without --github."""
        data: Data | None = self.gh_repo
        return None if data is None else data.get("private") is False

    @cached_property
    def branch(self) -> str:
        """The name of the default branch."""
        if self.gh_repo and self.gh_repo.get("default_branch"):
            return text_of(self.gh_repo["default_branch"])
        return (self.default_ref or "main").split("/")[-1].replace("HEAD", "main")

    @property
    def main_branches(self) -> set[str]:
        """The names the default branch may have: several where neither GitHub nor git tells it."""
        if self.gh_repo or self.default_ref not in {None, "HEAD"}:
            return {self.branch}
        current = self.out("symbolic-ref", "--quiet", "--short", "HEAD").strip()
        # before the first commit the branch of git init is the only one
        usual = {"main", "master", "develop", "trunk"} if self.default_ref else {"main"}
        return usual | ({current} - {""})
