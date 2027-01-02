"""Audit a repository against the rules of repo-kanon. It reads, and writes only its baseline.

    python3 audit.py [PATH] [--profile starter|core|strict] [--github [OWNER/REPO]]

`--help` lists every option. It reads the files of the repository, its Git history and, with
--github, its settings through `gh api` (GET requests and one GraphQL query). Each rule gets a
status:

    pass    the repository follows the rule
    fail    it does not, and the detail says what is missing
    known   it does not, and the baseline of .kanon.toml accepts that for now
    skip    the rule does not apply here, and the detail says why
    manual  a person has to look: a judgement, or a setting of GitHub read without --github

The file .kanon.toml of the repository holds its profile, the files and the rules left out, and
the baseline, which --write-baseline writes: the only file this script ever writes.

The rules are described in references/*.md of the repo-kanon skill, under the same ids.
This file holds the rules and the report. How a repository is read (its files, its history,
GitHub) is in kanon_reader.py, which has to be next to it. Copied from repo-kanon into a
project, the two are tools/kanon_audit.py and tools/kanon_reader.py, and run in CI with
`make audit`. They need nothing but Python 3.9 or newer and git.
"""

from __future__ import annotations

import argparse
from collections import Counter
import configparser
from dataclasses import dataclass, field, replace
import datetime as dt
import fnmatch
import json
import math
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING
import urllib.parse
import zipfile

# The other half of the audit is the file next to this one. Python is told where: with -I it
# does not look in the folder of a script. The folder goes last, after the standard library.
# No compiled copy of that file is kept: the audit writes nothing but its baseline.
sys.path.append(str(Path(__file__).resolve().parent))
compiled: bool = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from kanon_reader import (
        CHANGELOG_NAME,
        CODE_SUFFIXES,
        FAIL,
        FORBIDDEN,
        GIT_HOOKS,
        ISSUE_FORM,
        KNOWN,
        LONGEST_GLOB,
        LONGEST_LINE,
        MANUAL,
        MAX_FILE,
        MAX_GLOBS,
        MAX_LISTED,
        NO_CONTENT,
        NOT_FOUND,
        OK,
        PASS,
        PROVES_IDENTITY,
        RECENT_MAIN,
        RELEASE_STEP,
        SEMVER,
        SKIP,
        TEST_RUNNER,
        VENDORED,
        WORKFLOW_FILE,
        WRITE_SCOPES,
        WRITES_CODE,
        GitHub,
        Repo,
        SettledError,
        anchors,
        answered,
        as_dict,
        as_list,
        changelog_problems,
        code_texts,
        detect_repository,
        dicts,
        differs,
        dig,
        failed,
        git_output,
        glob_matches,
        headings,
        is_repository_name,
        job_name,
        jobs_of,
        links,
        listing,
        load_toml,
        loose_tags,
        make_calls,
        manual,
        naming,
        parse_toml,
        passed,
        permissions_of,
        release_key,
        released_versions,
        rules_of,
        said,
        searchable,
        skipped,
        slugify,
        step_label,
        steps_of,
        text_of,
        texts,
        tool,
        triggers,
        uploads,
        verdict,
        weight,
        without_comments,
        words,
    )
except ImportError as error:
    if error.name != "kanon_reader":
        raise
    sys.stderr.write(
        "error: kanon_reader.py of the same release of repo-kanon has to be next to "
        f"{Path(__file__).name}: copy the two files together\n"
    )
    raise SystemExit(2) from None
finally:
    sys.dont_write_bytecode = compiled

if TYPE_CHECKING:
    from collections.abc import Callable

    from kanon_reader import Data, MakeTarget, Outcome, Package

    CheckFn = Callable[["Repo"], Outcome]

VERSION = "0.6.1"
PAGES = "https://dmytropalahin.github.io/repo-kanon/"

# ID level profile title: the catalogue of references/*.md
RULES_TABLE = """
LAY-01 should/must core Each kind of file has one place
LAY-02 should/must starter `.gitignore` covers what must never be committed
LAY-03 should core `.gitattributes` decides line endings and what is binary
LAY-04 should core `.editorconfig` gives every editor the same rules
LAY-05 should/must starter The runtime and every dependency are pinned in files
LAY-06 must starter No secret, no private data, no large binary is tracked
LAY-07 should core Local configuration has a committed example
LAY-08 should core `docs/ARCHITECTURE.md` describes the design
LAY-09 should strict A decision that shapes the project is recorded
LAY-10 nice strict The layers of the code are checked by a test
LAY-11 should strict Third-party folders are named the same way everywhere
LAY-12 should core An agent finds the rules of the repository in `AGENTS.md`
QA-01 should/must core One command per task, listed by `make help`
QA-02 should/must core `make check` runs what CI runs
QA-03 should strict The maintenance commands are targets too
QA-04 should strict A target named anywhere exists
QA-05 should/must core The Git hooks a project configures get installed
QA-06 should/must core The basic hooks read every file
QA-07 should/must core A hook looks for secrets before a commit is made
QA-08 should core Configuration files are checked against their schema
QA-09 should/must core The workflows are linted like code
QA-10 should core Shell scripts pass shellcheck
QA-11 should core Markdown is linted with a committed configuration
QA-12 should/must core Formatting, linting and types run from the locked versions
QA-13 should core The tests run before a push, not before every commit
QA-14 should core No rule is switched off without its name and a reason
TST-01 must starter One command runs the whole test suite
TST-02 should core Coverage is measured and shown
TST-03 should core The tests run on every version the project supports
TST-04 should core A fixed bug has the test that reproduces it
TST-05 should core The tests need no network and no secret
TST-06 should core The built package is tested, not only the source tree
TST-07 nice strict Warnings are errors
TST-08 should strict The rulesets and the workflow they rely on agree
TST-09 should strict The workflows keep promises that no run checks
TST-10 should strict The hooks and the templates keep their shape
TST-11 should strict Links between the documents are checked without the network
TST-12 should strict The changelog and the commit validator have tests
DOC-01 must starter The README says what the project is and how to start
DOC-02 must starter A license file GitHub recognises
DOC-03 should/must core CONTRIBUTING is the manual of the repository
DOC-04 must starter SECURITY.md says how to report a weakness, and what protects the repository
DOC-05 should core A code of conduct
DOC-06 should/must starter A changelog says what each release changes
DOC-07 should core An issue starts from a form
DOC-08 should strict Every issue says Problem, Proposal, Done when
DOC-09 should core A pull request starts from a template
DOC-10 should strict The template has four parts
DOC-11 should core CODEOWNERS names an owner for every path
DOC-12 should core Every link of the documents opens
DOC-13 nice strict A heading has no invisible character
DOC-14 nice strict Translations of the README stay in step
DOC-15 nice core The README shows the project before it explains it
DOC-16 nice core SUPPORT.md says where to ask for help
DOC-17 should core Each community file exists once
DOC-18 should core A contributor knows what an AI may do here
FLOW-01 should/must core The default branch changes through pull requests only
FLOW-02 should strict Every change starts with an issue
FLOW-03 should strict A branch is named `<type>/<what>`
FLOW-04 should core Commit messages follow Conventional Commits
FLOW-05 should strict One emoji names the type of a commit
FLOW-06 should strict Small commits, one topic each
FLOW-07 should strict Commits and release tags are signed
FLOW-08 should core A pull request closes its issue and carries its changelog line
FLOW-09 should/must core A pull request merges when its checks are green on an up-to-date branch
FLOW-10 should core Versions follow Semantic Versioning, from one place
FLOW-11 should core A release is a pull request, then a tag on its merge commit
FLOW-12 should/must core A release tag is never moved or deleted
FLOW-13 should/must core An agent follows the same path, and asks before what cannot be undone
FLOW-14 should core Every open issue has a label
FLOW-15 nice strict An issue closes with every item of Done when ticked
FLOW-16 should core No pull request waits more than a month
CI-01 must starter CI runs on every pull request and every push to the default branch
CI-02 must starter The token can do nothing unless a job asks
CI-03 should/must starter Every job has a time limit
CI-04 should/must starter Checkout does not keep the token on disk
CI-05 should core One last job gathers the result of all the others
CI-06 should core A new push cancels the run it makes useless
CI-07 should/must core The lint job runs every hook on every file, and checks the commits
CI-08 should/must starter Dependencies are installed from the lock file only
CI-09 must starter No value from an event is pasted into a script
CI-10 must starter No privileged trigger runs code from a pull request
CI-11 should core A release is built from a version tag, after CI passes, without a cache
CI-12 must starter Write permissions exist only in the job that publishes
CI-13 nice strict Actions of the same repository are called with `$/`
CI-14 should core Container images are pinned by digest
CI-15 must starter A stranger cannot put an agent with rights to work
SEC-01 must starter Every action is pinned to a full commit hash
SEC-02 should core The workflows are locked with `gh actions-lock`
SEC-03 must starter Dependabot updates every ecosystem, after a cooldown
SEC-04 should core A pull request that adds a known vulnerability fails
SEC-05 should core Every published file carries its build provenance
SEC-06 must starter Packages are published without a stored token
SEC-07 should core The publishing environment accepts release tags only
SEC-08 nice core Scorecard measures the repository
SEC-09 must starter Secrets reach only the step that needs them
SEC-10 nice strict Hook revisions are frozen to commits
SEC-11 nice strict Each release has a list of what it contains
SEC-12 should core No security alert stays open
SEC-13 should core A new release waits before it is installed
SEC-14 should core A person confirms each publication
SEC-15 should core The files that steer agents have an owner and hide nothing
GH-01 should starter Description, topics and homepage are set
GH-02 nice core Features nobody uses are off
GH-03 should core The merge methods give the history the project wants
GH-04 must core The default branch is protected
GH-05 should/must core A ruleset protects the release tags
GH-06 must starter Secret scanning and push protection are on
GH-07 must starter Dependabot alerts and security updates are on
GH-08 should/must starter Private vulnerability reporting is on
GH-09 should core Code scanning analyses the code and the workflows
GH-10 must starter The default token of workflows is read-only and cannot approve
GH-11 should core GitHub refuses an action that is not pinned
GH-12 should core Workflows from outside contributors wait for approval
GH-13 nice strict Only the events the workflows use may start them
GH-14 should core Releases are immutable
GH-15 should core The community profile is complete
GH-16 nice core The repository has its own social preview
GH-17 nice core The labels the forms apply exist
GH-18 should strict One command applies every setting of this file
GH-19 nice core Every label says what it is for
GH-20 nice strict The owner gives defaults to every repository
GH-21 nice core An outsider keeps only a few pull requests open
"""

# what no script can see: the detail of a rule left to a person
MANUAL_NOTES: dict[str, str] = {
    "TST-05": "run the suite with the network off; a service runs in a container, an API answers from recordings",
    "FLOW-06": "read the commits of a recent pull request: the code, its tests, the documents and the changelog line apart",
}

SECTIONS: dict[str, tuple[str, str]] = {
    "LAY": ("structure", "Structure"),
    "QA": ("quality", "Quality"),
    "TST": ("tests", "Tests"),
    "DOC": ("docs", "Documents"),
    "FLOW": ("workflow", "Workflow"),
    "CI": ("ci", "CI"),
    "SEC": ("security", "Security"),
    "GH": ("github-settings", "GitHub settings"),
}
LEVELS = ("must", "should", "nice")
PROFILES = ("starter", "core", "strict")  # each holds the rules of the one before
MARKS: dict[str, str] = {
    PASS: "✓ pass",
    FAIL: "✗ fail",
    KNOWN: "• known",
    SKIP: "- skip",
    MANUAL: "? manual",
}
SMALL_HISTORY = 3
SMALL_PROJECT = 20
LARGE_FILE = 10 * MAX_FILE
COOLDOWN_DAYS = 7
DEFAULT_COOLDOWN = 3  # what Dependabot waits when nothing is set
MIN_TOPICS, MAX_TOPICS = 3, 20
MAX_DESCRIPTION = 350
FULL_HEALTH = 100
STALE_DAYS = 30
ALERT_DAYS = 7
GITLEAKS_TIMEOUT = 300
ACTIONS_APP = (
    15368  # the GitHub Actions app: the source a required check must come from
)
ADMIN_ROLE = 5  # actor_id of the repository role "admin" in a ruleset
KANON_MARK = "Copied from repo-kanon"
ROOT_CODE_ALLOWED = re.compile(
    r"^(?:conftest\.py|setup\.py|noxfile\.py|manage\.py|[\w.-]+\.config(?:\.[\w-]+)*\.[cm]?[jt]s"
    r"|(?:vitest|jest)\.[\w.-]+\.[cm]?[jt]s|\.[\w.-]+rc\.[cm]?[jt]s)$"
)
# the code a language keeps at the root, and the manifest that says so
ROOT_CODE_OF_THE_LANGUAGE = {"go.mod": r"\.go$", "Cargo.toml": r"^build\.rs$"}
ACTION_FILE = re.compile(r"^\.github/actions/.+/action\.ya?ml$")
THIRD_PARTY_NAMES = words(
    "vendor third_party third-party .claude/skills .agents/skills"
)
TEST_FOLDER = re.compile(
    r"(^|/)(tests?|__tests__|testing|testdata|test-data|specs?|fixtures?|__fixtures__)/"
)
SECRET_NAME = re.compile(
    r"(^|/)(\.env|\.env\.(?!example$|sample$|template$|dist$)[\w.-]+|id_(rsa|dsa|ecdsa|ed25519)"
    r"|[\w.-]+\.(pem|key|p12|pfx|jks|keystore)|credentials\.json|service[-_]account[\w.-]*\.json)$"
)
# a line of a .env that gives something away: a name that says so with a value, a value of letters
# and digits as long as a key, or an address with a password in it
ENV_SECRET = re.compile(
    r"^[^#\n=]*(?:secret|token|passw|pwd|private|credential|key|auth|dsn)\w*[ \t]*="
    r"[ \t]*['\"]?[^\s'\"#]|^[^#\n=]*=[ \t]*['\"]?(?=[\w+-]*\d)(?=[\w+-]*[a-z])[\w+-]{16,}"
    r"|://[^/\s:@]*:[^/\s@]+@",
    flags=re.IGNORECASE | re.MULTILINE,
)
# assembled so that this file does not look like a key to the hooks that search for one
PRIVATE_KEY = re.compile("-----BEGIN " + r"[A-Z ]*" + "PRIVATE KEY-----")
EXTERNAL_LINK = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//)")
SIGNATURE = re.compile(r"-----BEGIN (?:PGP|SSH) SIGNATURE-----")
SHA = re.compile(r"^[0-9a-f]{40}$")
USES_LINE = re.compile(
    r"""^\s*(?:-\s+)?uses:\s*['"]?(?P<ref>[^\s'"#]+)['"]?\s*(?:#\s*(?P<comment>.*))?$"""
)
REV_LINE = re.compile(
    r"""^\s*rev:\s*['"]?(?P<rev>[^\s'"#]+)['"]?\s*(?:#\s*(?P<comment>.*))?$"""
)
INJECTION = re.compile(r"\$\{\{\s*(github\.event\.|github\.head_ref|inputs\.)")
PR_SUBJECT = re.compile(r"^Merge pull request #\d+|\(#\d+\)\s*$")
PR_BRANCH = re.compile(r"^Merge pull request #\d+ from [^/\s]+/(?P<branch>\S+)")

# the code of a pull request, in a checkout or in a command
PR_HEAD = re.compile(
    r"github\.head_ref|pull_request\.(?:head|merge_commit_sha)|workflow_run\.(?:head_|pull_requests)"
    r"|refs/pull/|\bgh pr checkout\b|\bpull/[^\n]{1,80}?/(?:head|merge)\b"
)
# a condition that keeps the code of a fork out
OWN_CODE_ONLY = re.compile(
    r"workflow_run\.(?:event\s*[!=]=|pull_requests)"
    r"|head_repository\.(?:full_name|fork|id)|head\.repo\.(?:full_name|fork|id)"
)
LAST_MINOR = 99  # of Python 3, in a range of tox
SKIPS_PYTHON = re.compile(
    r"skip[_-]missing[_-]interpreters(?!\s*[= ]\s*false)|\btox\b.* -s\b", re.IGNORECASE
)
SECRET_SEARCH = re.compile(
    r"\b(?:gitleaks|trufflehog|detect-secrets|ggshield|secretlint)\b"
)
GUIDE = re.compile(r"^(?:(?:docs?|\.github)/(?:[\w-]+/)*)?[\w.-]+\.(?:md|rst|txt)$")
TOX_SOURCE = re.compile(
    r"^[ \t]*(?:skip_?sdist|no_package|use_?develop|skip_install)\s*=\s*(?:true|1)\b"
    r"|^[ \t]*package\s*=\s*[\"']?(?:editable|skip|external)\b",
    re.IGNORECASE | re.MULTILINE,
)
# one environment of tox, beside the one the others start from
TOX_ENVIRONMENT = re.compile(r"\[(?:testenv:|(?:tool\.tox\.)?env\.)")
# a source archive that CI builds, unpacks and installs: all of it is in the archive, or it fails
BUILDS_ARCHIVE = re.compile(r"-m build\b|\b(?:uv|hatch|poetry|flit|pdm) build\b")
UNPACKS_ARCHIVE = re.compile(
    r"\btar\s+-?(?=[a-z]*x)[a-z]+\s+(?:dist/|[\w.-]*\*)\S*\.tar\.gz\b"
)
INSTALLS = re.compile(r"\b(?:pip3? install|uv sync)\b")
# coverage that is measured, and coverage that somebody sees
MEASURED = re.compile(
    r"--cov\b|--coverage\b|\bcoverage (?:run|report|xml)\b|\b(?:c8|nyc)\b"
)
SHOWN = re.compile(
    r"GITHUB_STEP_SUMMARY|\bcodecov\b|\bcoveralls|--(?:cov-)?fail-under[= ][1-9]"
)
RENOVATE_FILES = words(
    "renovate.json renovate.json5 .github/renovate.json .github/renovate.json5 "
    ".renovaterc .renovaterc.json .renovaterc.json5"
)
RENOVATE_AGE = re.compile(r"""minimumReleaseAge["']?\s*:\s*["'](\d+\s*[a-z]+)["']""")
# presets kept in another repository or package: what they set is not in this one
RENOVATE_PRESET = re.compile(
    r"""["']((?:github|gitlab|gitea|local|npm)>[^"']+|@[\w-]+(?:/[^"']+)?)["']"""
)
DAYS_OF = {"s": 1 / 86400, "m": 1 / 1440, "h": 1 / 24, "d": 1, "w": 7, "mo": 30}
VERSION_KEY = re.compile(r"python|node|^py$")
KIND_KEY = {"python": re.compile(r"python|^py$"), "node": re.compile(r"node")}
# where a range of npm starts: >=20, ^20.19.0, ~18.3, 20.x, v22
NODE_FROM = re.compile(r"\s*(?:>=?|\^|~|=)?\s*v?(\d{1,4})(?:\.(\d{1,4}))?")
LONGEST_RANGE = 200
LONGEST_VERSION = 40  # of a version quoted from a manifest
PRIVILEGED = ("pull_request_target", "workflow_run")

# Conventional Commits, as tools/commit_msg.py reads them
COMMIT_TYPES = words("feat fix perf refactor docs test style ci build chore revert")
COMMIT_HEADER = re.compile(
    r"^(?:(?:(?:(?!\w)[^\x00-\x7F])+|:[a-z0-9_+-]+:) )*"
    rf"(?P<type>{'|'.join(COMMIT_TYPES)})"
    r"(?:\((?P<scope>[\w./-]+)\))?(?P<breaking>!)?: (?P<subject>\S.*)$"
)
GENERATED_COMMIT = re.compile(
    r"^(?:Merge (?:branch|branches|commit|pull request|remote-tracking branch|tag) "
    r"|Merge [0-9a-f]{7,40} into |Revert \"|(?:fixup|squash|amend)! )"
)
MAX_HEADER = 100
EMOJI: dict[str, str] = {
    "feat": "✨",
    "fix": "🐛",
    "perf": "⚡",
    "refactor": "♻",
    "docs": "📝",
    "test": "✅",
    "style": "🎨",
    "ci": "👷",
    "build": "👷",
    "chore": "🔧",
    "release": "🚀",
    "revert": "⏪",
}
BREAKING = "💥"
VARIATION = "\ufe0f"
BRANCH_NAME = re.compile(rf"^(?:{'|'.join(COMMIT_TYPES)})/[a-z0-9][a-z0-9._-]*$")
# a version that is not a release: 0.3.0.dev1, 1.0.0-rc.1, 2.0.0a1
DEVELOPMENT = re.compile(
    r"(?:dev|alpha|beta|snapshot|next|canary|rc|\d[ab]\d|-)", re.IGNORECASE
)


# ---- the rules


@dataclass(frozen=True)
class Rule:
    """One rule of the catalogue."""

    rule_id: str
    level: str
    profile: str
    title: str
    strict_level: str

    def under(self, profile: str) -> Rule:
        """The rule at the level it has in a profile: strict asks more of a style."""
        return replace(self, level=self.strict_level) if profile == "strict" else self

    @property
    def prefix(self) -> str:
        """LAY, QA, TST, DOC, FLOW, CI, SEC or GH."""
        return self.rule_id.split(sep="-")[0]

    @property
    def section(self) -> str:
        """The name of the reference file, without .md."""
        return SECTIONS[self.prefix][0]

    @property
    def keys(self) -> set[str]:
        """What --only calls it: its id, or its section."""
        title = SECTIONS[self.prefix][1]
        return {self.section, *map(str.lower, (self.rule_id, self.prefix, title))}


def load_rules() -> list[Rule]:
    """The catalogue, in the order of the references."""
    rules: list[Rule] = []
    for line in RULES_TABLE.strip().splitlines():
        rule_id, levels, profile, title = line.split(maxsplit=3)
        # "should/must": should in core, must in strict
        level, _, strict_level = levels.partition("/")
        rules.append(
            Rule(
                rule_id=rule_id,
                level=level,
                profile=profile,
                title=title,
                strict_level=strict_level or level,
            )
        )
    return rules


RULES: list[Rule] = load_rules()
CHECKS: dict[str, CheckFn] = {}


# a rule does not apply to a repository that lacks what it is about
NEEDS: dict[str, str] = {
    "workflow_files": "no workflow",
    "makes_releases": "the project makes no release",
    "holds_code": "no code: no manifest",
}


def check(rule_id: str, needs: str = "") -> Callable[[CheckFn], CheckFn]:
    """Register the function that checks a rule, and what a repository needs for it to apply.

    RULES says what each rule asks: a check has a docstring when there is more to know.
    """

    def register(function: CheckFn) -> CheckFn:
        def run(repo: Repo) -> Outcome:
            if needs and not getattr(repo, needs):
                return skipped(NEEDS[needs])
            try:
                return function(repo)
            except SettledError as settled:
                return settled.outcome

        CHECKS[rule_id] = run
        return function

    return register


def pypi_attests(text: str) -> bool:
    """Whether a workflow uploads with pypa/gh-action-pypi-publish, which attests
    what it uploads (PEP 740) unless told not to."""
    return bool(
        re.search(r"pypa/gh-action-pypi-publish", text)
        and not re.search(r"attestations:\s*false", text)
    )


def publishes_files(repo: Repo) -> bool:
    """Whether the release workflow publishes files: to a release, or to a registry."""
    if not repo.release_workflow:
        return False
    text = repo.read(repo.release_workflow)
    return bool(RELEASE_STEP.search(text)) or uploads(text)


def days_since(value: object) -> float | None:
    """Days since a time GitHub gives (ISO 8601), or None when it is not one."""
    try:
        moment: dt.datetime = dt.datetime.fromisoformat(
            text_of(value).replace("Z", "+00:00")
        )
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.timezone.utc)
    return (dt.datetime.now(tz=dt.timezone.utc) - moment).total_seconds() / 86400


def in_days(value: object, unit: str = "d") -> float:
    """A time as days: a number of this unit, or a text such as 3 days, 36h or P3D."""
    text = text_of(value).lower()
    if re.match(r"\d{4}-\d\d", text):
        return math.inf  # a date: nothing newer comes at all
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*(mo|[smhdw]|$)", text)
    return sum(float(number) * DAYS_OF[name or unit] for number, name in parts)


def only_public(repo: Repo, what: str = "") -> None:
    """Skip a rule of public repositories when this one is private."""
    if repo.public is False:
        raise SettledError(skipped(f"a private repository{what}"))


# ==== the checks
# ---- structure


@check("LAY-01")
def check_lay_01(repo: Repo) -> Outcome:
    """Code is not loose at the root, but for the code its language keeps there."""
    prescribed = [
        pattern
        for manifest, pattern in ROOT_CODE_OF_THE_LANGUAGE.items()
        if repo.has(manifest)
    ]
    loose = [
        name
        for name in repo.files
        if "/" not in name
        and name.endswith(CODE_SUFFIXES)
        and not ROOT_CODE_ALLOWED.match(name)
        and not any(re.search(pattern, name) for pattern in prescribed)
    ]
    if loose:
        return failed(
            f"code at the root: {listing(loose)}; move it under src/, tools/ or scripts/"
        )
    tops = sorted({name.split("/")[0] + "/" for name in repo.files if "/" in name})
    return passed(f"top-level folders: {', '.join(tops)}" if tops else "no folder yet")


# where a project names the library that reads its .env
ENV_USERS = ("pyproject.toml", "requirements.txt", "package.json")


# what the tools of a stack leave behind, for .gitignore
IGNORED_OF = {
    "python": ("Python", ("__pycache__", ".venv")),
    "node": ("Node", ("node_modules",)),
}


def at(home: str, problem: str) -> str:
    """A problem, named with the folder of its project: backend: no .python-version."""
    return f"{home[:-1]}: {problem}" if home else problem


@check("LAY-02")
def check_lay_02(repo: Repo) -> Outcome:
    text = repo.read(".gitignore")
    if not text:
        return failed(".gitignore is missing")
    groups: dict[str, tuple[str, ...]] = {}
    if repo.profile == "strict":
        # in core these two may live in the global ignore file of each person
        groups["the operating system"] = (".DS_Store", "Thumbs.db")
        groups["the editors"] = (".idea", ".vscode", ".swp")
    if (
        repo.profile == "strict"
        or any(path.rpartition("/")[2].startswith(".env") for path in repo.files)
        or any(
            "dotenv" in repo.read(name) for name in ENV_USERS if name in repo.file_set
        )
    ):
        groups["secrets"] = (".env",)
    problems = [
        f"nothing for {what} ({', '.join(patterns)})"
        for what, patterns in groups.items()
        if not any(pattern in text for pattern in patterns)
    ]
    for kind, (what, patterns) in IGNORED_OF.items():
        for home in repo.homes[kind]:
            # a project below the root may keep a .gitignore of its own
            own = text + repo.read(f"{home}.gitignore" if home else None)
            if not any(pattern in own for pattern in patterns):
                problems.append(at(home, f"nothing for {what} ({', '.join(patterns)})"))
    ignored = repo.out("ls-files", "-ci", "--exclude-standard")
    if ignored.strip():
        problems.append(
            f"tracked files that .gitignore ignores: {listing(ignored.split())}"
        )
    return verdict(problems)


WILD = re.compile(r"[*?\[]")


def generated(locks: list[str], rules: list[tuple[str, str]]) -> set[str]:
    """The lock files that .gitattributes marks as generated, each pattern read as Git reads it.

    Without a slash a pattern names a file in any folder. A slash at its start or in its
    middle ties it to the root. One at its end names a folder, and gives no file an attribute.
    """
    patterns = [
        pattern
        for pattern, line in rules
        if "linguist-generated" in line and not pattern.endswith("/")
    ]
    tied = [pattern.lstrip("/") for pattern in patterns if "/" in pattern]
    loose = [pattern for pattern in patterns if "/" not in pattern]
    # a lock file has one of a few names: no pattern is compared with every path
    anywhere = {
        name
        for name in {lock.rpartition("/")[2] for lock in locks}
        if any(fnmatch.fnmatch(name, pattern) for pattern in loose)
    }
    exact = {pattern for pattern in tied if not WILD.search(pattern)}
    globs = [pattern for pattern in tied if WILD.search(pattern)][:MAX_GLOBS]
    return {
        lock
        for lock in locks
        if lock.rpartition("/")[2] in anywhere
        or lock in exact
        or any(glob_matches(glob, lock) for glob in globs)
    }


@check("LAY-03")
def check_lay_03(repo: Repo) -> Outcome:
    """.gitattributes sets LF, marks lock files generated, and nothing is stored with CRLF."""
    text = repo.read(".gitattributes")
    if not text:
        return failed(".gitattributes is missing")
    problems: list[str] = []
    if not re.search(r"^\*\s+text=auto\b.*\beol=lf\b", text, flags=re.MULTILINE):
        problems.append("no line '* text=auto eol=lf'")
    rules = [
        (parts[0], line)
        for line in text.splitlines()
        if (parts := line.split()) and not line.startswith("#")
    ]
    marked = generated(repo.locks, rules)
    problems.extend(
        f"{lock} is not marked linguist-generated"
        for lock in repo.locks
        if lock not in marked
    )
    eol = repo.out("ls-files", "--eol")
    crlf = [
        line.split("\t")[-1]
        for line in eol.splitlines()
        if re.match(r"i/(crlf|mixed)", line)
    ]
    if crlf:
        problems.append(f"stored with CRLF: {listing(crlf)}")
    return verdict(problems)


@check("LAY-04")
def check_lay_04(repo: Repo) -> Outcome:
    text = repo.read(".editorconfig")
    if not text:
        return failed(".editorconfig is missing")
    problems: list[str] = []
    if not re.search(
        r"^\s*root\s*=\s*true\b", text, flags=re.MULTILINE | re.IGNORECASE
    ):
        problems.append("no 'root = true'")
    star = re.search(
        r"^\[\*\]\s*$(.*?)(?=^\[|\Z)", text, flags=re.MULTILINE | re.DOTALL
    )
    if not star or not re.search(
        r"^\s*end_of_line\s*=\s*lf\b", star[1], flags=re.MULTILINE
    ):
        problems.append(
            "the [*] section does not set end_of_line = lf, as .gitattributes does"
        )
    return verdict(problems)


@check("LAY-05")
def check_lay_05(repo: Repo) -> Outcome:
    """The runtime where the code lives, a lock file at the root and in each project of its own."""
    alone = [project for project in repo.projects if repo.depends(project)]
    if not repo.holds_code and not alone:
        return skipped("no manifest (pyproject.toml, package.json)")
    problems: list[str] = []
    # the tools look for these files in the folder of the project, then above it
    problems += [
        at(home, "no .python-version")
        for home in repo.homes["python"]
        if not repo.has(f"{home}.python-version", ".python-version")
    ]
    for home in repo.homes["node"]:
        named = repo.has(
            f"{home}.nvmrc", f"{home}.node-version", ".nvmrc", ".node-version"
        )
        if not (named or repo.manifest(f"{home}package.json").get("packageManager")):
            problems.append(at(home, "no .nvmrc and no packageManager in package.json"))
    if repo.at_root and not repo.lock_files:
        problems.append("no lock file (uv.lock, package-lock.json, pnpm-lock.yaml)")
    locks = list(repo.lock_files)
    for project in alone:
        found = repo.locks_of(project)
        locks += found
        if not found:
            problems.append(f"{project.path} has no lock file")
    if not locks:
        return verdict(problems, "no project names a dependency to lock")
    more = f" and {len(locks) - MAX_LISTED} more" if len(locks) > MAX_LISTED else ""
    return verdict(
        problems,
        f"lock file {', '.join(locks[:MAX_LISTED])}{more}; compare it with the manifest: uv lock --check, npm ci --dry-run",
    )


def holds_no_secret(repo: Repo, name: str) -> bool:
    """Whether a tracked .env can be read, and sets nothing that is named or written like a secret."""
    return (
        posixpath.basename(name).startswith(".env")
        and name in repo.text_files
        and not ENV_SECRET.search(repo.read(name))
    )


def sized(repo: Repo, names: list[str]) -> str:
    """The names of some files, each with its size."""
    return listing([f"{name} ({repo.size(name) // 1024} KB)" for name in names])


@check("LAY-06")
def check_lay_06(repo: Repo) -> Outcome:
    """No large file, no file named like a secret, no private key; gitleaks when installed."""
    problems: list[str] = []
    limit = MAX_FILE if repo.profile == "strict" else LARGE_FILE
    over = [name for name in repo.files if repo.size(name) > MAX_FILE]
    large = [name for name in over if repo.size(name) > limit]
    if large:
        problems.append(f"over {limit // MAX_FILE} MB: {sized(repo, large)}")
    named = [name for name in repo.files if SECRET_NAME.search(name)]
    keys = [name for name in repo.text_files if PRIVATE_KEY.search(repo.read(name))]
    # a test suite holds certificates and .env files of its own: a person looks once
    samples = sorted(
        {name for name in named + keys if TEST_FOLDER.search(name)}
        | {name for name in named if holds_no_secret(repo, name)}
    )
    secretish = [name for name in named if name not in samples]
    if secretish:
        problems.append(f"named like a secret: {listing(secretish)}")
    keys = [name for name in keys if name not in samples]
    if keys:
        problems.append(f"a private key in: {listing(keys)}")
    gitleaks = tool("gitleaks")
    note = (
        "the history was not scanned: install gitleaks, then gitleaks git --no-banner"
    )
    if gitleaks and repo.is_git:
        try:
            result = subprocess.run(
                [
                    gitleaks,
                    "git",
                    "--no-banner",
                    "--redact",
                    "--log-level",
                    "error",
                    ".",
                ],
                cwd=repo.root,
                capture_output=True,
                text=True,
                check=False,
                timeout=GITLEAKS_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            note = "gitleaks did not finish in time"
        else:
            note = "gitleaks found nothing in the history"
            if result.returncode == 1:
                problems.append(
                    "gitleaks finds a secret in the history: gitleaks git --no-banner -v"
                )
            elif result.returncode != 0:
                note = "gitleaks could not run: gitleaks git --no-banner"
    if samples:
        note = f"look once that these open nothing real: {listing(samples)}; {note}"
    if len(over) > len(large):
        heavy = [name for name in over if repo.size(name) <= limit]
        note = f"every clone pays for the files over 1 MB: {sized(repo, heavy)}; {note}"
    return verdict(problems, note)


@check("LAY-07")
def check_lay_07(repo: Repo) -> Outcome:
    names = repo.env_names
    usual = sorted(repo.env_read - names)
    if not names and not repo.reads_environment:
        return skipped(
            f"the code reads only what the system sets: {listing(usual)}"
            if usual
            else "the code reads no environment variable"
        )
    example = repo.has(".env.example", ".env.sample", ".env.template")
    if not names and usual and not example:
        return manual(
            f"by name the code reads only what the system sets ({listing(usual)}): see by hand "
            "whether what it reads through a mapping is a setting of the project"
        )
    examples = repo.read(example) + "".join(
        repo.read(name) for name in repo.files if name.startswith("conf/example/")
    )
    problems: list[str] = []
    if not examples:
        problems.append("no .env.example")
    else:
        missing = sorted(name for name in names if name not in examples)
        if missing:
            problems.append(f"the example does not name {listing(missing)}")
    if repo.is_git and repo.git("check-ignore", "-q", ".env") is None:
        problems.append(".env is not ignored")
    if not names and not problems:
        return manual(
            "the code reads the environment through a mapping: check by hand that the example names every variable"
        )
    return verdict(problems)


ARCHITECTURE_PARTS: dict[str, str] = {
    "goals": r"\bgoals?\b",
    "non-goals": r"non-goals?",
    "how the parts work together": r"how it works|pipeline|components|overview|design|parts",
    "the repository layout": r"layout|structure|repository",
    "the quality gates": r"quality|gates?",
    "CI/CD": r"ci/cd|\bci\b|continuous",
    "versioning and releases": r"version|release",
}


@check("LAY-08", "holds_code")
def check_lay_08(repo: Repo) -> Outcome:
    text = repo.read("docs/ARCHITECTURE.md")
    if not text:
        return failed("docs/ARCHITECTURE.md is missing")
    titles = " | ".join(heading.lower() for _, _, heading in headings(text))
    missing = [
        part
        for part, pattern in ARCHITECTURE_PARTS.items()
        if not re.search(pattern, titles)
    ]
    return verdict([f"no section about {part}" for part in missing])


ADR_NAME = re.compile(r"^docs/adr/(\d{4})-[a-z0-9][a-z0-9-]*\.md$")


@check("LAY-09")
def check_lay_09(repo: Repo) -> Outcome:
    records = [name for name in repo.files if ADR_NAME.match(name)]
    if not records:
        return failed("docs/adr/ holds no record NNNN-title.md")
    problems: list[str] = []
    numbers = [int(match[1]) for name in records if (match := ADR_NAME.match(name))]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append("the records are not numbered from 0001 without a gap")
    index = repo.read("docs/adr/README.md")
    if not index:
        problems.append("docs/adr/README.md is missing")
    for name in records:
        text = repo.read(name)
        missing = [part for part in ("Status", "Date") if part not in text]
        missing += [
            part
            for part in ("Context", "Decision", "Consequences")
            if not re.search(rf"^##\s+{part}", text, flags=re.MULTILINE)
        ]
        if missing:
            problems.append(f"{Path(name).name} has no {', '.join(missing)}")
        if index and Path(name).name not in index:
            problems.append(f"the index does not list {Path(name).name}")
    return verdict(problems, f"{len(records)} record(s)")


@check("LAY-10", "holds_code")
def check_lay_10(repo: Repo) -> Outcome:
    pattern = re.compile(
        r"ast\.ImportFrom|importlinter|import-linter|dependency-cruiser|eslint-plugin-boundaries"
    )
    found = [name for name in repo.test_files if pattern.search(repo.read(name))]
    found += [
        f"{home}pyproject.toml (import-linter)"
        for home in repo.homes["python"]
        if "importlinter" in repo.read(f"{home}pyproject.toml")
    ]
    if found:
        return passed(f"layers checked by {found[0]}")
    return manual(
        "if the code is split into layers, add the layer test of the stack reference"
    )


def third_party_texts(repo: Repo) -> dict[str, str]:
    """The part of each of the five files that lists the folders other projects own."""
    named: dict[str, str] = {}
    if repo.has(".editorconfig"):
        named[".editorconfig"] = " ".join(
            re.findall(r"^\[.*\]\s*$", repo.read(".editorconfig"), flags=re.MULTILINE)
        )
    if repo.has(".gitattributes"):
        named[".gitattributes"] = " ".join(
            line.split()[0]
            for line in repo.read(".gitattributes").splitlines()
            if line.strip() and not line.startswith("#")
        )
    if repo.precommit is not None:
        named[".pre-commit-config.yaml"] = said(repo.precommit, "exclude")
    markdownlint = repo.has(".markdownlint-cli2.yaml", ".markdownlint-cli2.yml")
    if markdownlint:
        named[markdownlint] = " ".join(texts(repo.yaml(markdownlint).get("ignores")))
    lychee = repo.has(".lychee.toml", "lychee.toml")
    if lychee:
        held = load_toml(repo.read(lychee))
        named[lychee] = " ".join(texts(held.get("exclude_path")))
    return {name: text.replace("\\", "") for name, text in named.items()}


@check("LAY-11")
def check_lay_11(repo: Repo) -> Outcome:
    texts = third_party_texts(repo)
    named = {
        name: {
            folder
            for folder in THIRD_PARTY_NAMES
            if re.search(rf"(^|[^\w.-]){re.escape(folder)}([^\w-]|$)", text)
        }
        for name, text in texts.items()
    }
    every = set().union(*named.values()) if named else set()
    if not every:
        return passed("no third-party folder is named")
    problems = [
        f"{name} does not name {', '.join(sorted(every - folders))}"
        for name, folders in named.items()
        if every - folders
    ]
    return verdict(problems, f"{', '.join(sorted(every))} in {len(named)} files")


@check("LAY-12")
def check_lay_12(repo: Repo) -> Outcome:
    text = repo.read("AGENTS.md").lower()
    if not text:
        return failed("AGENTS.md is missing")
    problems: list[str] = []
    if "make check" not in text and not re.search(
        r"`[^`]*\b(check|test)\b[^`]*`", text
    ):
        problems.append("names no command that runs the checks")
    problems.extend(
        f"does not mention the {word}"
        for word in ("issue", "branch", "pull request")
        if word not in text
    )
    if not re.search(r"conventional commits|feat\(|commit message", text):
        problems.append("does not give the commit convention")
    if not all(word in text for word in ("merge", "release", "setting")):
        problems.append(
            "does not say that merging, releasing and changing settings wait for a request"
        )
    # Claude Code reads .claude/CLAUDE.md too; an import is relative to its own folder
    for name, line in (
        ("CLAUDE.md", "@AGENTS.md"),
        (".claude/CLAUDE.md", "@../AGENTS.md"),
    ):
        claude = repo.read(name)
        if claude and line not in claude:
            problems.append(f"{name} does not import {line}")
    return verdict(problems)


# ---- quality


@check("QA-01")
def check_qa_01(repo: Repo) -> Outcome:
    """make alone prints the help, and every target has a description; core accepts another list."""
    makefile = repo.makefile
    if repo.profile != "strict" and repo.own_runner:
        names = [item.name for item in repo.commands if item.runner == repo.own_runner]
        return passed(f"{repo.own_runner} lists the commands: {listing(names)}")
    if not makefile.targets:
        return failed("no Makefile")
    problems: list[str] = []
    if makefile.default != "help":
        problems.append("`make` alone does not print the help (.DEFAULT_GOAL := help)")
    silent = sorted(
        name
        for name in makefile.phony
        if name in makefile.targets and not makefile.targets[name].description
    )
    if silent:
        problems.append(f"targets without '## description': {listing(silent)}")
    return verdict(problems, f"{len(makefile.targets)} targets")


def own_runner_problems(repo: Repo) -> list[str]:
    """What the commands of a project without a Makefile lack: a test and a lint that CI calls."""
    problems: list[str] = []
    for role in ("lint", "test"):
        fitting = [item for item in repo.commands if item.does(role)]
        command = repo.offered(role)
        if command is None:
            problems.append(f"no command to {role}")
        elif repo.workflow_files and not any(
            item.how in repo.called_in_ci for item in fitting
        ):
            problems.append(f"CI does not call `{command.how}`")
    return problems


@check("QA-02")
def check_qa_02(repo: Repo) -> Outcome:
    """The usual targets exist, check runs lint and test, and CI calls them."""
    if repo.profile != "strict" and repo.own_runner:
        called = sorted(
            item.how
            for item in repo.commands
            if item.how in repo.called_in_ci
            and (item.does("test") or item.does("lint"))
        )
        return verdict(
            own_runner_problems(repo),
            f"CI calls {listing(called)}" if called else "no workflow calls them yet",
        )
    targets: dict[str, MakeTarget] = repo.makefile.targets
    if not targets:
        return failed("no Makefile")
    needed = ["setup", "lint", "check", "clean", "update"]
    needed += ["test"] if repo.holds_code or repo.test_files else []
    needed += ["coverage"] if repo.holds_code else []
    needed += ["build"] if repo.builds_package else []
    problems = [f"no target {name}" for name in needed if name not in targets]
    runs = repo.make_closure(["check"])
    problems.extend(
        f"`make check` does not run `make {name}`"
        for name in ("lint", "test")
        if name in targets and name not in runs
    )
    ci = repo.read(repo.ci_workflow)
    if ci and not re.search(r"make (lint|check)\b", ci):
        problems.append("CI does not call `make lint`")
    if ci and "test" in targets and not re.search(r"make (test|coverage|check)\b", ci):
        problems.append("CI does not call `make test`")
    return verdict(problems)


@check("QA-03")
def check_qa_03(repo: Repo) -> Outcome:
    if not repo.makefile.targets:
        return failed("no Makefile")
    names = (
        "commits",
        "changelog",
        "notes",
        "release-check",
        "links",
        "github-settings",
        "rulesets",
        "rulesets-check",
        "audit",
    )
    missing = [name for name in names if name not in repo.makefile.targets]
    return verdict(naming("no target", missing))


@check("QA-04")
def check_qa_04(repo: Repo) -> Outcome:
    """Every `make <target>` written in a document, a workflow or a hook exists."""
    if not repo.makefile.targets:
        return failed("no Makefile")
    sources = [
        (name, snippet)
        for name in repo.files
        if name.endswith(".md") and not VENDORED.match(name)
        for snippet in code_texts(repo.read(name))
    ]
    sources += [(".github/workflows", run) for run in repo.run_texts]
    sources += [(".pre-commit-config.yaml", hook.entry) for hook in repo.hooks]
    unknown: list[str] = []
    for where, snippet in sources:
        for line in snippet.splitlines():
            command = line.split(" #")[0]
            unknown.extend(
                f"make {target} ({where})"
                for target in make_calls(command)
                if target not in repo.makefile.targets
            )
    return verdict(sorted(set(unknown)))


def hooks_installed(repo: Repo) -> Outcome:
    """Whether every hook the project configures is installed, whatever manages them."""
    manager, stages = repo.managed_hooks
    if repo.precommit is None:
        needed = as_dict(repo.package_json.get("devDependencies"))
        scripts = "\n".join(item.body for item in repo.commands)
        told = any(
            re.search(r"\blefthook install\b", repo.read(name))
            for name in repo.files
            if manager == "lefthook" and GUIDE.match(name)
        )
        # the npm package of lefthook installs the hooks by itself
        if (
            re.search(rf"\b{manager}\b", scripts)
            or told
            or (manager == "lefthook" and manager in needed)
        ):
            return passed(f"{manager}: {', '.join(stages)}")
        return failed(f"nothing installs the hooks of {manager} (a prepare script)")
    kinds = texts(repo.precommit.get("default_install_hook_types")) or ["pre-commit"]
    used = {stage for hook in repo.hooks for stage in hook.stages}
    problems = [
        f"default_install_hook_types lacks {kind}, and a hook runs then"
        for kind in GIT_HOOKS
        if kind in used and kind not in kinds
    ]
    install = re.compile(r"\b(?:pre-commit|prek) install\b")
    if not any(install.search(item.body) for item in repo.commands) and not any(
        install.search(repo.read(name)) for name in repo.files if GUIDE.match(name)
    ):
        problems.append("no command and no document says `pre-commit install`")
    return verdict(problems)


@check("QA-05")
def check_qa_05(repo: Repo) -> Outcome:
    """The hooks get installed: in strict three kinds, by pre-commit, from make setup."""
    config = repo.precommit
    if repo.profile != "strict" and (config is not None or repo.managed_hooks[0]):
        return hooks_installed(repo)
    if config is None:
        return failed(".pre-commit-config.yaml is missing")
    kinds = texts(config.get("default_install_hook_types"))
    problems = [
        f"default_install_hook_types lacks {kind}"
        for kind in ("pre-commit", "commit-msg", "pre-push")
        if kind not in kinds
    ]
    if not config.get("minimum_pre_commit_version"):
        problems.append("no minimum_pre_commit_version")
    setup: MakeTarget | None = repo.makefile.targets.get("setup")
    recipe = " ".join(setup.recipe) if setup else ""
    if not re.search(r"(pre-commit|prek) install", recipe):
        problems.append(
            "`make setup` does not run `pre-commit install --install-hooks`"
        )
    return verdict(problems)


BASIC_HOOKS = words(
    "check-yaml check-merge-conflict check-case-conflict "
    "check-illegal-windows-names check-symlinks destroyed-symlinks "
    "check-executables-have-shebangs check-shebang-scripts-are-executable "
    "check-added-large-files detect-private-key fix-byte-order-marker "
    "end-of-file-fixer trailing-whitespace mixed-line-ending"
)


@check("QA-06")
def check_qa_06(repo: Repo) -> Outcome:
    """The hooks of pre-commit-hooks are on, with their arguments."""
    if repo.precommit is None:
        if repo.profile != "strict" and repo.managed_hooks[0]:
            return manual(
                f"{repo.managed_hooks[0]} runs the hooks: see that one stops a conflict "
                "marker, a large file and a private key"
            )
        return failed(".pre-commit-config.yaml is missing")
    needed = list(BASIC_HOOKS)
    needed += (
        ["check-toml"] if any(name.endswith(".toml") for name in repo.files) else []
    )
    needed += (
        ["check-json"] if any(name.endswith(".json") for name in repo.files) else []
    )
    ids = {hook.hook_id for hook in repo.hooks}
    problems = (
        [f"no hook {', '.join(name for name in needed if name not in ids)}"]
        if set(needed) - ids
        else []
    )
    large = repo.hook("check-added-large-files")
    if large and not {"--maxkb=1024", "--enforce-all"} <= set(large.args):
        problems.append("check-added-large-files lacks --maxkb=1024 --enforce-all")
    endings = repo.hook("mixed-line-ending")
    if endings and "--fix=lf" not in endings.args:
        problems.append("mixed-line-ending lacks --fix=lf")
    return verdict(problems)


@check("QA-07")
def check_qa_07(repo: Repo) -> Outcome:
    hook = repo.hook(
        "gitleaks",
        "gitleaks-docker",
        "gitleaks-system",
        "trufflehog",
        "detect-secrets",
        "ggshield",
    )
    if hook is None and repo.profile != "strict":
        hook = next(
            (item for item in repo.hooks if SECRET_SEARCH.search(item.text)), None
        )
    return (
        passed(hook.hook_id)
        if hook
        else failed("no hook searches for secrets (gitleaks)")
    )


@check("QA-08")
def check_qa_08(repo: Repo) -> Outcome:
    needed: list[str] = []
    if repo.workflow_files:
        needed += ["check-github-workflows", "check-github-workflows-require-timeout"]
    if repo.has(".github/dependabot.yml", ".github/dependabot.yaml"):
        needed.append("check-dependabot")
    if repo.issue_forms:
        needed.append("check-github-issue-forms")
    if repo.has(
        ".github/ISSUE_TEMPLATE/config.yml", ".github/ISSUE_TEMPLATE/config.yaml"
    ):
        needed.append("check-github-issue-config")
    if not needed:
        return skipped("no file of GitHub to check against a schema")
    missing = [name for name in needed if repo.hook(name) is None]
    return verdict(naming("no hook", missing))


@check("QA-09", "workflow_files")
def check_qa_09(repo: Repo) -> Outcome:
    problems: list[str] = []
    names = "actionlint actionlint-docker actionlint-system arbitre jactionlint"
    if not repo.runs(*names.split()):
        problems.append("no actionlint hook")
    if not repo.runs("zizmor", "zizmor-action"):
        problems.append("no zizmor hook")
    note = (
        ""
        if repo.hook("shellcheck")
        else "install shellcheck so that actionlint reads the run steps"
    )
    return verdict(problems, note)


# folders of data: what is in them is read by a test, and nobody runs it
TEST_DATA = re.compile(
    r"(?:fixtures?|__fixtures__|test[-_]?data|snapshots?|__snapshots__)$"
)


def is_shell_script(repo: Repo, name: str) -> bool:
    """A script of the shell by its ending, or by its first line when it has none."""
    *folders, base = name.split("/")
    if any(map(TEST_DATA.match, folders)):
        return False
    ending = base.lstrip(".").rpartition(".")[1]
    return base.endswith((".sh", ".bash")) or bool(
        not ending and re.match(r"#!.*\b(ba)?sh\b", repo.read(name)[:80])
    )


@check("QA-10")
def check_qa_10(repo: Repo) -> Outcome:
    scripts = [name for name in repo.text_files if is_shell_script(repo, name)]
    if not scripts:
        return skipped("no shell script")
    if not repo.runs("shellcheck"):
        return failed(f"no shellcheck hook for {listing(scripts)}")
    return passed(f"{len(scripts)} script(s)")


@check("QA-11")
def check_qa_11(repo: Repo) -> Outcome:
    config = repo.has(
        ".markdownlint-cli2.yaml",
        ".markdownlint-cli2.jsonc",
        ".markdownlint-cli2.cjs",
        ".markdownlint.yaml",
        ".markdownlint.json",
    )
    problems = [] if config else ["no .markdownlint-cli2.yaml"]
    if not repo.runs("markdownlint-cli2", "markdownlint", "markdownlint-cli2-docker"):
        problems.append("no markdownlint-cli2 hook")
    return verdict(problems)


TOOL_ROLES: dict[str, dict[str, str]] = {
    "python": {
        "formatter": r"^ruff-format\b|ruff format|\bblack\b",
        "linter": r"^ruff(-check)?\b(?!-format)|ruff check|flake8|pylint",
        "type checker": r"^(ty|mypy|pyright|basedpyright)\b|\bty check\b|\bmypy\b|\bpyright\b",
    },
    "node": {
        "formatter": r"prettier|biome|oxfmt|dprint|\bxo\b",
        "linter": r"eslint|biome|oxlint|\bxo\b",
        "type checker": r"\btsc\b|vue-tsc|\btsgo\b",
    },
}
THROUGH_LOCK = re.compile(
    r"^(uv run|poetry run|pdm run|hatch run|pnpm|npm|npx|yarn|bun|bunx)\b"
)


@check("QA-12", "holds_code")
def check_qa_12(repo: Repo) -> Outcome:
    """A formatter, a linter and a type checker run as local hooks, through the package manager."""
    problems: list[str] = []
    typed = any(name.endswith((".ts", ".tsx", ".mts")) for name in repo.files)
    for stack in ("python", "node"):
        if not getattr(repo, stack):
            continue
        for role, pattern in TOOL_ROLES[stack].items():
            matching = [
                hook
                for hook in repo.hooks
                if hook.source != repo.managed_hooks[0]
                and re.search(pattern, hook.text)
            ]
            if not matching and repo.profile != "strict":
                if role == "type checker" and stack == "node" and not typed:
                    continue
                # another manager of hooks, or CI, runs the tool of the project
                elsewhere = [
                    locked or stack == "node"
                    for line, locked in repo.checking
                    if re.search(pattern, line)
                ]
                if elsewhere:
                    if not any(elsewhere):
                        problems.append(f"the {role} does not run from the lock file")
                    continue
            if not matching:
                problems.append(f"no {role} hook ({stack})")
            problems.extend(
                f"{hook.hook_id} runs from {hook.source}, not from the lock file"
                for hook in matching
                if hook.source != "local" or not THROUGH_LOCK.match(hook.entry)
            )
    return verdict(sorted(set(problems)))


TEST_HOOK = re.compile(
    r"\bpytest\b|\bvitest\b|\bjest\b|\b(npm|pnpm|yarn|bun) (run )?test\b|make test\b|go test"
)


@check("QA-13")
def check_qa_13(repo: Repo) -> Outcome:
    """The hook of the tests runs before a push only."""
    if not (repo.holds_code or repo.test_files):
        return skipped("no code and no tests")
    # `vitest related` runs the tests of the files of a commit only: it is quick
    hooks = [
        hook
        for hook in repo.hooks
        if any(
            TEST_HOOK.search(line) and " related" not in line
            for line in hook.text.splitlines()
        )
    ]
    if not hooks:
        return failed("no hook runs the tests before a push")
    wrong = [hook.hook_id for hook in hooks if hook.stages != ("pre-push",)]
    return verdict(
        [f"{', '.join(wrong)} does not have stages: [pre-push]"] if wrong else []
    )


@check("QA-14")
def check_qa_14(repo: Repo) -> Outcome:
    """No blanket ignore, and the linter refuses them."""
    problems: list[str] = []
    found = repo.out(
        "grep",
        "-nE",
        # POSIX classes: the regex git uses on macOS reads \s as the letter s
        r"#[[:space:]]*noqa[[:space:]]*$|#[[:space:]]*type:[[:space:]]*ignore[[:space:]]*$"
        r"|eslint-disable(-next-line)?[[:space:]]*(\*/)?[[:space:]]*$",
        "--",
        ".",
        ":!vendor",
        ":!third_party",
        # an example in a document switches nothing off
        ":!*.md",
        ":!*.mdx",
        ":!*.rst",
    )
    ignores = [
        line
        for line in found.splitlines()
        if line.strip()
        and not any(
            fnmatch.fnmatch(line.split(":", 1)[0], pattern) for pattern in repo.exclude
        )
    ]
    if ignores:
        problems.append(f"blanket ignores: {listing(ignores)}")
    hooks = "\n".join(hook.text for hook in repo.hooks)
    for home in repo.homes["python"]:
        # Ruff reads the configuration nearest to a file: of its project, else of the root
        ruff: Data = as_dict(
            dig(repo.manifest(f"{home}pyproject.toml"), "tool", "ruff")
        ) or load_toml(
            repo.read(
                repo.has(
                    f"{home}ruff.toml", f"{home}.ruff.toml", "ruff.toml", ".ruff.toml"
                )
            )
        )
        if ruff or "ruff" in hooks or repo.runs("ruff"):
            select: list[object] = as_list(dig(ruff, "lint", "select")) or as_list(
                ruff.get("select")
            )
            if not {"PGH", "ALL", "PGH004"} & {text_of(code) for code in select}:
                problems.append(
                    at(home, "Ruff does not select PGH, which refuses a blanket noqa")
                )
    flat = [name for name in repo.files if "eslint.config" in name]
    manifests = [f"{home}package.json" for home in repo.homes["node"]]
    configs = "".join(map(repo.read, manifests + flat))
    # without ESLint there is nothing to set, and QA-12 asks for a linter; the flat
    # configuration of ESLint 9 warns by default, which is enough in core
    by_default = repo.profile != "strict" and bool(flat)
    if (
        repo.node
        and (flat or "eslint" in configs + hooks or repo.runs("eslint"))
        and not by_default
        and not re.search(
            r"reportUnusedDisableDirectives|report-unused-disable-directives|biome",
            configs,
        )
    ):
        problems.append("ESLint does not report unused disable directives")
    return verdict(problems)


# ---- tests


@check("TST-01", "holds_code")
def check_tst_01(repo: Repo) -> Outcome:
    """One command runs a suite that exists: make test, or the one of another runner in core."""
    problems: list[str] = []
    how = "make test"
    if "test" not in repo.makefile.targets:
        command = repo.offered("test")
        direct = next(
            filter(None, (TEST_RUNNER.search(line) for line, _ in repo.checking)), None
        )
        if repo.profile != "strict" and command is None and direct:
            how = f"{direct[0]} as CI does"  # its line may hold anything
        elif repo.profile == "strict" or command is None:
            other = "" if repo.profile == "strict" else ", and no other command tests"
            problems.append(f"no target test{other}")
        else:
            how = command.how
    if not repo.test_files:
        problems.append("no test file (tests/)")
    return verdict(
        problems, f"{len(repo.test_files)} test file(s); run {how} to see it pass"
    )


def tox_versions(text: str) -> list[str]:
    """The versions of Python in the env_list of tox: py310, py3.{14,13}, py3.{10-14}."""
    match = re.search(
        r"^[ \t]*env_?list\s*=(.*(?:\n[ \t]+.*)*)", text, flags=re.MULTILINE
    )
    found: set[int] = set()
    for three, group, single in re.findall(
        r"(?:\bpy|[\"'])(3?)\.?(?:\{([^}]*)\}|(\d+))", match[1] if match else ""
    ):
        for part in (group or (single if three else "")).split(","):
            if not three and not part.strip().startswith("3"):
                continue  # py{27,310}
            # 10, 310, 3.10, or the range 10-14
            ends = [int(number) for number in re.findall(r"(?:3\.?)?(\d+)", part)]
            if ends and max(ends) <= LAST_MINOR:
                found.update(range(min(ends), max(ends) + 1))
    return [f"3.{number}" for number in sorted(found)]


def branches_set(repo: Repo, home: str) -> bool:
    """Whether the configuration of coverage.py in a folder counts the branches."""
    manifest = repo.manifest(f"{home}pyproject.toml")
    if dig(manifest, "tool", "coverage", "run", "branch") is True:
        return True
    for name, section in (
        (".coveragerc", "run"),
        ("setup.cfg", "coverage:run"),
        ("tox.ini", "coverage:run"),
    ):
        config = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            config.read_string(repo.read(repo.has(home + name)))
            if config.getboolean(section, "branch", fallback=False):
                return True
        except (configparser.Error, ValueError):
            continue
    return False


def branches_unmeasured(repo: Repo) -> list[str]:
    """The folders of Python code where coverage.py does not count the branches."""
    if any(re.search(r"--(?:cov-)?branch\b", line) for line, _ in repo.checking):
        return []
    return [home for home in repo.homes["python"] if not branches_set(repo, home)]


def coverage_known(repo: Repo) -> Outcome:
    """In core: a command or CI measures the coverage, and somebody sees it."""
    lines = [line for line, _ in repo.checking]
    problems: list[str] = []
    if repo.offered("coverage") is None and not any(map(MEASURED.search, lines)):
        problems.append("no command measures the coverage")
    elif not any(map(SHOWN.search, lines)):
        problems.append(
            "CI does not show the coverage: a summary of the run, Codecov, a threshold"
        )
    if not problems:
        problems += [
            at(home, "the coverage does not count branches (branch = true)")
            for home in branches_unmeasured(repo)
        ]
    return verdict(problems)


@check("TST-02", "holds_code")
def check_tst_02(repo: Repo) -> Outcome:
    if repo.profile != "strict":
        return coverage_known(repo)
    problems: list[str] = []
    if "coverage" not in repo.makefile.targets:
        problems.append("no target coverage")
    if "GITHUB_STEP_SUMMARY" not in repo.ci_commands:
        problems.append("CI does not write the coverage into the summary of the run")
    problems += [
        at(home, "[tool.coverage.run] does not set branch = true")
        for home in repo.homes["python"]
        if dig(
            repo.manifest(f"{home}pyproject.toml"), "tool", "coverage", "run", "branch"
        )
        is not True
    ]
    return verdict(problems)


def versions_in(matrix: Data, wanted: re.Pattern[str]) -> list[str]:
    """The versions of Python or Node of a matrix: a list under a key, or in the entries of include."""
    found: list[str] = []
    for holder in (matrix, *map(as_dict, as_list(matrix.get("include")))):
        for key, value in holder.items():
            if wanted.search(key):
                found += [text_of(item) for item in as_list(value) or [value]]
    return list(dict.fromkeys(found))


def matrix_versions(
    repo: Repo, wanted: re.Pattern[str] = VERSION_KEY
) -> tuple[list[str], Data] | None:
    """The versions the tests run on and the strategy of their job: in CI, else in another workflow."""
    names = [name for name in (repo.ci_workflow,) if name]
    names += [name for name in repo.workflow_files if name not in names]
    for name in names:
        for job in jobs_of(repo.yaml(name)).values():
            strategy = as_dict(job.get("strategy"))
            versions = versions_in(as_dict(strategy.get("matrix")), wanted)
            if versions:
                return versions, strategy
    return None


def oldest_of(kind: str, declared: str) -> str:
    """The oldest version a range allows: 3.9 of ">=3.9", 20.19 of "^20.19.0 || >=22.12.0"."""
    if kind == "python":
        lowest = re.search(r">=?\s*v?(\d+(?:\.\d+)?)", declared)
        return lowest[1] if lowest else ""
    # npm: alternatives between ||, each from its first number; one that starts with < has no oldest
    starts = [
        (
            int(match[1]),
            int(match[2] or 0),
            match[1] + (f".{match[2]}" if match[2] else ""),
        )
        for part in declared[:LONGEST_RANGE].split("||")
        if (match := NODE_FROM.match(part))
    ]
    return min(starts)[2] if starts else ""


def tests_it(kind: str, versions: list[str], oldest: str) -> bool:
    """Whether a matrix tests a version: of Node its major line, of Python the very minor."""
    if kind == "node":
        line = oldest.partition(".")[0]
        return any(
            (match := re.match(r"v?(\d+)", version)) and match[1] == line
            for version in versions
        )
    return any(
        version == oldest or version.split(".")[0] == oldest for version in versions
    )


def declared_versions(repo: Repo) -> dict[str, list[tuple[Package, str, str]]]:
    """{kind: (a package built to install, the range it declares, its oldest version)}."""
    found: dict[str, list[tuple[Package, str, str]]] = {}
    for package in repo.built:
        data = repo.manifest(package.manifest)
        declared = (
            said(data, "project", "requires-python")
            if package.kind == "python"
            else said(data, "engines", "node")
        )
        oldest = oldest_of(package.kind, declared)
        if oldest:
            found.setdefault(package.kind, []).append((package, declared, oldest))
    return found


def place(package: Package) -> str:
    """Where a package is, for a sentence: its folder, or the root."""
    return "the root" if package.path == "." else package.path


def of_packages(ranges: list[tuple[Package, str, str]], oldest: str = "") -> str:
    """Where the packages are, those with this oldest version: nothing for the root alone."""
    places = [place(package) for package, _, lowest in ranges if oldest in ("", lowest)]
    return (
        "" if [package.path for package, _, _ in ranges] == ["."] else listing(places)
    )


def tested_versions(
    repo: Repo,
    kind: str,
    ranges: list[tuple[Package, str, str]],
    wanted: re.Pattern[str],
) -> Outcome:
    """TST-03 for the packages of one kind: the matrix tests the oldest version of each."""
    oldest = list(dict.fromkeys(lowest for _, _, lowest in ranges))
    found = matrix_versions(repo, wanted)
    if found is None:
        by_tox = tox_versions(repo.tox) if repo.profile != "strict" else []
        lines = [repo.tox, *(line for line, _ in repo.checking)]
        in_tox = all(version in by_tox for version in oldest)
        if in_tox and any(map(SKIPS_PYTHON.search, lines)):
            return manual(
                f"tox may skip Python {oldest[0]}: see that a run of CI tested it"
            )
        if in_tox:
            return passed(f"tox tests {', '.join(by_tox)}")
        who = of_packages(ranges)
        return failed(
            f"{who} declare the versions they run on, and CI has no matrix of versions"
            if who
            else f"the manifest allows {ranges[0][1]}, and CI has no matrix of versions"
        )
    versions, strategy = found
    if any("${{" in version for version in versions):
        return manual("the matrix is computed: read which versions it tests")
    # 3.14t, 3.15-dev and pypy-3.11 are tested too, and need no classifier of their own
    stable = {version for version in versions if re.fullmatch(r"\d+(\.\d+)*", version)}
    tested = {
        match[0]
        for version in versions
        if (match := re.search(r"^\d+(\.\d+)*", version))
    }
    problems: list[str] = []
    for version in oldest:
        if not tests_it(kind, versions, version):
            who = of_packages(ranges, version)
            problems.append(
                f"the matrix ({', '.join(versions)}) does not test {version}, the oldest allowed"
                + (f" by {who}" if who else "")
            )
    if strategy.get("fail-fast") is not False:
        problems.append("the matrix does not set fail-fast: false")
    for package, _, _ in ranges:
        classifiers = {
            text_of(item).rsplit("::", 1)[-1].strip()
            for item in as_list(
                dig(repo.manifest(package.manifest), "project", "classifiers")
            )
            if re.search(r"Python :: 3\.\d+$", text_of(item))
        }
        if classifiers and not stable <= classifiers <= tested:
            where = "" if package.path == "." else f"{package.path}: "
            problems.append(
                f"{where}the classifiers name {', '.join(sorted(classifiers))}, the matrix tests {', '.join(versions)}"
            )
    return verdict(problems, f"tests {', '.join(versions)}")


@check("TST-03")
def check_tst_03(repo: Repo) -> Outcome:
    """The matrix tests the oldest version each package allows, and every job runs to its end."""
    if not repo.builds_package:
        return skipped(
            "not a package: it runs on the one version of .python-version or .nvmrc"
        )
    declared = declared_versions(repo)
    if not declared:
        below = any(package.path != "." for package in repo.built)
        return skipped(
            "no package built to install declares its oldest version"
            if below
            else "the manifest declares no oldest version"
        )
    if len(declared) == 1:
        [(kind, ranges)] = declared.items()
        return tested_versions(repo, kind, ranges, VERSION_KEY)
    # packages of Python and of Node: each kind against the matrix of its own versions
    outcomes = [
        tested_versions(repo, kind, ranges, KIND_KEY[kind])
        for kind, ranges in sorted(declared.items())
    ]
    worst = min((status for status, _ in outcomes), key=(FAIL, MANUAL, PASS).index)
    return worst, "; ".join(detail for status, detail in outcomes if status == worst)


@check("TST-04")
def check_tst_04(repo: Repo) -> Outcome:
    text = repo.pr_template
    if not text:
        return failed("no template of a pull request")
    if not re.search(
        r"^\s*[-*] \[ \].*\btests?\b", text, flags=re.MULTILINE | re.IGNORECASE
    ):
        return failed("the template has no checklist line about tests")
    return passed("each fix: its pull request changes a test (by hand)")


def tests_the_archive(commands: str) -> bool:
    """Whether CI builds a source archive, unpacks it and installs what was in it."""
    start = 0
    for step in (BUILDS_ARCHIVE, UNPACKS_ARCHIVE, INSTALLS):
        match = step.search(commands, start)
        if match is None:
            return False
        start = match.end()
    return True


def tox_installs_the_package(text: str) -> bool:
    """Whether the environments of tox that test install the package, not the source tree."""
    for part in re.split(r"^(?=\[)", text, flags=re.MULTILINE):
        # an environment that checks the style installs nothing, and tests nothing
        tests = not TOX_ENVIRONMENT.match(part) or TEST_RUNNER.search(part)
        if tests and TOX_SOURCE.search(part):
            return False
    return bool(text)


@check("TST-06")
def check_tst_06(repo: Repo) -> Outcome:
    """CI installs the built package alone and runs it."""
    if not repo.builds_package:
        return skipped("the project builds no package")
    pattern = re.compile(
        r"(uvx|uv tool run)\s+--from\s+\S*dist|--with\s+\S*dist/|pip install\s+\S*dist/|npm (install|i)\s+\S*\.tgz|\.tgz\b[\s\S]*npx --no-install|tar\s+-?\w*x\w*\b[^\n]*\.tgz"
    )
    if pattern.search(repo.ci_commands):
        return passed()
    if repo.profile != "strict":
        if tests_the_archive(repo.ci_commands):
            return passed("CI unpacks the source archive it built and installs that")
        if tox_installs_the_package(repo.tox):
            return passed("tox builds the package and installs it before the tests")
    return failed("CI does not install the built package alone to run it")


@check("TST-07")
def check_tst_07(repo: Repo) -> Outcome:
    """The runner turns warnings into errors and refuses unknown markers."""
    if not repo.python:
        return (
            manual("make the test runner fail on a warning")
            if repo.node
            else skipped("no code: no manifest")
        )
    problems: list[str] = []
    for home in repo.homes["python"]:
        manifest = repo.manifest(f"{home}pyproject.toml")
        pytest: Data = as_dict(dig(manifest, "tool", "pytest"))
        pytest = as_dict(pytest.get("ini_options")) or pytest
        if "error" not in texts(pytest.get("filterwarnings")):
            problems.append(at(home, 'filterwarnings does not start with "error"'))
        options = " ".join(texts(pytest.get("addopts")))
        if pytest.get("strict") is not True and not (
            "--strict-markers" in options and "--strict-config" in options
        ):
            problems.append(at(home, "pytest is not strict (strict = true)"))
    return verdict(problems)


def ruleset_problems(repo: Repo) -> list[str]:
    """The rulesets and the workflow they rely on disagree (TST-08)."""
    problems: list[str] = []
    names = [
        name
        for name in repo.files
        if re.match(r"^\.github/rulesets/[^/]+\.json$", name)
    ]
    if not names:
        return ["no ruleset in .github/rulesets/"]
    jobs = {
        job_name(job_id, job)
        for job_id, job in jobs_of(repo.yaml(repo.ci_workflow)).items()
    }
    for name in names:
        data = repo.read_json(name)
        if data.get("enforcement") != "active":
            problems.append(f"{name} is not active")
        for rule in as_list(data.get("rules")):
            checks = dig(rule, "parameters", "required_status_checks")
            problems.extend(
                f"{name} requires '{context}', which no job of CI is named"
                for item in as_list(checks)
                if (context := said(item, "context")) not in jobs
            )
    on = triggers(repo.yaml(repo.ci_workflow))
    pull = as_dict(on.get("pull_request"))
    if "pull_request" not in on or "paths" in pull or "paths-ignore" in pull:
        problems.append(
            "CI does not run on every pull request, so a required check can wait for ever"
        )
    tags = repo.has(".github/rulesets/release-tags.json")
    if repo.makes_releases and tags:
        problems += loose_tags(repo.read_json(tags))
    return problems


def kept(repo: Repo, problems: list[str], words: str) -> Outcome:
    """Failed with the problems, or failed when nothing keeps the rule true."""
    if problems:
        return failed(listing(problems))
    tested = any(re.search(words, repo.read(name)) for name in repo.test_files)
    if repo.audit_in_ci or tested:
        return passed(
            "kept by " + ("the audit in CI" if repo.audit_in_ci else "a test")
        )
    return failed(
        "true today, but nothing keeps it: run the audit in CI, or add the test"
    )


@check("TST-08")
def check_tst_08(repo: Repo) -> Outcome:
    return kept(repo, ruleset_problems(repo), words=r"rulesets")


@check("TST-09")
def check_tst_09(repo: Repo) -> Outcome:
    """The promises of the workflows hold: pins, permissions, time limits, the gate, the release."""
    problems = (
        unpinned_actions(repo) + permission_problems(repo) + timeout_problems(repo)
    )
    problems += gate_problems(repo) if repo.ci_workflow else ["no CI workflow"]
    problems += release_problems(repo) if repo.release_workflow else []
    return kept(repo, problems, words=r"timeout-minutes|permissions")


@check("TST-10")
def check_tst_10(repo: Repo) -> Outcome:
    problems: list[str] = []
    if repo.precommit is None:
        problems.append("no .pre-commit-config.yaml")
    elif not any("commit-msg" in hook.stages for hook in repo.hooks):
        problems.append("no hook checks the commit message at the commit-msg stage")
    if check_qa_05(repo)[0] == FAIL:
        problems.append("the three kinds of hooks are not installed (QA-05)")
    if check_qa_13(repo)[0] == FAIL:
        problems.append("the tests do not run at pre-push (QA-13)")
    problems += form_problems(repo) + template_problems(repo)
    return kept(repo, problems, words=r"ISSUE_TEMPLATE|pre-commit-config")


def link_problems(repo: Repo) -> list[str]:
    """Relative links and anchors of the documents that lead nowhere."""
    problems: list[str] = []
    cache: dict[str, set[str]] = {}
    for source in repo.files:
        if not source.endswith(".md") or VENDORED.match(source):
            continue
        for number, target in links(repo.read(source)):
            problem = link_problem(repo, source, target, cache)
            if problem:
                problems.append(f"{source}:{number} {problem}")
    return problems


def link_problem(
    repo: Repo, source: str, target: str, cache: dict[str, set[str]]
) -> str | None:
    """Why one link leads nowhere, or None."""
    if EXTERNAL_LINK.match(target):
        return None
    path, _, anchor = target.partition("#")
    path = urllib.parse.unquote(path.split("?")[0])
    resolved = source
    if path:
        base: PurePosixPath = (
            PurePosixPath() if path.startswith("/") else PurePosixPath(source).parent
        )
        resolved = posixpath.normpath((base / path.lstrip("/")).as_posix())
        if resolved.startswith(".."):
            return None  # outside the repository: a page of GitHub such as ../../issues
        if (
            resolved not in repo.file_set
            and resolved not in repo.folders
            and resolved != "."
        ):
            return f"links to {target}, which does not exist"
    if anchor and resolved.endswith(".md") and resolved in repo.file_set:
        if resolved not in cache:
            cache[resolved] = anchors(repo.read(resolved))
        if urllib.parse.unquote(anchor).lower() not in cache[resolved]:
            return f"links to #{anchor}, which is no heading of {resolved}"
    return None


@check("TST-11")
def check_tst_11(repo: Repo) -> Outcome:
    if not any(name.endswith(".md") for name in repo.files):
        return skipped("no Markdown document")
    return kept(repo, link_problems(repo), words=r"anchor|slug")


@check("TST-12")
def check_tst_12(repo: Repo) -> Outcome:
    tools = [
        name
        for name in ("tools/changelog.py", "tools/commit_msg.py")
        if name in repo.file_set
    ]
    if tools and all(KANON_MARK in repo.read(name) for name in tools):
        return passed("the tools of repo-kanon, tested there")
    words = {
        "changelog": r"changelog",
        "commit messages": r"commit_msg|commit message",
    }
    missing = [
        what
        for what, pattern in words.items()
        if not any(re.search(pattern, repo.read(name)) for name in repo.test_files)
    ]
    return verdict([f"no test of the tool of the {what}" for what in missing])


# ---- documents


@check("DOC-01")
def check_doc_01(repo: Repo) -> Outcome:
    """The README has a title, a quick start, the documents and the license."""
    text = repo.readme
    if not text:
        return failed("README.md is missing")
    titles = " | ".join(heading.lower() for _, _, heading in headings(text))
    problems: list[str] = []
    if not headings(text):
        problems.append("no title")
    # in core a block of code to copy is a start as well
    shown = repo.profile != "strict" and bool(
        re.search(r"^\s*(?:```|~~~|\.\. code|\$ )", text, flags=re.MULTILINE)
    )
    if (
        repo.runnable
        and not shown
        and not re.search(
            r"quick ?start|getting started|install|usage|how to use", titles
        )
    ):
        problems.append("no quick start")
    if repo.profile != "strict":
        return verdict(problems, "check by eye that the start works when pasted")
    if repo.env_names and not re.search(r"config|setting|environment", titles):
        problems.append("no section on the configuration")
    if "contributing" not in text.lower():
        problems.append("no link to CONTRIBUTING.md")
    if not re.search(r"licen[cs]e", text, flags=re.IGNORECASE):
        problems.append("does not name the license")
    return verdict(
        problems, "check by eye that the quick start works when pasted, and each badge"
    )


@check("DOC-02")
def check_doc_02(repo: Repo) -> Outcome:
    name = repo.license_file
    if name is None:
        return failed("no LICENSE file")
    if repo.github is None:
        return passed(f"{name}; with --github, GitHub says whether it recognises it")
    spdx = said(repo.ask("license"), "license", "spdx_id")
    return (
        passed(spdx)
        if spdx and spdx != "NOASSERTION"
        else failed(f"GitHub does not recognise {name}")
    )


CONTRIBUTING_TOPICS: dict[str, str] = {
    "the setup of a machine": r"set ?up|install",
    "the commands": r"\bmake\b",
    "the hooks": r"pre-commit|hooks?",
    "the path of a change": r"pull request",
    "issues": r"\bissues?\b",
    "the commit convention": r"commit messages?|conventional commits",
    "the branch and tag rules": r"ruleset|branch protection|protected",
    "the security settings": r"secret scanning|security settings?",
    "the dependencies": r"dependabot|dependenc",
    "the changelog": r"changelog",
    "the release": r"\brelease",
    "troubleshooting": r"troubleshoot|common problems|faq",
}


@check("DOC-03")
def check_doc_03(repo: Repo) -> Outcome:
    text, where = repo.community("CONTRIBUTING.md")
    if not text:
        return repo.no_document("CONTRIBUTING.md")
    missing = [
        topic
        for topic, pattern in CONTRIBUTING_TOPICS.items()
        if not re.search(pattern, text.lower())
    ]
    return verdict(naming("says nothing of", missing), where)


PRIVATE_REPORT = (
    r"security/advisories|privately|private (?:vulnerability )?report|@[\w-]+\.\w+"
    r"|\bat\b[\])]|\b(?:by|via) e-?mail\b|hackerone\.com|bugcrowd\.com|huntr\.|tidelift\.com/security"
)


@check("DOC-04")
def check_doc_04(repo: Repo) -> Outcome:
    """SECURITY.md gives the scope, the versions, the private report, the delay and the protections."""
    text, where = repo.community("SECURITY.md")
    if not text:
        return repo.no_document("SECURITY.md")
    parts = {
        "the scope": r"scope",
        "the supported versions": r"supported",
        "a private way to report": r"security/advisories/new|privately|@[\w-]+\.\w+",
        "the delay of the first answer": r"within\s+(a|an|one|two|three|\d+)\s+\w*\s*(hour|day|week|business)",
        "how the repository is protected": r"protect",
    }
    if repo.makes_releases and repo.release_workflow:
        parts["how to verify a release"] = r"attestation|verify"
    if repo.profile != "strict":
        parts = {"a private way to report": PRIVATE_REPORT}
    missing = [
        part for part, pattern in parts.items() if not re.search(pattern, text.lower())
    ]
    return verdict(naming("does not give", missing), where)


@check("DOC-05")
def check_doc_05(repo: Repo) -> Outcome:
    only_public(repo)
    text, where = repo.community("CODE_OF_CONDUCT.md")
    if not text:
        return repo.no_document("CODE_OF_CONDUCT.md")
    if not re.search(r"@[\w.-]+|https?://|contact", text, flags=re.IGNORECASE):
        return failed("the code of conduct names no contact")
    return passed(where)


def notes_on_github(repo: Repo) -> Outcome:
    """In core, without a changelog: the releases of GitHub may hold the notes."""
    missing = failed("CHANGELOG.md is missing")
    if not (repo.makes_releases or repo.builds_package):
        missing = (
            manual("no CHANGELOG.md, and a shallow clone does not show the releases")
            if repo.is_shallow
            else skipped("nothing is released yet: the first release needs its notes")
        )
    if repo.github is None:
        return (
            manual("no CHANGELOG.md: are the notes in the releases of GitHub? --github")
            if repo.makes_releases
            else missing
        )
    releases = [
        item
        for item in dicts(repo.ask("releases?per_page=10"))
        if not item.get("draft")
    ]
    if not releases:
        return missing
    tag = text_of(releases[0].get("tag_name"))
    if text_of(releases[0].get("body")).strip():
        return passed(f"the notes are in the releases of GitHub, the latest is {tag}")
    return failed(f"no CHANGELOG.md, and the release {tag} has no notes")


@check("DOC-06")
def check_doc_06(repo: Repo) -> Outcome:
    """Each release has its notes; in strict in the form of Keep a Changelog, checked by a tool."""
    name = repo.changelog
    if name is None:
        parts = [
            path
            for path in repo.files
            if "/" in path
            and CHANGELOG_NAME.match(path.rpartition("/")[2])
            and re.match(r"(packages|crates|libs|modules|plugins)/", path)
        ]
        if parts:
            return manual(f"each package keeps its own, read them: {listing(parts)}")
        return (
            failed("CHANGELOG.md is missing")
            if repo.profile == "strict"
            else notes_on_github(repo)
        )
    if not name.lower().endswith(".md"):
        return manual(f"{name} is not Markdown: read its format by hand")
    if repo.profile != "strict" and "keepachangelog.com" not in repo.read(name):
        return (
            passed(f"{name}, {len(repo.released)} release(s)")
            if repo.released
            or re.search(r"(?i)^#+ .*\bunreleased\b", repo.read(name), re.MULTILINE)
            else failed(f"{name} names no version")
        )
    problems = changelog_problems(repo.read(name))
    checked = (
        any("changelog" in hook.text.lower() for hook in repo.hooks)
        or "changelog" in repo.ci_commands
    )
    if not checked:
        problems.append("no hook and no CI job validates it (make changelog)")
    if problems and name != "CHANGELOG.md":
        problems.insert(0, f"the changelog is {name}")
    return verdict(problems, name)


@check("DOC-07")
def check_doc_07(repo: Repo) -> Outcome:
    """Issues start from forms; blank issues are off and security reports go elsewhere."""
    lent = [name for name in repo.lent if ISSUE_FORM.match(name)]
    if lent and ".github/ISSUE_TEMPLATE" not in repo.folders:
        return passed(
            f"{len(lent)} form(s) lent by the repository .github of the owner"
        )
    problems = (
        [] if repo.issue_forms else ["no issue form (.github/ISSUE_TEMPLATE/*.yml)"]
    )
    config_name = repo.has(
        ".github/ISSUE_TEMPLATE/config.yml", ".github/ISSUE_TEMPLATE/config.yaml"
    )
    config = repo.yaml(config_name)
    if config_name is None:
        problems.append("no .github/ISSUE_TEMPLATE/config.yml")
    elif config.get("blank_issues_enabled") is not False:
        problems.append("blank issues are enabled")
    urls = " ".join(said(link, "url") for link in as_list(config.get("contact_links")))
    if config_name and not re.search(r"security|advisories", urls):
        problems.append("no contact link sends a security report to private reporting")
    return verdict(problems, f"{len(repo.issue_forms)} form(s)")


def form_problems(repo: Repo) -> list[str]:
    """Issue forms without Problem, Proposal and Done when, or requiring more than Problem.

    A form may add fields of its own, required or not: the rule is about these three.
    """
    problems: list[str] = []
    for name in repo.issue_forms:
        fields: dict[str, bool] = {}
        for raw in as_list(repo.yaml(name).get("body")):
            item = as_dict(raw)
            label = said(item, "attributes", "label").strip().lower()
            fields[label] = dig(item, "validations", "required") is True
        missing = [
            label
            for label in ("problem", "proposal", "done when")
            if label not in fields
        ]
        if missing:
            problems.append(f"{Path(name).name} has no {', '.join(missing)}")
        problems.extend(
            f"{Path(name).name} requires {label}; of the three, only Problem is required"
            for label in ("proposal", "done when")
            if fields.get(label)
        )
        if "problem" in fields and not fields["problem"]:
            problems.append(f"{Path(name).name} does not require Problem")
    return problems


@check("DOC-08")
def check_doc_08(repo: Repo) -> Outcome:
    """Each form asks Problem, Proposal, Done when; only Problem is required."""
    if not repo.issue_forms:
        return failed("no issue form")
    return verdict(form_problems(repo))


@check("DOC-09")
def check_doc_09(repo: Repo) -> Outcome:
    text = repo.pr_template
    if not text:
        return failed("no .github/PULL_REQUEST_TEMPLATE.md")
    problems: list[str] = []
    if "closes #" not in text.lower():
        problems.append("no 'Closes #' line")
    if "make check" not in text:
        problems.append("the checklist does not name make check")
    if "changelog" not in text.lower():
        problems.append("the checklist does not name the changelog")
    return verdict(problems)


def template_problems(repo: Repo) -> list[str]:
    """The four parts the template of a pull request lacks."""
    text = repo.pr_template
    if not text:
        return ["no template of a pull request"]
    titles = [heading.strip().lower() for _, _, heading in headings(text)]
    parts = ("what changes", "checks", "what no check covers", "documentation")
    missing = [
        part for part in parts if not any(title.endswith(part) for title in titles)
    ]
    return naming("the template has no part", missing)


@check("DOC-10")
def check_doc_10(repo: Repo) -> Outcome:
    return verdict(template_problems(repo))


@check("DOC-11")
def check_doc_11(repo: Repo) -> Outcome:
    name = repo.codeowners
    if name is None:
        return failed("no CODEOWNERS")
    if not re.search(r"^\*\s+@\S+", repo.read(name), flags=re.MULTILINE):
        return failed(f"{name} has no rule '* @owner'")
    if repo.github is None:
        return passed(name)
    errors = as_list(dig(repo.ask("codeowners/errors"), "errors"))
    return verdict(
        [f"GitHub finds {len(errors)} error(s) in {name}"] if errors else [], name
    )


@check("DOC-12")
def check_doc_12(repo: Repo) -> Outcome:
    problems = [] if repo.has(".lychee.toml", "lychee.toml") else ["no .lychee.toml"]
    if "links" not in repo.makefile.targets:
        problems.append("no target links")
    workflows = [
        name
        for name in repo.workflow_files
        if "lycheeverse/lychee-action" in repo.read(name)
    ]
    if not workflows:
        problems.append("no workflow runs lychee")
    for name in workflows:
        on = triggers(repo.yaml(name))
        if "pull_request" not in on or "schedule" not in on:
            problems.append(f"{name} does not run on pull requests and on a schedule")
    return verdict(problems)


@check("DOC-13")
def check_doc_13(repo: Repo) -> Outcome:
    found = [
        f"{name}:{number}"
        for name in repo.files
        if name.endswith(".md") and not VENDORED.match(name)
        for number, _, heading in headings(repo.read(name))
        if VARIATION in heading
    ]
    return verdict(found, about="U+FE0F in the headings of ")


@check("DOC-14")
def check_doc_14(repo: Repo) -> Outcome:
    translations = [
        name for name in repo.files if re.fullmatch(r"README\.[\w-]+\.md", name)
    ]
    if not translations:
        return skipped("the README exists in one language")
    shape = [level for _, level, _ in headings(repo.read("README.md"))]
    problems: list[str] = []
    for name in translations:
        if [level for _, level, _ in headings(repo.read(name))] != shape:
            problems.append(f"{name} does not have the headings of README.md")
        top = "\n".join(repo.read(name).splitlines()[:15])
        problems.extend(
            f"{name} does not link to {other} at its top"
            for other in ["README.md", *translations]
            if other != name and other not in top
        )
    return verdict(problems)


IMAGE = re.compile(
    r"!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)[^)]*\)|<img\b(?P<attrs>[^>]*)>",
    flags=re.IGNORECASE,
)
BADGE_SOURCE = re.compile(r"badge|shields\.io", flags=re.IGNORECASE)
# the badge of a workflow by its file, the same from shields.io, and the older one by its name
CI_BADGE = re.compile(
    r"/actions/workflows/([\w.-]+\.ya?ml)/badge\.svg"
    r"|/actions/workflow/status/[\w.-]+/[\w.-]+/([\w.-]+\.ya?ml)"
)
NAMED_BADGE = re.compile(
    r"github\.com/[\w.-]+/[\w.-]+/workflows/(?P<name>[^/\s\"'()<>]+)/badge\.svg"
)
# ![alt][label], ![alt][] and ![alt]: the address is where the label is defined
REFERENCE_IMAGE = re.compile(r"!\[([^\[\]]*)\](?:\[([^\[\]]*)\])?(?!\()")
REFERENCE = re.compile(r"^ {0,3}\[([^\[\]]+)\]:[ \t]*<?([^\s>]+)", re.MULTILINE)
COMMUNITY_FILES = words(
    "CONTRIBUTING.md SECURITY.md SUPPORT.md CODE_OF_CONDUCT.md GOVERNANCE.md "
    "CODEOWNERS PULL_REQUEST_TEMPLATE.md"
)


def pictures(text: str) -> list[tuple[str, str]]:
    """(alt text, source) of the images of a Markdown text that are not badges."""
    found: list[tuple[str, str]] = []
    for match in IMAGE.finditer(text):
        if match["attrs"] is not None:
            source = re.search(r"\bsrc=[\"']([^\"']+)", match["attrs"])
            alt = re.search(r"\balt=[\"']([^\"']*)", match["attrs"])
            found.append((alt[1] if alt else "", source[1] if source else ""))
        else:
            found.append((match["alt"], match["src"]))
    return [(alt, source) for alt, source in found if not BADGE_SOURCE.search(source)]


def front_of(text: str) -> str:
    """What a README shows before its first section, with the addresses of its pictures."""
    found = headings(text)
    lines = text.splitlines()
    # a title may be underlined like a section: it is the one nothing stands before
    titled = found and not "".join(lines[: found[0][0] - 1]).strip()
    sections = [line for line, level, _ in found[1 if titled else 0 :] if level > 1]
    top = without_comments("\n".join(lines[: sections[0] - 1]) if sections else text)
    addresses = {label.casefold(): url for label, url in REFERENCE.findall(text)}

    def with_address(match: re.Match[str]) -> str:
        url = addresses.get((match[2] or match[1]).casefold())
        return f"![{match[1]}]({url})" if url else match[0]

    return REFERENCE_IMAGE.sub(with_address, top)


def shows_ci(repo: Repo, text: str) -> bool:
    """Whether a text has the badge of a workflow of this repository."""
    files = {name for names in CI_BADGE.findall(text) for name in names if name}
    if any(f".github/workflows/{name}" in repo.workflow_files for name in files):
        return True
    names = {text_of(repo.yaml(name).get("name")) for name in repo.workflow_files}
    shown = {urllib.parse.unquote(name) for name in NAMED_BADGE.findall(text)}
    return bool(shown & names)


@check("DOC-15")
def check_doc_15(repo: Repo) -> Outcome:
    if not repo.readme:
        return failed("README.md is missing")
    top = front_of(repo.readme)
    problems: list[str] = []
    images = pictures(top)
    if not images:
        problems.append(
            "no picture before the first ## heading: a logo, a banner, a screenshot or a demo"
        )
    problems += [
        f"a picture without alt text: {source}"
        for alt, source in images
        if not alt.strip()
    ]
    if repo.ci_workflow and not shows_ci(repo, top):
        problems.append(
            "no badge of a workflow before the first ## heading "
            "(actions/workflows/<file>/badge.svg)"
        )
    return verdict(problems)


@check("DOC-16")
def check_doc_16(repo: Repo) -> Outcome:
    text, where = repo.community("SUPPORT.md")
    if not text:
        return failed("no SUPPORT.md in .github/, at the root or in docs/")
    if not re.search(
        r"question|discussion|\bask\b|\bhelp\b", text, flags=re.IGNORECASE
    ):
        return failed(f"{where} does not say where a question goes")
    return passed(where)


@check("DOC-17")
def check_doc_17(repo: Repo) -> Outcome:
    wanted = {name.upper() for name in COMMUNITY_FILES}
    places: dict[str, list[str]] = {}
    for path in repo.files:
        folder, _, name = path.rpartition("/")
        if folder in {"", "docs", ".github"} and name.upper() in wanted:
            places.setdefault(name.upper(), []).append(path)
    twice = [" and ".join(sorted(paths)) for paths in places.values() if len(paths) > 1]
    return verdict(twice, about="more than one copy: ")


AI_NAMES = r"(?:AI|LLMs?|[Aa]rtificial [Ii]ntelligence|[Cc]oding [Aa]gents?)"
# "AI-generated", "AI tools", "written with an LLM": not a product that is about AI
AI_POLICY = re.compile(
    rf"\b{AI_NAMES}\b.{{0,40}}\b(?:generat|assist|writ|tool|polic|disclos|contribut|help)"
    rf"|\b(?:use|using|with|by|from|of) (?:an? |any )?(?:generative )?{AI_NAMES}\b"
)
AI_POLICY_FILE = re.compile(
    r"^(?:\.github/|docs/)?(?:ai|llm)[-_](?:\w+[-_])?policy\.\w+$", flags=re.IGNORECASE
)


@check("DOC-18")
def check_doc_18(repo: Repo) -> Outcome:
    """The manual or a file of its own holds the policy, and the template asks about it."""
    text, where = repo.community("CONTRIBUTING.md")
    own = [name for name in repo.files if AI_POLICY_FILE.match(name)]
    problems: list[str] = []
    if not own and not AI_POLICY.search(" ".join(text.split())):
        problems.append(f"{where or 'CONTRIBUTING.md'} says nothing of AI")
    if repo.pr_template and not re.search(rf"\b{AI_NAMES}\b", repo.pr_template):
        problems.append("the template of a pull request does not ask about AI")
    return verdict(problems, own[0] if own else where)


# ---- workflow


@check("FLOW-01")
def check_flow_01(repo: Repo) -> Outcome:
    """main only changes through pull requests: the history shows merges, GitHub the rule."""
    if not repo.default_ref and repo.github is None:
        return skipped("no commit yet")
    problems: list[str] = []
    subjects = repo.main_log("%s")
    if repo.since and not subjects and repo.github is None:
        return skipped(f"no commit of {repo.default_ref} after {repo.since}")
    if subjects:
        loose: list[str] = []
        for subject in subjects:
            if PR_SUBJECT.search(subject):
                break
            loose.append(subject)
        if len(loose) < len(subjects) and loose:
            problems.append(
                f"{len(loose)} commit(s) pushed to {repo.default_ref} without a pull request since the last one"
            )
        elif (
            not any(PR_SUBJECT.search(subject) for subject in subjects)
            and len(subjects) > SMALL_HISTORY
        ):
            problems.append(
                f"no pull request in the last {len(subjects)} commits of {repo.default_ref}"
            )
    if repo.github is None:
        return verdict(problems, "the history; GitHub not read (--github)")
    if "pull_request" not in rules_of(repo.ask(f"rules/branches/{repo.branch}")):
        problems.append(f"no rule of GitHub requires a pull request on {repo.branch}")
    return verdict(problems)


def merged_pulls(repo: Repo) -> list[Data]:
    """The latest merged pull requests, without those of bots."""
    fields = "number,author,headRefName,closingIssuesReferences"
    return [
        pull
        for pull in repo.ask_list("pr", state="merged", fields=fields, limit=10)
        if not said(pull, "author", "login").startswith(("app/", "dependabot"))
        and "[bot]" not in said(pull, "author", "login")
    ]


@check("FLOW-02")
def check_flow_02(repo: Repo) -> Outcome:
    pulls = merged_pulls(repo)
    orphans = [
        f"#{pull.get('number')}"
        for pull in pulls
        if not as_list(pull.get("closingIssuesReferences"))
    ]
    return verdict(
        orphans,
        f"{len(pulls)} pull requests read",
        about="pull requests that close no issue: ",
    )


@check("FLOW-03")
def check_flow_03(repo: Repo) -> Outcome:
    branches: list[str]
    try:
        branches = [said(pull, "headRefName") for pull in merged_pulls(repo)]
    except SettledError:
        branches = [
            match["branch"]
            for line in repo.main_log("%s", merges=True)
            if (match := PR_BRANCH.match(line))
        ]
    branches = [
        name for name in branches if not name.startswith(("dependabot/", "renovate/"))
    ]
    if not branches:
        return manual("no merged pull request to read")
    wrong = [name for name in branches if not BRANCH_NAME.match(name)]
    return verdict(
        wrong, f"{len(branches)} branch(es)", about="branches not named <type>/<what>: "
    )


def commit_error(message: str) -> str | None:
    """Why a commit message does not follow the convention, or None."""
    lines = [line for line in message.splitlines() if not line.startswith("#")]
    header = lines[0].strip() if lines else ""
    if not header:
        return "empty"
    if GENERATED_COMMIT.match(header):
        return None
    if len(header) > MAX_HEADER:
        return f"a subject of {len(header)} characters"
    if not COMMIT_HEADER.match(header):
        return f"'{header[:60]}' is not <type>(<scope>): <summary>"
    if len(lines) > 1 and lines[1].strip():
        return "no empty second line"
    return None


@check("FLOW-04")
def check_flow_04(repo: Repo) -> Outcome:
    """The latest commits follow Conventional Commits; a hook and CI check them."""
    problems = [
        f"{commit}: {error}"
        for commit, message in repo.recent_commits
        if (error := commit_error(message))
    ]
    if not any("commit-msg" in hook.stages for hook in repo.hooks):
        problems.append("no commit-msg hook")
    if repo.workflow_files and not re.search(
        r"commit_msg|commitlint|make commits", repo.ci_commands
    ):
        problems.append(
            "CI does not check the commits of a pull request (make commits)"
        )
    return verdict(problems, f"{len(repo.recent_commits)} commits read")


def emoji_error(message: str) -> str | None:
    """Why the emoji of a subject does not match its type, or None."""
    header = message.splitlines()[0].strip() if message.strip() else ""
    match = COMMIT_HEADER.match(header)
    if not match or GENERATED_COMMIT.match(header):
        return None
    prefix = (
        header[: match.start("type")]
        .replace(VARIATION, "")
        .replace(BREAKING, "")
        .strip()
    )
    if prefix.startswith(":"):
        return None
    expected = (
        EMOJI["release"]
        if match["type"] == "chore" and match["scope"] == "release"
        else EMOJI[match["type"]]
    )
    if prefix != expected:
        return f"'{header[:50]}' should start with {expected}"
    if match["breaking"] and BREAKING not in header[: match.start("type")]:
        return f"'{header[:50]}' is breaking and lacks {BREAKING}"
    return None


@check("FLOW-05")
def check_flow_05(repo: Repo) -> Outcome:
    if not repo.recent_commits:
        return skipped("no commit yet")
    problems = [
        f"{commit}: {error}"
        for commit, message in repo.recent_commits
        if (error := emoji_error(message))
    ]
    return verdict(problems, f"{len(repo.recent_commits)} commits read")


def signed_on_github(repo: Repo) -> list[str] | None:
    """The latest commits of the default branch that GitHub does not verify."""
    status, data = repo.api(f"commits?sha={repo.branch}&per_page={RECENT_MAIN}")
    if status != OK:
        return None
    return [
        said(item, "sha")[:7]
        for item in as_list(data)
        if dig(item, "commit", "verification", "verified") is not True
    ]


def signed_locally(repo: Repo) -> list[str]:
    """The latest commits of the default branch that carry no signature."""
    unsigned: list[str] = []
    for commit in repo.main_log("%H"):
        raw = repo.out("cat-file", "commit", commit)
        header = raw.split("\n\n", 1)[0]
        if "\ngpgsig" not in header:
            unsigned.append(commit[:7])
    return unsigned


@check("FLOW-07")
def check_flow_07(repo: Repo) -> Outcome:
    if not repo.default_ref:
        return skipped("no commit yet")
    unsigned: list[str] | None = signed_on_github(repo) if repo.github else None
    source = (
        "are verified by GitHub"
        if unsigned is not None
        else "carry a signature (verified with --github)"
    )
    unsigned = signed_locally(repo) if unsigned is None else unsigned
    problems = [f"commits that are not signed: {listing(unsigned)}"] if unsigned else []
    latest = latest_tag(repo)
    if latest and not SIGNATURE.search(repo.out("cat-file", "-p", latest)):
        problems.append(f"the tag {latest} is not signed")
    main = repo.read_json(".github/rulesets/main.json")
    if main and "required_signatures" not in rules_of(main.get("rules")):
        problems.append("main.json does not require signed commits")
    read = len(repo.main_log("%H"))
    after = f" after {repo.since}" if repo.since else ""
    return verdict(problems, f"{read} commit(s) of {repo.default_ref}{after} {source}")


@check("FLOW-08")
def check_flow_08(repo: Repo) -> Outcome:
    text = repo.pr_template.lower()
    if not text:
        return failed("no template of a pull request")
    problems = [] if "closes #" in text else ["the template has no 'Closes #'"]
    if "changelog" not in text:
        problems.append("the template does not ask for the changelog line")
    return verdict(
        problems,
        "each pull request: its template filled and its changelog line (by hand)",
    )


def only_on_github(repo: Repo, name: str, question: str) -> bool:
    """Whether GitHub has to say what a ruleset kept as a file would (ADR-0008).

    It ends the check for a person when GitHub was not read; a repository that is on no
    server is guarded by nothing, and is judged without the file.
    """
    if repo.profile == "strict" or repo.has(name):
        return False
    if repo.github is None and repo.out("remote").strip():
        raise SettledError(manual(f"no {name}; whether GitHub {question}: --github"))
    return repo.github is not None


def older_protection(repo: Repo) -> Data:
    """The older kind of protection of the default branch, which GitHub shows to an admin."""
    path = f"branches/{repo.branch}/protection"
    status, data = repo.online.get(path)
    if repo.visiting and status != OK:
        raise SettledError(
            manual(
                f"{repo.branch} is protected; GitHub shows how only to an admin of the repository"
            )
        )
    return as_dict(answered(path, status, data))


def unchecked_branch(repo: Repo) -> list[str]:
    """What GitHub lets into the default branch without a green check on its tip."""
    branch = repo.branch
    rules = dicts(repo.ask(f"rules/branches/{branch}"))
    checks = [
        as_dict(rule.get("parameters"))
        for rule in rules
        if said(rule, "type") == "required_status_checks"
    ]
    required = any(as_list(item.get("required_status_checks")) for item in checks)
    # a merge queue tests the result of each merge, which is what an up-to-date branch is for
    current = any(
        item.get("strict_required_status_checks_policy") is True for item in checks
    ) or any(said(rule, "type") == "merge_queue" for rule in rules)
    if not (required and current):
        older = as_dict(
            dig(repo.ask(f"branches/{branch}"), "protection", "required_status_checks")
        )
        if as_list(older.get("contexts")) or as_list(older.get("checks")):
            required = True
            current = current or (
                dig(older_protection(repo), "required_status_checks", "strict") is True
            )
    if not required:
        return [f"GitHub requires no status check on {branch}"]
    return [] if current else [f"GitHub does not require an up-to-date {branch}"]


@check("FLOW-09")
def check_flow_09(repo: Repo) -> Outcome:
    """The required check must pass on an up-to-date branch, and merged branches go."""
    name = ".github/rulesets/main.json"
    main = repo.read_json(name)
    problems: list[str] = []
    rules = rules_of(main.get("rules"))
    if only_on_github(repo, name, "requires the checks"):
        problems += unchecked_branch(repo)
    elif not main:
        problems.append(f"no {name}")
    elif "required_status_checks" not in rules:
        problems.append("main.json requires no status check")
    elif (
        rules["required_status_checks"].get("strict_required_status_checks_policy")
        is not True
    ):
        problems.append(
            "main.json does not require an up-to-date branch (strict_required_status_checks_policy)"
        )
    setting = "delete_branch_on_merge"
    if repo.github is None:
        return verdict(problems, f"{setting} not read (--github)")
    shown = repo.gh_repo or {}
    if setting not in shown:
        return verdict(problems, f"GitHub does not show {setting} to this account")
    if shown[setting] is not True:
        problems.append(f"merged branches are not deleted ({setting})")
    return verdict(problems)


def latest_tag(repo: Repo) -> str:
    """The highest tag vX.Y.Z, or an empty text."""
    return (
        repo.out("tag", "--list", "v[0-9]*", "--sort=-v:refname").split("\n")[0].strip()
    )


def repeated_versions(repo: Repo) -> list[str]:
    """Python files that write the version again instead of reading it."""
    return [
        name
        for name in repo.text_files
        if name.endswith(".py")
        and re.search(
            r"^__version__\s*=\s*['\"]\d", repo.read(name), flags=re.MULTILINE
        )
    ]


def held_versions(
    repo: Repo, packages: list[Package]
) -> tuple[list[Package], list[str], list[str]]:
    """(the packages that hold a version, where a version is dynamic, what is wrong).

    A package is not behind the changelog in its own folder.
    """
    held: list[Package] = []
    dynamic: list[str] = []
    problems: list[str] = []
    for package in packages:
        declared = dig(repo.manifest(package.manifest), "project", "dynamic")
        if "version" in as_list(declared):
            dynamic.append(package.path)
            continue
        if not package.version:
            problems.append(f"{package.path}: the manifest has no version")
            continue
        held.append(package)
        own = repo.has(f"{package.path}/CHANGELOG.md")
        # quoted short: a version is text of the repository, and a number of any length
        said_here = plain(package.version, LONGEST_VERSION)
        named = [
            plain(version, LONGEST_VERSION)
            for version in released_versions(repo.read(own))[:1]
        ]
        if named and release_key(named[0]) > release_key(said_here):
            problems.append(
                f"{package.path}: the manifest says {said_here}, {own} names {named[0]}"
            )
    return held, dynamic, problems


def versions_of_packages(repo: Repo, problems: list[str]) -> Outcome:
    """FLOW-10 when the packages built to install are all below the root: each holds its version.

    One version for all is compared with the changelog at the root, else with the latest tag.
    """
    name = repo.changelog or "a changelog"
    held, dynamic, wrong = held_versions(repo, repo.built)
    problems += wrong
    versions = list(
        dict.fromkeys(plain(package.version, LONGEST_VERSION) for package in held)
    )
    note = listing(
        [
            f"{package.path} {plain(package.version, LONGEST_VERSION)}"
            for package in held
        ]
    )
    if len(versions) == 1:
        latest = repo.released[0] if repo.released else ""
        expected = plain(latest or latest_tag(repo).removeprefix("v"), LONGEST_VERSION)
        ahead = bool(DEVELOPMENT.search(versions[0])) and release_key(
            versions[0]
        ) >= release_key(expected)
        if not expected:
            note = f"{versions[0]}: no changelog and no tag to compare it with"
        elif versions[0] != expected and not ahead:
            source = f"the latest release of {name}" if latest else "the latest tag"
            problems.append(f"the packages say {versions[0]}, {source} is {expected}")
    repeated = repeated_versions(repo)
    if repeated:
        problems.append(f"the version is written again in {listing(repeated)}")
    if dynamic and not problems:
        return manual(
            f"the version of {listing(dynamic)} is dynamic: compare it with {name} by hand"
        )
    return verdict(problems, note)


@check("FLOW-10", "makes_releases")
def check_flow_10(repo: Repo) -> Outcome:
    """One version, in one place: the manifest of a package, else the tag."""
    name = repo.changelog or "a changelog"
    latest = repo.released[0] if repo.released else ""
    tag = latest_tag(repo)
    problems: list[str] = []
    if latest and not SEMVER.match(latest):
        problems.append(
            f"{name} names the release [{latest}]; Keep a Changelog writes [X.Y.Z]"
        )
    below = [package for package in repo.built if package.path != "."]
    if below and len(below) == len(repo.built):
        return versions_of_packages(repo, problems)
    if not repo.builds_package:
        # no package: the tag carries the version, and the manifest may keep 0.0.0
        if tag and repo.changelog and not latest:
            problems.append(f"the latest tag is {tag}, and {name} has no release")
        elif tag and latest and tag.removeprefix("v") != latest.removeprefix("v"):
            problems.append(
                f"the latest tag is {tag}, the latest release of {name} is {latest}"
            )
        return verdict(
            problems,
            f"not a package: the tag {tag or '(none yet)'} carries the version",
        )
    # the root holds the version of the project; a package below it holds its own
    _, _, wrong = held_versions(repo, below)
    if repo.python and "version" in as_list(dig(repo.pyproject, "project", "dynamic")):
        if wrong:
            return failed(listing(wrong))
        return manual(f"the version is dynamic: compare it with {name} by hand")
    if not repo.version:
        return failed(listing(["the manifest has no version", *wrong]))
    # what the manifest is compared with: the changelog, else the latest tag
    source, expected = (
        (f"the latest release of {name}", latest)
        if latest
        else ("the latest tag", tag.removeprefix("v"))
    )
    ahead = bool(DEVELOPMENT.search(repo.version)) and release_key(
        repo.version
    ) >= release_key(expected)
    note = repo.version
    if not expected:
        note = f"{repo.version}: no changelog and no tag to compare it with"
    elif repo.version != expected and ahead:
        note = f"{repo.version} is in development after {expected}"
    elif repo.version != expected:
        problems.append(f"the manifest says {repo.version}, {source} is {expected}")
    repeated = repeated_versions(repo)
    if repeated:
        problems.append(f"the version is written again in {listing(repeated)}")
    return verdict(problems + wrong, note)


@check("FLOW-11", "makes_releases")
def check_flow_11(repo: Repo) -> Outcome:
    """make release-check exists and the release workflow runs it before it builds."""
    problems = (
        [] if "release-check" in repo.makefile.targets else ["no target release-check"]
    )
    if repo.release_workflow and "release-check" not in repo.read(
        repo.release_workflow
    ):
        problems.append(f"{repo.release_workflow} does not run release-check")
    return verdict(problems)


def tag_ruleset_problems(repo: Repo) -> list[str]:
    """What release-tags.json lacks (FLOW-12, GH-05)."""
    data = repo.read_json(".github/rulesets/release-tags.json")
    if not data:
        return ["no .github/rulesets/release-tags.json"]
    problems: list[str] = []
    if data.get("target") != "tag":
        problems.append("release-tags.json does not target tags")
    if "refs/tags/v*" not in texts(dig(data, "conditions", "ref_name", "include")):
        problems.append("release-tags.json does not include refs/tags/v*")
    if data.get("enforcement") != "active":
        problems.append("release-tags.json is not active")
    if as_list(data.get("bypass_actors")):
        problems.append("release-tags.json lets someone bypass it")
    problems += loose_tags(data)
    if "creation" in rules_of(data.get("rules")):
        problems.append("release-tags.json forbids creating a tag")
    return problems


def covers(ruleset: Data, tags: list[str]) -> bool:
    """Whether a ruleset of GitHub is about one of these tags."""

    def named(key: str, tag: str) -> bool:
        patterns = texts(dig(ruleset, "conditions", "ref_name", key))
        return any(
            pattern == "~ALL" or fnmatch.fnmatchcase(f"refs/tags/{tag}", pattern)
            for pattern in patterns
        )

    return any(named("include", tag) and not named("exclude", tag) for tag in tags)


def tag_guard_outcome(repo: Repo, missing: str) -> Outcome:
    """GH-05 and FLOW-12 without their file: whether GitHub itself guards the release tags."""
    status, data = repo.online.get("releases/latest")
    latest = as_dict(data) if status == OK else {}
    if latest.get("immutable") is True:
        return passed(f"releases are immutable, so GitHub locks their tags; {missing}")
    # the form of a tag of this project decides which ruleset is about it
    newest = ("tag", "--sort=-v:refname", "--list", "v[0-9]*", "[0-9]*")
    tags = [said(latest, "tag_name") or next(iter(repo.out(*newest).split()), "")]
    held: set[str] = set()
    for item in dicts(repo.ask("rulesets?per_page=100")):
        if item.get("target") == "tag" and item.get("enforcement") == "active":
            ruleset = as_dict(repo.ask(f"rulesets/{item.get('id')}"))
            if covers(ruleset, tags if tags[0] else ["v1.0.0", "1.0.0"]):
                held |= rules_of(ruleset.get("rules")).keys()
    guards = {"deletion": "a deletion", "update": "a move"}
    problems = naming(
        "GitHub does not stop on a release tag:",
        [what for kind, what in guards.items() if kind not in held],
    )
    return verdict(problems, f"GitHub protects the release tags; {missing}")


TAGS_FILE = ".github/rulesets/release-tags.json"


@check("FLOW-12", "makes_releases")
def check_flow_12(repo: Repo) -> Outcome:
    if only_on_github(repo, TAGS_FILE, "protects the release tags"):
        return tag_guard_outcome(repo, f"no {TAGS_FILE}")
    return verdict(tag_ruleset_problems(repo))


@check("FLOW-13")
def check_flow_13(repo: Repo) -> Outcome:
    text = repo.read("AGENTS.md").lower()
    if not text:
        return failed("AGENTS.md is missing")
    words = {
        "the issue": r"\bissue",
        "the branch": r"\bbranch",
        "the pull request": r"pull request",
        "waiting for CI": r"\bci\b",
        "not releasing": r"\brelease",
        "not moving a tag": r"\btag\b",
        "not changing settings": r"setting|ruleset",
        "not bypassing a check": r"bypass|--no-verify|skip",
    }
    missing = [what for what, pattern in words.items() if not re.search(pattern, text)]
    return verdict(naming("AGENTS.md says nothing of", missing))


UNTICKED = re.compile(r"^\s*[-*+] \[ \]", flags=re.MULTILINE)
TASK = re.compile(r"^\s*[-*+] \[[ xX]\]", flags=re.MULTILINE)


@check("FLOW-14")
def check_flow_14(repo: Repo) -> Outcome:
    issues = repo.ask_list("issue", state="open", fields="number,labels")
    if not issues:
        return skipped("no open issue")
    bare = [
        f"#{text_of(issue.get('number'))}"
        for issue in issues
        if not as_list(issue.get("labels"))
    ]
    return verdict(
        bare, f"{len(issues)} open issue(s)", about="open issues without a label: "
    )


@check("FLOW-15")
def check_flow_15(repo: Repo) -> Outcome:
    fields = "number,body,stateReason"
    done = [
        issue
        for issue in repo.ask_list("issue", state="closed", fields=fields)
        if said(issue, "stateReason").upper() == "COMPLETED"
        and TASK.search(said(issue, "body"))
    ]
    if not done:
        return skipped("no issue closed as completed has a task list")
    unticked = [
        f"#{text_of(issue.get('number'))}"
        for issue in done
        if UNTICKED.search(said(issue, "body"))
    ]
    return verdict(
        [f"closed as completed with items not ticked: {listing(unticked)}"]
        if unticked
        else [],
        f"{len(done)} issue(s) with a task list",
    )


@check("FLOW-16")
def check_flow_16(repo: Repo) -> Outcome:
    pulls = repo.ask_list("pr", state="open", fields="number,updatedAt")
    if not pulls:
        return skipped("no open pull request")
    stale: list[str] = []
    for pull in pulls:
        age = days_since(pull.get("updatedAt"))
        if age is not None and age > STALE_DAYS:
            stale.append(f"#{text_of(pull.get('number'))} ({int(age)} days)")
    return verdict(
        [
            f"open pull requests untouched for more than {STALE_DAYS} days: {listing(stale)}"
        ]
        if stale
        else [],
        f"{len(pulls)} open pull request(s)",
    )


# ---- CI


@check("CI-01")
def check_ci_01(repo: Repo) -> Outcome:
    if not repo.workflow_files:
        return failed("no workflow in .github/workflows/")
    name = repo.ci_workflow
    if name is None:
        return failed("no workflow runs on pull requests")
    on = triggers(repo.yaml(name))
    problems: list[str] = []
    if "pull_request" not in on:
        problems.append(f"{name} does not run on pull requests")
    elif {"paths", "paths-ignore"} & set(as_dict(on["pull_request"])):
        problems.append(f"{name} filters the paths of pull requests")
    push = as_dict(on.get("push"))
    branches = texts(push.get("branches"))
    if "push" not in on or (branches and not repo.main_branches & {*branches}):
        problems.append(f"{name} does not run on pushes to {repo.branch}")
    if "workflow_dispatch" not in on and repo.profile == "strict":
        problems.append(f"{name} cannot be started by hand (workflow_dispatch)")
    return verdict(problems, name)


def permission_problems(repo: Repo) -> list[str]:
    """Workflows whose token can do more than a job asked for.

    In strict each one starts with permissions: {}. In core a token that can only read is
    fine too, and so are jobs that each state what they need.
    """
    problems: list[str] = []
    for name in repo.workflow_files:
        workflow = repo.yaml(name)
        top: object = workflow.get("permissions")
        if top == {}:
            continue
        problem = f"{name} does not start with permissions: {{}}"
        if repo.profile == "strict":
            problems.append(problem)
        elif top is None:
            silent = [
                job_id
                for job_id, job in jobs_of(workflow).items()
                if "permissions" not in job
            ]
            if silent:
                problems.append(f"{problem}, and {', '.join(silent)} states none")
        elif "write" in permissions_of(workflow).values():
            problems.append(f"{name} gives every job a token that can write")
    return problems


@check("CI-02", "workflow_files")
def check_ci_02(repo: Repo) -> Outcome:
    """The token can do nothing, or only read, unless a job asks for more."""
    return verdict(permission_problems(repo))


def timeout_problems(repo: Repo) -> list[str]:
    """Jobs without timeout-minutes (a call of a reusable workflow cannot have one)."""
    return [
        f"{name}: job {job_id} has no timeout-minutes"
        for name, job_id, job in repo.jobs
        if "uses" not in job and "timeout-minutes" not in job
    ]


@check("CI-03", "workflow_files")
def check_ci_03(repo: Repo) -> Outcome:
    return verdict(timeout_problems(repo))


@check("CI-04", "workflow_files")
def check_ci_04(repo: Repo) -> Outcome:
    problems = [
        where
        for where, step in repo.steps
        if said(step, "uses").startswith("actions/checkout@")
        and said(step, "with", "persist-credentials") != "false"
    ]
    return verdict(problems, about="checkout keeps the token: ")


# a job that reads how the jobs before it ended, and a command that can end red
READS_RESULTS = re.compile(r"needs\.[\w*-]+\.result|tojson\(\s*needs\s*\)")
ENDS_RED = re.compile(
    r"alls-green|\bexit [1-9$]|\bsetFailed\b|\bjq (?:-\w+ )*-e|^[ \t]*(?:false|test)\b|\[\[? ",
    re.MULTILINE,
)


def gathers(job: Data) -> bool:
    """Whether a job is there to fail when one before it did, whatever its name."""
    steps = dicts(job.get("steps"))
    does = "\n".join(said(step, key) for step in steps for key in ("uses", "run"))
    return bool(READS_RESULTS.search(searchable(job).lower()) and ENDS_RED.search(does))


def gate_problems(repo: Repo) -> list[str]:
    """What the last job of CI lacks to gather the others."""
    jobs = jobs_of(repo.yaml(repo.ci_workflow))
    gates = [job_id for job_id, job in jobs.items() if job_name(job_id, job) == "CI"]
    if not gates and repo.profile != "strict":
        gates = [job_id for job_id, job in jobs.items() if gathers(job)]
    if not gates:
        named = " named CI" if repo.profile == "strict" else ""
        return [f"no job{named} gathers the others"]
    gate = max(gates, key=lambda job_id: len(texts(jobs[job_id].get("needs"))))
    job: Data = jobs[gate]
    name = plain(job_name(gate, job), LONGEST_VERSION)
    problems: list[str] = []
    missing = sorted(set(jobs) - {gate} - set(texts(job.get("needs"))))
    if missing:
        problems.append(f"the job {name} does not need {', '.join(missing)}")
    if "always()" not in said(job, "if"):
        problems.append(f"the job {name} does not run with if: always()")
    if "result" not in json.dumps(job) and not READS_RESULTS.search(
        searchable(job).lower()
    ):
        problems.append(f"the job {name} does not read needs.*.result")
    return problems


@check("CI-05")
def check_ci_05(repo: Repo) -> Outcome:
    if repo.ci_workflow is None:
        return failed("no CI workflow")
    jobs = list(jobs_of(repo.yaml(repo.ci_workflow)).values())
    # a matrix and a called workflow are several checks
    alone = len(jobs) == 1 and not {"strategy", "uses"} & jobs[0].keys()
    if alone and repo.profile != "strict":
        return skipped("CI has one job: there is nothing to gather")
    return verdict(gate_problems(repo))


def concurrency_of(workflow: Data) -> tuple[str, object]:
    """(group, cancel-in-progress) of a workflow."""
    value: object = workflow.get("concurrency")
    if isinstance(value, str):
        return value, None
    return said(value, "group"), as_dict(value).get("cancel-in-progress")


# what is the same for two pushes to a pull request, and what no two runs share
OF_A_PULL_REQUEST = re.compile(
    r"github\.(?:ref\b|ref_name\b|head_ref\b|event\.number\b|event\.pull_request\.(?:number|head\.ref)\b)"
)
OF_ONE_RUN = re.compile(r"\|\|\s*github\.(?:sha|run_id|run_number)\b")
EXPRESSION = re.compile(r"\$\{\{[^{}]*\}\}")
# a condition that keeps the runs of the default branch: github.ref != 'refs/heads/main'
SPARES_THE_BRANCH = re.compile(
    r"github\.ref(?:_name)?\s*!=|github\.event_name\s*!=\s*'push'|github\.head_ref"
)


def cancel_problems(repo: Repo) -> list[str]:
    """How the concurrency of CI fails to cancel the outdated run of a pull request, and only that."""
    group, cancel = concurrency_of(repo.yaml(repo.ci_workflow))
    grouped = "github.workflow" in group and "github.ref" in group
    limited = "pull_request" in text_of(cancel)
    if repo.profile != "strict":
        # two workflows in one group cancel each other: the group names its own in some way
        own = "github.workflow" in group or re.search(
            r"[a-z]", EXPRESSION.sub("", group), re.IGNORECASE
        )
        grouped = bool(own and OF_A_PULL_REQUEST.search(group))
        limited = (
            limited
            or bool(SPARES_THE_BRANCH.search(text_of(cancel)))
            or (cancel is True and bool(OF_ONE_RUN.search(group)))
        )
    problems: list[str] = []
    if not grouped:
        problems.append("CI has no concurrency group of github.workflow and github.ref")
    if not limited:
        problems.append("cancel-in-progress is not limited to pull requests")
    return problems


@check("CI-06")
def check_ci_06(repo: Repo) -> Outcome:
    """CI cancels an outdated run of a pull request; the release has its own group and never cancels."""
    if repo.ci_workflow is None:
        return failed("no CI workflow")
    group, _ = concurrency_of(repo.yaml(repo.ci_workflow))
    problems = cancel_problems(repo)
    # a workflow that tests and releases has one group, and a tag is no pull request
    if repo.release_workflow and repo.release_workflow != repo.ci_workflow:
        release_group, release_cancel = concurrency_of(repo.yaml(repo.release_workflow))
        if release_group and release_group == group:
            problems.append("the release shares the concurrency group of CI")
        if release_cancel is True:
            problems.append("a new tag cancels a release in progress")
    return verdict(problems)


@check("CI-07")
def check_ci_07(repo: Repo) -> Outcome:
    """CI runs every hook on every file and checks the commits."""
    if not repo.workflow_files:
        return failed("no workflow")
    commands = repo.ci_commands
    problems: list[str] = []
    if not re.search(r"(pre-commit|prek) run[^\n]*--all-files", commands):
        problems.append("CI does not run pre-commit run --all-files (make lint)")
    if not re.search(r"commit_msg|commitlint|make commits", commands):
        problems.append("CI does not check the commit messages (make commits)")
    return verdict(problems)


# --frozen-lockfile is an option of pnpm and of yarn: it says nothing of uv
UV_FROM_LOCK = re.compile(r"\bUV_(?:LOCKED|FROZEN)\b|--(?:locked|frozen)(?![\w-])")


@check("CI-08")
def check_ci_08(repo: Repo) -> Outcome:
    if not repo.locks:
        return skipped("no lock file")
    if not repo.workflow_files:
        return skipped("no workflow")
    locked_by_uv = any(lock.rpartition("/")[2] == "uv.lock" for lock in repo.locks)
    problems: list[str] = []
    for name in repo.workflow_files:
        # a comment installs nothing and sets nothing
        lines = [
            raw.split(" #")[0]
            for raw in repo.read(name).splitlines()
            if not raw.lstrip().startswith("#")
        ]
        text = "\n".join(lines)
        uses_uv = "setup-uv" in text or bool(re.search(r"\buv (sync|run)\b", text))
        if locked_by_uv and uses_uv and not UV_FROM_LOCK.search(text):
            problems.append(f"{name} runs uv without UV_LOCKED=1")
        for line in lines:
            if re.search(r"\bnpm (install|i)\b(?![^\n]*\.tgz)(?![^\n]*\s-g\b)", line):
                problems.append(f"{name}: npm install instead of npm ci")
            if re.search(r"\bpnpm install\b", line) and "--frozen-lockfile" not in line:
                problems.append(f"{name}: pnpm install without --frozen-lockfile")
            if re.search(r"\byarn install\b", line) and not re.search(
                r"--immutable|--frozen-lockfile", line
            ):
                problems.append(f"{name}: yarn install without --immutable")
    return verdict(problems)


@check("CI-09", "workflow_files")
def check_ci_09(repo: Repo) -> Outcome:
    problems = [
        where
        for where, step in repo.steps
        if INJECTION.search(said(step, "run") + said(step, "with", "script"))
    ]
    return verdict(problems, about="a value of the event in a script: ")


def fork_checkouts(workflow: Data) -> list[str]:
    """The steps that fetch the code of a pull request, without a condition that keeps forks out."""
    found: list[str] = []
    for job, step in steps_of(workflow):
        conditions = " ".join(
            said(holder, "if") for holder in (jobs_of(workflow)[job], step)
        )
        fetched = searchable([step.get("run"), step.get("with")])
        is_checkout = "checkout" in said(step, "uses") or bool(
            re.search(
                r"\bgh pr checkout\b|\bgit (?:fetch|pull|checkout|clone)\b", fetched
            )
        )
        if (
            is_checkout
            and PR_HEAD.search(f"{fetched} {searchable(step.get('env'))}")
            and not OWN_CODE_ONLY.search(conditions)
        ):
            found.append(step_label(job, step))
    return found


@check("CI-10", "workflow_files")
def check_ci_10(repo: Repo) -> Outcome:
    """No privileged trigger fetches the code of a pull request; strict has no pull_request_target."""
    problems: list[str] = []
    targets: list[str] = []
    runs: list[str] = []
    for name in repo.workflow_files:
        workflow = repo.yaml(name)
        used = [event for event in PRIVILEGED if event in triggers(workflow)]
        if "allow-unsafe-pr-checkout" in repo.read(name):
            problems.append(f"{name} sets allow-unsafe-pr-checkout")
        if not used:
            continue
        steps = fork_checkouts(workflow)
        if steps:
            problems.append(
                f"{name} runs on {used[0]} and fetches the code of a pull request ({listing(steps)})"
            )
        elif "pull_request_target" in used and repo.profile == "strict":
            problems.append(f"{name} runs on pull_request_target")
        elif "pull_request_target" in used:
            targets.append(name)
        else:
            runs.append(name)
    if problems:
        return verdict(problems)
    if targets:
        return manual(
            f"{', '.join(targets)} runs on pull_request_target without the code of the pull "
            "request: read that no step runs its title, its branch or its artifacts"
        )
    note = (
        f"read {', '.join(runs)} by hand: a workflow_run treats artifacts as data"
        if runs
        else ""
    )
    return passed(note)


def release_problems(repo: Repo) -> list[str]:
    """What the release workflow lacks (CI-11)."""
    name = repo.release_workflow or ""
    workflow = repo.yaml(name)
    on = triggers(workflow)
    problems: list[str] = []
    tags = texts(dig(on, "push", "tags"))
    if not tags or any(not tag.startswith("v") for tag in tags) or set(on) - {"push"}:
        problems.append(f"{name} does not run on version tags only")
    jobs = jobs_of(workflow)
    ci_file = Path(repo.ci_workflow or "ci.yml").name
    callers = {
        job_id for job_id, job in jobs.items() if said(job, "uses").endswith(ci_file)
    }
    if not callers:
        problems.append(f"{name} does not run the jobs of CI first")
    publishers = [
        job_id for job_id, job in jobs.items() if RELEASE_STEP.search(searchable(job))
    ]
    problems.extend(
        f"{name}: {job_id} does not wait for the jobs of CI"
        for job_id in publishers
        if callers and not callers & set(texts(jobs[job_id].get("needs")))
    )
    text = repo.read(name)
    inline_check = bool(
        re.search(
            r"(ref_name|GITHUB_REF\w*)[\s\S]{0,600}version|version[\s\S]{0,600}(ref_name|GITHUB_REF\w*)",
            text,
        )
    )
    if "release-check" not in text and not inline_check:
        problems.append(f"{name} does not check the tag (make release-check)")
    for job_id, step in steps_of(workflow):
        uses = said(step, "uses")
        options = as_dict(step.get("with"))
        cached = (
            uses.startswith("actions/cache")
            or bool(re.search(r"setup-(node|python)", uses) and options.get("cache"))
            # setup-node caches by itself when package.json names its package manager
            or bool(
                "setup-node" in uses
                and as_dict(repo.package_json).get("packageManager")
                and said(options, "package-manager-cache") != "false"
            )
        )
        if cached or ("setup-uv" in uses and said(options, "enable-cache") != "false"):
            problems.append(f"{name}: {job_id} uses a cache")
    if not re.search(r"actions/attest", text) and not pypi_attests(text):
        problems.append(f"{name} does not attest the files it publishes")
    return problems


@check("CI-11", "makes_releases")
def check_ci_11(repo: Repo) -> Outcome:
    """The release runs on a version tag, after CI, checks the tag, uses no cache and attests."""
    if not repo.release_workflow:
        return failed("no release workflow")
    return verdict(release_problems(repo), repo.release_workflow)


@check("CI-12")
def check_ci_12(repo: Repo) -> Outcome:
    """Only the publishing jobs may write, and the jobs that upload run in an environment."""
    if not (repo.makes_releases or repo.publishes):
        return skipped("the project makes no release and publishes nothing")
    problems: list[str] = []
    publishing = {name for name, _, _ in repo.publishes}
    for name in repo.workflow_files:
        if name == repo.release_workflow:
            continue
        workflow = repo.yaml(name)
        problems.extend(
            f"{name}: the workflow asks for {scope}: write"
            for scope, level in permissions_of(workflow).items()
            if scope in WRITE_SCOPES and level == "write"
        )
        for job_id, job in jobs_of(workflow).items():
            text = searchable(job)
            needed: set[str] = set()
            # a trusted publisher names one workflow: in another one the identity publishes nothing
            if name not in publishing or PROVES_IDENTITY.search(text):
                needed.add("id-token")
            if WRITES_CODE.search(text):
                needed.add("contents")
            problems.extend(
                f"{name}: {job_id} asks for {scope}: write"
                for scope, level in permissions_of(job).items()
                if scope in WRITE_SCOPES and level == "write" and scope not in needed
            )
    problems.extend(
        f"{name}: {job_id} uploads without an environment"
        for name, job_id, job in repo.publishes
        if not job.get("environment")
    )
    return verdict(problems)


@check("CI-13")
def check_ci_13(repo: Repo) -> Outcome:
    local = [
        f"{name}:{number}"
        for name in repo.workflow_files
        for number, line in enumerate(repo.read(name).splitlines(), start=1)
        if (match := USES_LINE.match(line)) and match["ref"].startswith("./")
    ]
    called = any("$/" in repo.read(name) for name in repo.workflow_files)
    if not local and not called:
        return skipped("no workflow calls an action of its own repository")
    return verdict(local, about="called with ./ instead of $/: ")


def image_references(repo: Repo) -> list[tuple[str, str]]:
    """(where, image) of every container, service and docker:// action."""
    found: list[tuple[str, str]] = []
    for name in repo.workflow_files:
        for job_id, job in jobs_of(repo.yaml(name)).items():
            container: object = job.get("container")
            image = (
                text_of(container)
                if isinstance(container, str)
                else said(container, "image")
            )
            if image:
                found.append((f"{name}: {job_id}", image))
            for service, value in as_dict(job.get("services")).items():
                image = (
                    text_of(value) if isinstance(value, str) else said(value, "image")
                )
                if image:
                    found.append((f"{name}: {job_id}.{service}", image))
        found += [
            (f"{name}: {step_label(job, step)}", said(step, "uses"))
            for job, step in steps_of(repo.yaml(name))
            if said(step, "uses").startswith("docker://")
        ]
    return found


@check("CI-14")
def check_ci_14(repo: Repo) -> Outcome:
    images = image_references(repo)
    if not images:
        return skipped("no container, service or docker:// action")
    loose = [f"{where} ({image})" for where, image in images if "@sha256:" not in image]
    return verdict(loose, f"{len(images)} image(s)", about="not pinned by digest: ")


# a step that runs an agent: an action, or a command without a person in front of it
AGENT_ACTION = re.compile(
    r"^(?:anthropics/claude-code-(?:base-)?action|openai/codex-action"
    r"|google-github-actions/run-gemini-cli|[\w-]+/opencode/github)@"
)
AGENT_COMMAND = re.compile(
    r"\b(?:claude|gemini|copilot)\b[^\n|;&]{0,500}?\s(?:-p|--print|--prompt|-y|--yolo)\b"
    r"|\bcodex exec\b|\bopencode run\b"
)
# these two refuse who cannot write to the repository, unless an input lets everyone in
AGENT_ASKS = re.compile(r"^(?:anthropics/claude-code-action|openai/codex-action)@")
AGENT_OPENED = ("allowed_non_write_users", "allowed_bots", "allow-users")
STRANGERS = set(
    words(
        "issues issue_comment discussion discussion_comment pull_request_target"
        " pull_request_review pull_request_review_comment workflow_run"
    )
)
# what only a person with rights on the repository does to an issue
INSIDERS = set(words("labeled unlabeled assigned unassigned milestoned demilestoned"))
GUARD = re.compile(
    r"author_association|(?:\bactor|\.login|\.label\.name)\s*==|getCollaboratorPermissionLevel"
    r"|(?<!!)contains\((?:[^()]|\([^()]*\)){0,300}(?:\bactor|\.login|\.labels)\b|/collaborators/"
)
MODEL_KEY = re.compile(r"GITHUB_TOKEN|(?:ANTHROPIC|CLAUDE|OPENAI|CODEX|GEMINI|GOOGLE)_")
ANY_COMMAND = re.compile(
    r"(?<!dis)allowed[-_]?tools\b(?:(?!disallow)[^\n]){0,500}?\bBash\b(?!\()|\bBash\(\*"
    r"|dangerously|bypassPermissions|--yolo|danger-full-access|safety-strategy: unsafe",
    flags=re.IGNORECASE,
)
THEIR_WORDS = re.compile(
    r"\$\{\{[^}]{0,300}?\bgithub\.(?:head_ref|event\.[\w.]*\b(?:title|body|message|ref|head_branch))\b"
)


def is_open(workflow: Data, job: Data, step: Data) -> bool:
    """Whether a person without rights on the repository can start this agent."""
    events = {
        event: texts(dig(on, "types")) for event, on in triggers(workflow).items()
    }
    if not any(
        set(events[name] or ["any"]) - INSIDERS for name in STRANGERS & events.keys()
    ):
        return False
    let_in = [said(step, "with", name) for name in AGENT_OPENED]
    if AGENT_ASKS.match(said(step, "uses")) and "*" not in "".join(let_in):
        return False
    # a condition, a script of the job, or a job before it may ask who started the run
    asked: list[object] = [job.get("if"), step.get("if")]
    asked += [jobs_of(workflow).get(name) for name in texts(job.get("needs"))]
    for item in as_list(job.get("steps")):
        asked += [said(item, "run"), said(item, "with", "script")]
    found = searchable(asked)
    return not (GUARD.search(found) or OWN_CODE_ONLY.search(found))


def agent_powers(workflow: Data, job: Data, step: Data) -> list[str]:
    """What a stranger gets hold of through an agent that reads what they write."""
    holder = job if "permissions" in job else workflow
    powers = [
        f"{scope}: write"
        for scope, level in permissions_of(holder).items()
        if level == "write" and scope not in {"issues", "pull-requests", "discussions"}
    ]
    secrets = re.findall(r"secrets\.(\w+)", json.dumps([workflow.get("env"), job]))
    powers += sorted({name for name in secrets if not MODEL_KEY.match(name)})
    options = as_dict(step.get("with"))
    prompt = said(options, "prompt") + said(step, "run")
    settings = [f"{key}: {text_of(options[key])}" for key in options if key != "prompt"]
    cache = said(job, "cache-mode") or said(workflow, "cache-mode")
    for holds, power in (
        ("permissions" not in holder, "the default token"),
        (cache.startswith("write"), "a cache it can write"),
        (ANY_COMMAND.search("\n".join([*settings, said(step, "run")])), "any command"),
        (THEIR_WORDS.search(prompt), "their own words in its prompt"),
    ):
        powers += [power] if holds else []
    # words alone do nothing: the agent reads the issue anyway
    return [] if powers == ["their own words in its prompt"] else powers


@check("CI-15", "workflow_files")
def check_ci_15(repo: Repo) -> Outcome:
    """An agent a stranger can start has no right, no secret and no tool that does harm."""
    problems: list[str] = []
    agents: set[str] = set()
    for name in repo.workflow_files:
        workflow = repo.yaml(name)
        for job_id, step in steps_of(workflow):
            if not AGENT_ACTION.match(said(step, "uses")) and not AGENT_COMMAND.search(
                said(step, "run")
            ):
                continue
            agents.add(name)
            job = jobs_of(workflow)[job_id]
            powers = agent_powers(workflow, job, step)
            if powers and is_open(workflow, job, step):
                problems.append(
                    f"{name}: {step_label(job_id, step)} gives a stranger {' and '.join(powers)}"
                )
    if not agents:
        return skipped("no workflow runs an agent")
    return verdict(problems, f"{len(agents)} workflow(s) with an agent")


# ---- security


ACTIONS_LOCK = ".github/workflows/actions.lock"


def unpinned_actions(repo: Repo) -> list[str]:
    """uses: lines that are neither a commit hash with its version, nor locked."""
    problems: list[str] = []
    workflows = as_dict(repo.yaml(repo.has(ACTIONS_LOCK)).get("workflows"))
    for name in repo.files:
        if not (WORKFLOW_FILE.match(name) or ACTION_FILE.match(name)):
            continue
        locked = {ref.lower() for ref in texts(workflows.get(name))}
        for number, line in enumerate(repo.read(name).splitlines(), start=1):
            match = USES_LINE.match(line)
            if not match or match["ref"].startswith(("./", "$/", "docker://")):
                continue
            path, _, version = match["ref"].partition("@")
            # the lock file names the repository of an action, without its folder, and
            # holds no reusable workflow
            action = "/".join(path.split("/")[:2])
            if f"{action}@{version}".lower() in locked and "/.github/" not in path:
                continue
            if not SHA.match(version):
                problems.append(f"{name}:{number} {match['ref']}")
            elif not re.match(r"v?\d", match["comment"] or ""):
                problems.append(f"{name}:{number} has no version comment (# vX.Y.Z)")
    return problems


@check("SEC-01", "workflow_files")
def check_sec_01(repo: Repo) -> Outcome:
    problems = unpinned_actions(repo)
    return verdict(
        [f"not pinned to a commit: {listing(problems)}; run scripts/pin_actions.py"]
        if problems
        else []
    )


@check("SEC-02", "workflow_files")
def check_sec_02(repo: Repo) -> Outcome:
    if not repo.has(ACTIONS_LOCK):
        return failed(
            f"no {ACTIONS_LOCK}: gh extension install github/gh-actions-lock, then gh actions-lock"
        )
    return passed("verify it: gh actions-lock --verify-local")


NO_SEMVER_COOLDOWN = frozenset(
    {"github-actions", "pre-commit", "docker", "docker-compose"}
)


def waits(cooldown: Data, *, strict: bool) -> bool:
    """Whether an entry of Dependabot waits before it takes a release: a week, or the days of GitHub."""
    days: object = cooldown.get("default-days", DEFAULT_COOLDOWN)
    if isinstance(days, int) and days >= COOLDOWN_DAYS:
        return True
    if strict or "*" in texts(cooldown.get("exclude")):
        return False
    # less than a week is enough as long as no kind of version waits less than GitHub does
    given = [days, *(cooldown[key] for key in cooldown if key.startswith("semver-"))]
    return all(isinstance(each, int) and each >= DEFAULT_COOLDOWN for each in given)


def renovate_outcome(repo: Repo) -> Outcome | None:
    """How long Renovate waits before it offers a new release; None without Renovate."""
    name = repo.has(*RENOVATE_FILES)
    text = repo.read(name)
    if name is None:
        if "renovate" not in repo.package_json:
            return None
        name = "package.json"
        text = json.dumps(repo.package_json["renovate"])
    text = re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE)
    ages = [in_days(age) for age in RENOVATE_AGE.findall(text)]
    asked = COOLDOWN_DAYS if repo.profile == "strict" else DEFAULT_COOLDOWN
    if ages and max(ages) >= asked:
        return passed(f"Renovate waits {max(ages):g} days ({name})")
    wanted = f'minimumReleaseAge: "{asked} days"'
    if ages:
        return failed(
            f"Renovate waits {max(ages):g} of {asked} days: set {wanted} in {name}"
        )
    preset = RENOVATE_PRESET.search(text)
    if preset:
        return manual(
            f"{name} takes its rules from {preset[1]}: read that it sets {wanted}"
        )
    return failed(f"Renovate takes a release at once: set {wanted} in {name}")


# the ecosystems of Dependabot that read the manifest of one folder
OF_A_FOLDER = frozenset({"npm", "uv", "pip"})
Folders = dict[str, tuple[set[str], list[str]]]


def folder_of(path: str) -> str:
    """A folder as Dependabot names it, /web/, the way the audit does: web, and . for the root."""
    return "/".join(part for part in path.split("/") if part not in ("", ".")) or "."


def folders_read(updates: list[Data]) -> Folders:
    """For each ecosystem of Dependabot: the folders its entries name, and the patterns of `directories`.

    `directory` names one folder and takes no pattern. An entry that names none reads the root.
    """
    read: Folders = {}
    for update in updates:
        named, patterns = read.setdefault(
            said(update, "package-ecosystem"), (set(), [])
        )
        one = said(update, "directory")
        many = texts(update.get("directories"))
        if one or not many:
            named.add(folder_of(one))
        for path in many:
            if not re.search(r"[*?\[]", path):
                named.add(folder_of(path))
            elif len(patterns) < MAX_GLOBS:
                patterns.append(path)
    return read


def unread_folders(repo: Repo, updates: list[Data]) -> list[str]:
    """The folders with a manifest that no entry of their ecosystem reads: "npm in /web".

    The root, for the ecosystems that have an entry, and every project in a folder of its own.
    """
    read = folders_read(updates)
    wanted = [
        (ecosystem, ".") for ecosystem in repo.ecosystems & OF_A_FOLDER & set(read)
    ]
    for project in repo.projects:
        if not repo.depends(project):
            continue
        uv = f"{project.path}/uv.lock" in repo.locks_of(project)
        python = "uv" if uv else "pip"
        wanted.append((python if project.kind == "python" else "npm", project.path))
    problems: list[str] = []
    for ecosystem, folder in sorted(wanted):
        # bun updates a Node.js project too; a pattern is not taken to hold the root
        names = (ecosystem, "bun") if ecosystem == "npm" else (ecosystem,)
        if not any(
            folder in named
            or (folder != "." and any(glob_matches(glob, folder) for glob in patterns))
            for named, patterns in (read.get(name, (set(), [])) for name in names)
        ):
            problems.append(
                f"no entry for {ecosystem} in /{'' if folder == '.' else folder}"
            )
    return problems


@check("SEC-03")
def check_sec_03(repo: Repo) -> Outcome:
    """Dependabot updates every ecosystem after a cooldown, or Renovate does; in groups in strict."""
    name = repo.has(".github/dependabot.yml", ".github/dependabot.yaml")
    if name is None:
        return renovate_outcome(repo) or failed(
            "no .github/dependabot.yml and no Renovate"
        )
    strict = repo.profile == "strict"
    short = (
        f"has no cooldown.default-days of {COOLDOWN_DAYS} or more"
        if strict
        else f"waits less than {DEFAULT_COOLDOWN} days before it takes a release (cooldown)"
    )
    updates = [as_dict(item) for item in as_list(repo.yaml(name).get("updates"))]
    entries: dict[str, int] = {}
    for update in updates:
        ecosystem = said(update, "package-ecosystem")
        entries[ecosystem] = entries.get(ecosystem, 0) + 1
    problems = [
        f"no entry for {ecosystem}"
        for ecosystem in sorted(repo.ecosystems - set(entries))
    ]
    problems += unread_folders(repo, updates)
    for update in updates:
        ecosystem = said(update, "package-ecosystem")
        label = ecosystem
        if entries[ecosystem] > 1:
            # two entries of one ecosystem differ by their folders
            where = said(update, "directory") or ", ".join(
                texts(update.get("directories"))[:MAX_LISTED]
            )
            label = plain(f"{ecosystem} of {where or '/'}", LONGEST_GLOB)
        cooldown = as_dict(update.get("cooldown"))
        if not update.get("schedule"):
            problems.append(f"{label} has no schedule")
        if not waits(cooldown, strict=strict):
            problems.append(f"{label} {short}")
        if ecosystem in NO_SEMVER_COOLDOWN and any(
            key.startswith("semver-") for key in cooldown
        ):
            problems.append(f"{label} sets semver-*-days, which it does not support")
        if strict and not update.get("groups"):
            problems.append(f"{label} has no group")
    return verdict(problems, f"{', '.join(sorted(entries))}")


@check("SEC-04")
def check_sec_04(repo: Repo) -> Outcome:
    only_public(repo, ": dependency review needs GitHub Advanced Security")
    jobs = jobs_of(repo.yaml(repo.ci_workflow))
    reviewing = [
        job_id
        for job_id, job in jobs.items()
        if "dependency-review-action" in json.dumps(job)
    ]
    if not reviewing:
        return failed("CI does not run actions/dependency-review-action")
    problems = [
        f"{job_id} does not set fail-on-severity"
        for job_id in reviewing
        if "fail-on-severity" not in json.dumps(jobs[job_id])
    ]
    gate: Data = next(
        (job for job_id, job in jobs.items() if job_name(job_id, job) == "CI"), {}
    )
    needs = set(texts(gate.get("needs")))
    problems.extend(
        f"the job CI does not wait for {job_id}"
        for job_id in reviewing
        if job_id not in needs
    )
    return verdict(problems)


@check("SEC-05")
def check_sec_05(repo: Repo) -> Outcome:
    if not publishes_files(repo):
        return skipped("the project publishes no file")
    only_public(repo, ": attestations need GitHub Enterprise Cloud")
    problems: list[str] = []
    for job_id, job in jobs_of(repo.yaml(repo.release_workflow)).items():
        if "actions/attest" not in json.dumps(job):
            continue
        scopes = permissions_of(job)
        missing = [
            scope
            for scope in ("id-token", "attestations", "artifact-metadata")
            if scopes.get(scope) != "write"
        ]
        if missing:
            problems.append(f"{job_id} lacks {', '.join(missing)}: write")
        break
    else:
        text = repo.read(repo.release_workflow)
        if RELEASE_STEP.search(text) or not pypi_attests(text):
            problems.append(f"{repo.release_workflow} does not run actions/attest")
    if "gh attestation verify" not in repo.community("SECURITY.md")[0]:
        problems.append("SECURITY.md does not show gh attestation verify")
    return verdict(problems)


@check("SEC-06")
def check_sec_06(repo: Repo) -> Outcome:
    if not repo.publishes:
        return skipped("nothing is published to PyPI or npm")
    problems: list[str] = []
    for name, job_id, job in repo.publishes:
        text = json.dumps(job)
        if permissions_of(job).get("id-token") != "write":
            problems.append(f"{name}: {job_id} lacks id-token: write")
        # GITHUB_TOKEN is made for the run and ends with it: nobody stored it
        if re.search(
            r"secrets\.(?!GITHUB_TOKEN\b)\w*(TOKEN|PASSWORD|PYPI|NPM)\w*",
            text,
            flags=re.IGNORECASE,
        ):
            problems.append(f"{name}: {job_id} uses a stored token")
    if repo.github:
        status, data = repo.api("actions/secrets")
        names = [said(item, "name") for item in as_list(as_dict(data).get("secrets"))]
        problems.extend(
            f"a stored secret {secret}"
            for secret in names
            if status == OK and re.search(r"PYPI|NPM", secret)
        )
    return verdict(problems)


def environment_of(job: Data) -> str:
    """The environment a job runs in, or an empty name."""
    return said(job, "environment", "name") or said(job, "environment")


@check("SEC-07")
def check_sec_07(repo: Repo) -> Outcome:
    # the jobs that publish, and those of the release workflow
    found = {
        environment_of(job)
        for name, job_id, job in repo.jobs
        if name == repo.release_workflow or (name, job_id, job) in repo.publishes
    }
    environments = sorted(found - {""})
    if not environments and not repo.publishes:
        return skipped("no job publishes to a registry from an environment")
    if not environments:
        return failed("the publishing jobs run in no environment")
    if repo.github is None:
        return manual(
            f"environments {', '.join(environments)}: their tag policy is a setting of GitHub (--github)"
        )
    problems: list[str] = []
    for environment in environments:
        path = f"environments/{environment}/deployment-branch-policies"
        status, data = repo.online.get(path)
        # 404: no such environment, or one without a policy; who reads the code sees both
        missing = status == NOT_FOUND and bool(repo.described)
        policies = (
            []
            if missing
            else dicts(dig(answered(path, status, data), "branch_policies"))
        )
        if not any(
            said(item, "name") == "v*" and said(item, "type") == "tag"
            for item in policies
        ):
            problems.append(
                f"the environment {environment} does not limit itself to tags v*"
            )
    return verdict(problems)


@check("SEC-08")
def check_sec_08(repo: Repo) -> Outcome:
    """Scorecard runs weekly and on main and publishes, for the badge and not as alerts."""
    only_public(repo)
    names = [
        name
        for name in repo.workflow_files
        if "ossf/scorecard-action" in repo.read(name)
    ]
    if not names:
        return failed("no workflow runs ossf/scorecard-action")
    text = repo.read(names[0])
    on = triggers(repo.yaml(names[0]))
    problems = (
        []
        if {"schedule", "push"} <= set(on)
        else [f"{names[0]} does not run weekly and on main"]
    )
    if not re.search(r"publish_results:\s*true", text):
        problems.append("publish_results is not true")
    if "upload-sarif" in text:
        problems.append(
            f"{names[0]} uploads its grades to code scanning, where they stay open as alerts"
        )
    if "api.scorecard.dev" not in repo.read("README.md"):
        problems.append("the README has no Scorecard badge")
    return verdict(problems)


@check("SEC-09")
def check_sec_09(repo: Repo) -> Outcome:
    """Secrets go to the step that needs them, never inherited, never written in a file."""
    using = [
        name
        for name in repo.workflow_files
        if re.search(r"secrets\.(?!GITHUB_TOKEN\b)\w+", repo.read(name))
    ]
    inherit = [
        name
        for name in repo.workflow_files
        if re.search(r"secrets:\s*inherit", repo.read(name))
    ]
    if not using and not inherit:
        return skipped("no workflow uses a secret")
    problems = [f"{name} passes secrets: inherit" for name in inherit]
    for name in using:
        workflow = repo.yaml(name)
        holders: list[tuple[str, object]] = [("the workflow", workflow.get("env"))]
        holders += [
            (f"job {job_id}", job.get("env"))
            for job_id, job in jobs_of(workflow).items()
        ]
        problems.extend(
            f"{name}: {holder} gives a secret to every step"
            for holder, env in holders
            if "secrets." in json.dumps(env)
        )
        if re.search(r"password:\s*(?!\$\{\{)\S+", repo.read(name)):
            problems.append(f"{name} writes a password")
    return verdict(problems)


@check("SEC-10")
def check_sec_10(repo: Repo) -> Outcome:
    name = repo.has(".pre-commit-config.yaml", ".pre-commit-config.yml")
    if name is None:
        return failed(".pre-commit-config.yaml is missing")
    loose = [
        f"rev {match['rev']}"
        for line in repo.read(name).splitlines()
        if (match := REV_LINE.match(line))
        and not (SHA.match(match["rev"]) and match["comment"])
    ]
    return verdict(
        [f"not frozen: {listing(loose)}; run pre-commit autoupdate --freeze"]
        if loose
        else []
    )


@check("SEC-11")
def check_sec_11(repo: Repo) -> Outcome:
    if not publishes_files(repo):
        return skipped("the project publishes no file")
    if re.search(
        r"sbom-path|syft|cyclonedx|spdx|sbom-action",
        repo.read(repo.release_workflow),
        flags=re.IGNORECASE,
    ):
        return passed()
    return failed(f"{repo.release_workflow} publishes no SBOM")


ALERTS: dict[str, str] = {
    "Dependabot": "dependabot/alerts",
    "code scanning": "code-scanning/alerts",
    "secret scanning": "secret-scanning/alerts",
}


@check("SEC-12")
def check_sec_12(repo: Repo) -> Outcome:
    """No alert of Dependabot, code scanning or secret scanning is open for more than a week."""
    problems: list[str] = []
    read: list[str] = []
    hidden: list[str] = []
    for kind, path in ALERTS.items():
        status, data = repo.online.get(f"{path}?state=open&per_page=100")
        if status in {FORBIDDEN, NOT_FOUND} and re.search(
            "disabled|no analysis", text_of(data).lower()
        ):
            continue  # the feature is off: GH-06, GH-07 and GH-09 say so
        if status == NOT_FOUND:
            if repo.visiting:
                hidden.append(kind)
            continue
        read.append(kind)
        old: list[str] = []
        for alert in dicts(answered(path, status, data)):
            age = days_since(alert.get("created_at"))
            if age is not None and age > ALERT_DAYS:
                old.append(f"#{text_of(alert.get('number'))} ({int(age)} days)")
        if old:
            problems.append(
                f"{kind} alerts open for more than {ALERT_DAYS} days: {listing(old)}"
            )
    if hidden and not problems:
        seen = f"; read: {', '.join(read)}" if read else ""
        return manual(
            f"GitHub shows the alerts of {' and '.join(hidden)} only to an admin of the "
            f"repository{seen}"
        )
    if not read:
        return skipped("GitHub keeps no alert: its security features are off")
    return verdict(problems, f"read: {', '.join(read)}")


# who reads a lock file, the unit of the time to wait, and where that time is set
WAITS = {
    "uv.lock": "uv d uv.toml:exclude-newer pyproject.toml:tool.uv.exclude-newer",
    "poetry.lock": "Poetry d poetry.toml:solver.min-release-age",
    "package-lock.json": "npm d .npmrc:min-release-age",
    "pnpm-lock.yaml": "pnpm m .npmrc:minimum-release-age pnpm-workspace.yaml:minimumReleaseAge",
    "yarn.lock": "Yarn m .yarnrc.yml:npmMinimalAgeGate",
    "bun.lock": "Bun s bunfig.toml:install.minimumReleaseAge",
}
# the version from which a release waits for a day without a setting
WAITS_UNASKED = {"pnpm": (11, 0), "Yarn": (4, 15)}


def setting_at(repo: Repo, place: str) -> object:
    """The value at `file:key.key`, or None."""
    name, _, keys = place.partition(":")
    if name.endswith(".toml"):
        data = load_toml(repo.read(name))
    elif name.endswith(".npmrc"):
        data = dict(re.findall(r"(?m)^\s*([\w-]+)\s*=\s*(\S+)", repo.read(name)))
    else:
        data = repo.yaml(name)
    return dig(data, *keys.split("."))


@check("SEC-13")
def check_sec_13(repo: Repo) -> Outcome:
    """Each package manager waits a day or more, by a setting or by its version."""
    problems: list[str] = []
    waiting: list[str] = []
    # a project in a folder of its own installs alone, with the settings of its folder
    held = [("", repo.lock_files)]
    held += [(f"{project.path}/", repo.locks_of(project)) for project in repo.projects]
    for home, locks in held:
        declared = said(repo.manifest(f"{home}package.json"), "packageManager")
        manager, _, version = declared.partition("@")
        numbers = tuple(int(part) for part in re.findall(r"\d+", version)[:2])
        for path in locks:
            lock = path[len(home) :]
            # Yarn 1 cannot wait
            if lock not in WAITS or "# yarn lockfile v1" in repo.read(path)[:200]:
                continue
            name, unit, *places = WAITS[lock].split()
            found = [setting_at(repo, home + place) for place in places]
            days = max(
                (in_days(item, unit) for item in found if item is not None), default=-1
            )
            if days < 0:
                unasked = WAITS_UNASKED.get(name)
                days = int(
                    manager == name.lower() and bool(unasked) and numbers >= unasked
                )
            waiting.append(at(home, f"{name} waits {days:g} day(s)"))
            if days < 1:
                file, _, key = places[-1].partition(":")
                told = (
                    f"{name} waits {days:g} day(s)"
                    if days
                    else f"{name} takes a release at once"
                )
                problems.append(at(home, f"{told}: set {key} in {home}{file}"))
    if not waiting:
        return skipped("no lock file of a package manager that can wait")
    more = f" and {len(waiting) - MAX_LISTED} more" if len(waiting) > MAX_LISTED else ""
    return verdict(problems, ", ".join(waiting[:MAX_LISTED]) + more)


@check("SEC-14")
def check_sec_14(repo: Repo) -> Outcome:
    """An environment with a reviewer, or npm's staged publishing, stands before the registry."""
    if not repo.publishes:
        return skipped("nothing is published to PyPI or npm")
    jobs = [
        (f"{name}: {job_id}", environment_of(job))
        for name, job_id, job in repo.publishes
        if "npm stage publish" not in repo.publishing_of(job)
    ]
    if not jobs:
        return passed("npm stage publish: a maintainer approves each version")
    only_public(repo, ": the reviewers of an environment need GitHub Enterprise")
    problems = naming(
        "no environment to ask a person:", [name for name, env in jobs if not env]
    )
    for name in sorted({env for _, env in jobs if env}):
        rules = dicts(as_dict(repo.ask(f"environments/{name}")).get("protection_rules"))
        if "required_reviewers" not in {said(rule, "type") for rule in rules}:
            problems.append(f"the environment {name} has no required reviewer")
    return verdict(problems)


# what an agent reads as instructions, or runs, when somebody opens the repository with it
STEERS = re.compile(
    r"(?:^|/)(?:AGENTS|CLAUDE|GEMINI|SKILL)\.md$|^\.(?:claude|cursor|codex|gemini|agents|windsurf)/"
    r"|^\.(?:cursorrules|windsurfrules|clinerules)|^\.(?:vscode/)?mcp\.json$"
    r"|^\.github/(?:copilot-instructions\.md$|(?:instructions|agents|prompts)/)"
)
# zero-width space and joiner of words, marks that turn the direction of the text, tags,
# selectors in a row; the flags of England, Scotland and Wales are written with tags
HIDDEN = re.compile(
    "[\u200b\u2060-\u2064\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]"
    "|[\ufe00-\ufe0f\U000e0100-\U000e01ef]{2}"
)
FLAG = re.compile("\U0001f3f4[\U000e0020-\U000e007f]+")


def is_owned(name: str, pattern: str) -> bool:
    """Whether a pattern of CODEOWNERS covers a file; each ** takes as little as it can."""
    path = name.split("/")
    parts = pattern.strip("/").split("/")
    if "/" not in pattern.rstrip("/"):
        parts.insert(0, "**")
    if not pattern.endswith("/*"):
        # a folder covers all it holds
        parts += ["*"] * pattern.endswith("/") + ["**"]
    at = place = back = 0
    last = -1
    while place < len(path):
        if parts[at : at + 1] == ["**"]:
            last, back, at = at, place, at + 1
        elif at < len(parts) and fnmatch.fnmatchcase(path[place], parts[at]):
            at, place = at + 1, place + 1
        elif last >= 0:
            back += 1
            at, place = last + 1, back
        else:
            return False
    return all(part == "**" for part in parts[at:])


def without_owner(repo: Repo, names: list[str]) -> list[str]:
    """The files that no line of CODEOWNERS gives an owner; the last line that matches counts."""
    lines = [
        line.split("#")[0].split() for line in repo.read(repo.codeowners).splitlines()
    ]
    rules = [line for line in reversed(lines) if line]
    return [
        name
        for name in names
        if not next((line[1:] for line in rules if is_owned(name, line[0])), [])
    ]


@check("SEC-15")
def check_sec_15(repo: Repo) -> Outcome:
    names = [name for name in repo.files if STEERS.search(name)]
    if not names:
        return skipped("no file steers an agent")
    problems = [
        f"{name}:{number} hides U+{ord(found[0][0]):04X}"
        for name in names
        if name in repo.text_files
        for number, line in enumerate(repo.read(name).splitlines(), start=1)
        if (found := HIDDEN.search(FLAG.sub("", line)))
    ]
    alone = without_owner(repo, names)
    if not repo.codeowners:
        problems.append("no CODEOWNERS gives them an owner")
    elif alone:
        problems.append(f"no owner in CODEOWNERS: {listing(alone)}")
    return verdict(problems, f"{len(names)} file(s)")


# ---- GitHub settings


@check("GH-01")
def check_gh_01(repo: Repo) -> Outcome:
    data = repo.described
    problems: list[str] = []
    description = said(data, "description")
    if not description:
        problems.append("no description")
    elif len(description) > MAX_DESCRIPTION:
        problems.append("the description is longer than a sentence")
    topics = as_list(data.get("topics"))
    if not MIN_TOPICS <= len(topics) <= MAX_TOPICS:
        problems.append(f"{len(topics)} topics, {MIN_TOPICS} to {MAX_TOPICS} expected")
    homepage = said(data, "homepage")
    return verdict(
        problems,
        f"homepage: {homepage}"
        if homepage
        else "no homepage: set one if documentation is published",
    )


@check("GH-02")
def check_gh_02(repo: Repo) -> Outcome:
    data = repo.described
    features = [
        name
        for name, key in (
            ("wiki", "has_wiki"),
            ("projects", "has_projects"),
            ("discussions", "has_discussions"),
        )
        if data.get(key)
    ]
    if not features:
        return passed("wiki, projects and discussions are off")
    return manual(f"on: {', '.join(features)}; keep only what the project uses")


@check("GH-03")
def check_gh_03(repo: Repo) -> Outcome:
    """Merge commits or squashes, no rebase, branches deleted, branches can be updated."""
    data = repo.described
    if "allow_merge_commit" not in data:
        return manual("GitHub does not show the merge methods to this account")
    problems: list[str] = []
    if not (data.get("allow_merge_commit") or data.get("allow_squash_merge")):
        problems.append("neither merge commits nor squashes are allowed")
    if repo.profile == "strict" and not (
        data.get("allow_merge_commit") and data.get("allow_squash_merge")
    ):
        problems.append("the strict profile allows both merge commits and squashes")
    expected: dict[str, bool] = {
        "allow_rebase_merge": False,
        "delete_branch_on_merge": True,
        "allow_update_branch": True,
    }
    problems.extend(
        f"{key} is not {text_of(value)}"
        for key, value in expected.items()
        if data.get(key) is not value
    )
    return verdict(problems)


def main_ruleset_problems(repo: Repo, data: Data) -> list[str]:
    """What main.json lacks (GH-04)."""
    problems: list[str] = []
    include = texts(dig(data, "conditions", "ref_name", "include"))
    if data.get("target") != "branch" or not {
        "~DEFAULT_BRANCH",
        f"refs/heads/{repo.branch}",
    } & set(include):
        problems.append("main.json does not target the default branch")
    if data.get("enforcement") != "active":
        problems.append("main.json is not active")
    rules = rules_of(data.get("rules"))
    needed = [
        "deletion",
        "non_fast_forward",
        "pull_request",
        "required_status_checks",
    ]
    needed += ["required_signatures"] if repo.profile == "strict" else []
    problems.extend(
        f"main.json lacks the rule {kind}" for kind in needed if kind not in rules
    )
    checks = dicts(
        rules.get("required_status_checks", {}).get("required_status_checks")
    )
    if rules.get("required_status_checks") and not any(
        item.get("context") == "CI" and item.get("integration_id") == ACTIONS_APP
        for item in checks
    ):
        problems.append(
            f"main.json does not require the check CI from GitHub Actions ({ACTIONS_APP})"
        )
    if "rebase" in texts(rules.get("pull_request", {}).get("allowed_merge_methods")):
        problems.append("main.json allows rebase merges")
    actors = dicts(data.get("bypass_actors"))
    if any(
        actor.get("actor_id") != ADMIN_ROLE
        or actor.get("actor_type") != "RepositoryRole"
        or actor.get("bypass_mode") != "pull_request"
        for actor in actors
    ):
        problems.append(
            "main.json lets someone bypass it beyond the admin role in pull_request mode"
        )
    return problems


def live_ruleset_problems(repo: Repo, name: str, data: Data) -> list[str] | None:
    """Where the ruleset on GitHub departs from its file; None when GitHub did not answer."""
    status, listed = repo.api("rulesets?per_page=100")
    if status != OK:
        return None
    match: Data | None = next(
        (
            as_dict(item)
            for item in as_list(listed)
            if as_dict(item).get("name") == data.get("name")
        ),
        None,
    )
    if match is None:
        return [f"{name} is not on GitHub: make rulesets"]
    status, live = repo.api(f"rulesets/{match.get('id')}")
    if status != OK:
        return None
    held = as_dict(live)
    keys = ["target", "enforcement", "conditions", "rules"]
    # who may bypass it is left out for an account that may not change the ruleset
    keys += ["bypass_actors"] if "bypass_actors" in held else []
    return [
        f"{name} differs from GitHub in {key}: make rulesets"
        for key in keys
        if differs(data.get(key), held.get(key))
    ]


def ruleset_outcome(repo: Repo, name: str, problems: list[str]) -> Outcome:
    """The problems of a ruleset file, and of its copy on GitHub."""
    data = repo.read_json(name)
    if not data:
        return failed(f"no {name}")
    if repo.github is None:
        return verdict(problems, "the file; GitHub not read (--github)")
    live = live_ruleset_problems(repo, name, data)
    if live is None:
        return verdict(problems, "the file; GitHub did not list the rulesets")
    return verdict(problems + live)


# the rules that guard a branch, and what happens without each
GUARDS: dict[str, str] = {
    "deletion": "a deletion",
    "non_fast_forward": "a force push",
    "pull_request": "a change without a pull request",
}


def guard_outcome(repo: Repo, missing: str) -> Outcome:
    """GH-04 without its file: whether GitHub itself guards the default branch."""
    branch = repo.branch
    rules = rules_of(repo.ask(f"rules/branches/{branch}"))
    lacking = [kind for kind in GUARDS if kind not in rules]
    # a branch may have the older kind of protection, which has its own address
    if lacking and dig(repo.ask(f"branches/{branch}"), "protection", "enabled") is True:
        held = older_protection(repo)
        forbidden = {
            "deletion": dig(held, "allow_deletions", "enabled") is False,
            "non_fast_forward": dig(held, "allow_force_pushes", "enabled") is False,
            "pull_request": "required_pull_request_reviews" in held,
        }
        lacking = [kind for kind in lacking if not forbidden[kind]]
    problems = naming(
        f"GitHub does not stop on {branch}:", [GUARDS[kind] for kind in lacking]
    )
    return verdict(problems, f"GitHub protects {branch}; {missing}")


@check("GH-04")
def check_gh_04(repo: Repo) -> Outcome:
    """GitHub guards the default branch; in strict, and where the file exists, as main.json says."""
    name = ".github/rulesets/main.json"
    if only_on_github(repo, name, "protects the branch"):
        return guard_outcome(repo, f"no {name}")
    return ruleset_outcome(
        repo, name, main_ruleset_problems(repo, repo.read_json(name))
    )


@check("GH-05", "makes_releases")
def check_gh_05(repo: Repo) -> Outcome:
    if only_on_github(repo, TAGS_FILE, "protects the release tags"):
        return tag_guard_outcome(repo, f"no {TAGS_FILE}")
    return ruleset_outcome(repo, TAGS_FILE, tag_ruleset_problems(repo))


@check("GH-06")
def check_gh_06(repo: Repo) -> Outcome:
    data = repo.described
    analysis = as_dict(data.get("security_and_analysis"))
    if not analysis:
        return manual(
            "GitHub does not show security_and_analysis: an admin token, or GitHub Advanced Security for a private repository"
        )
    off = [
        key
        for key in ("secret_scanning", "secret_scanning_push_protection")
        if dig(analysis, key, "status") != "enabled"
    ]
    return verdict(naming("off:", off))


@check("GH-07")
def check_gh_07(repo: Repo) -> Outcome:
    problems: list[str] = []
    path = "vulnerability-alerts"
    status, data = repo.online.get(path)
    if repo.is_off(status, what="the settings of Dependabot"):
        problems.append("Dependabot alerts are off")
    elif status != NO_CONTENT:
        answered(path, status, data)
    path = "automated-security-fixes"
    status, data = repo.online.get(path)
    if (
        repo.is_off(status, what="the settings of Dependabot")
        or as_dict(answered(path, status, data)).get("enabled") is not True
    ):
        problems.append("Dependabot security updates are off")
    return verdict(problems)


def enabled_setting(
    repo: Repo, suffix: str, key: str, expected: object, what: str
) -> Outcome:
    """A setting of GitHub read from one endpoint."""
    value = dig(repo.ask(suffix), key)
    return (
        passed(what)
        if value == expected
        else failed(f"{what}: {key} is {text_of(value) or 'unset'}")
    )


@check("GH-08")
def check_gh_08(repo: Repo) -> Outcome:
    only_public(repo)
    return enabled_setting(
        repo,
        "private-vulnerability-reporting",
        "enabled",
        expected=True,
        what="private vulnerability reporting",
    )


@check("GH-09")
def check_gh_09(repo: Repo) -> Outcome:
    """CodeQL default setup analyses every language of the project and the workflows."""
    path = "code-scanning/default-setup"
    status, data = repo.online.get(path)
    if status in {FORBIDDEN, NOT_FOUND} and repo.public is False:
        return skipped("a private repository without GitHub Code Security")
    setup = as_dict(answered(path, status, data))
    if setup.get("state") != "configured":
        return failed("the default setup is not configured")
    languages = texts(setup.get("languages"))
    wanted = {
        "actions": repo.workflow_files,
        "javascript-typescript": repo.node,
        "python": repo.python,
    }
    missing = [name for name, used in wanted.items() if used and name not in languages]
    return verdict(
        naming("it does not analyse", missing),
        f"{', '.join(sorted(set(languages)))}, {said(setup, 'query_suite')}",
    )


@check("GH-10")
def check_gh_10(repo: Repo) -> Outcome:
    settings = as_dict(repo.ask("actions/permissions/workflow"))
    problems: list[str] = []
    if settings.get("default_workflow_permissions") != "read":
        problems.append("the default token can write")
    if settings.get("can_approve_pull_request_reviews") is not False:
        problems.append("workflows can approve pull requests")
    return verdict(problems)


@check("GH-11", "workflow_files")
def check_gh_11(repo: Repo) -> Outcome:
    return enabled_setting(
        repo,
        "actions/permissions",
        "sha_pinning_required",
        expected=True,
        what="actions pinned to a commit",
    )


@check("GH-12")
def check_gh_12(repo: Repo) -> Outcome:
    only_public(repo)
    return enabled_setting(
        repo,
        "actions/permissions/fork-pr-contributor-approval",
        "approval_policy",
        expected="all_external_contributors",
        what="approval for outside contributors",
    )


@check("GH-13")
def check_gh_13(repo: Repo) -> Outcome:
    status, data = repo.online.get("actions/policies")
    if repo.is_off(status, what="the policies of Actions") or status != OK:
        return manual(
            "no policy readable at actions/policies: Settings > Actions > Policies"
        )
    used = {
        event for name in repo.workflow_files for event in triggers(repo.yaml(name))
    }
    wanted = ", ".join(sorted(used))
    for item in dicts(as_dict(data).get("policies")):
        if item.get("enforcement") != "active":
            continue
        # the list names the policies; each one holds its rules, and the paths it is for
        policy = as_dict(repo.online.get(f"actions/policies/{said(item, 'id')}")[1])
        paths = as_dict(dig(policy, "conditions", "workflow_path"))
        if texts(paths.get("include")) not in ([], ["~ALL"]) or paths.get("exclude"):
            continue
        for rule in dicts(policy.get("rules")):
            if rule.get("type") == "restrict_action_events":
                allowed = set(texts(dig(rule, "parameters", "allowed_events")))
                names = ", ".join(sorted(allowed))
                problem = f"the policy allows {names}; the workflows use {wanted}"
                return verdict([] if allowed == used else [problem])
    return failed(f"no active policy restricts the events to {wanted}")


@check("GH-14", "makes_releases")
def check_gh_14(repo: Repo) -> Outcome:
    return enabled_setting(
        repo, "immutable-releases", "enabled", expected=True, what="immutable releases"
    )


@check("GH-15")
def check_gh_15(repo: Repo) -> Outcome:
    only_public(repo)
    data = repo.ask("community/profile")
    health = dig(data, "health_percentage")
    missing = [
        key for key, value in as_dict(dig(data, "files")).items() if value is None
    ]
    if health == FULL_HEALTH:
        return passed("100%")
    return failed(
        f"{text_of(health)}%; missing: {', '.join(missing) or 'the description'}"
    )


@check("GH-16")
def check_gh_16(repo: Repo) -> Outcome:
    only_public(repo)
    owner, _, name = repo.online.name.partition("/")
    query = "query($o:String!,$n:String!){repository(owner:$o,name:$n){usesCustomOpenGraphImage}}"
    answer = repo.online.run(
        "api", "graphql", "-f", f"query={query}", "-f", f"o={owner}", "-f", f"n={name}"
    )
    data = answered("graphql", *answer)
    if dig(data, "data", "repository", "usesCustomOpenGraphImage") is True:
        return passed()
    return failed(
        "no social preview: upload one in Settings > General > Social preview (by hand)"
    )


@check("GH-17")
def check_gh_17(repo: Repo) -> Outcome:
    wanted = {
        text_of(label)
        for name in repo.issue_forms
        for label in as_list(repo.yaml(name).get("labels"))
    }
    if not wanted:
        return skipped("the forms set no label")
    if repo.github is None:
        return manual(
            f"the labels {', '.join(sorted(wanted))} must exist on GitHub (--github)"
        )
    labels = dicts(repo.ask("labels?per_page=100"))
    existing = {said(label, "name") for label in labels}
    missing = sorted(wanted - existing)
    return verdict(naming("missing labels:", missing))


SETTING_KEYS: dict[str, str] = {
    "merge methods (GH-03)": "allow_rebase_merge",
    "the update button of pull requests (GH-03)": "allow_update_branch",
    "secret scanning (GH-06)": "secret_scanning",
    "Dependabot alerts (GH-07)": "vulnerability-alerts",
    "security updates (GH-07)": "automated-security-fixes",
    "private reporting (GH-08)": "private-vulnerability-reporting",
    "code scanning (GH-09)": "code-scanning/default-setup",
    "the token of workflows (GH-10)": "actions/permissions/workflow",
    "pinned actions (GH-11)": "sha_pinning_required",
    "approval of outside contributors (GH-12)": "fork-pr-contributor-approval",
}


@check("GH-18")
def check_gh_18(repo: Repo) -> Outcome:
    if "github-settings" not in repo.makefile.targets:
        return failed("no target github-settings")
    text = "\n".join(
        line.partition(" #")[0]
        for line in repo.read(
            repo.has("Makefile", "makefile", "GNUmakefile")
        ).splitlines()
        if not line.lstrip("\t @-").startswith("#")
    )
    missing = [what for what, key in SETTING_KEYS.items() if key not in text]
    problems = naming("make github-settings does not set", missing)
    if not re.search(
        r"security settings",
        repo.read(repo.document("CONTRIBUTING.md")),
        flags=re.IGNORECASE,
    ):
        problems.append("CONTRIBUTING.md has no table of the security settings")
    return verdict(problems)


NEWCOMER_LABELS = ("good first issue", "help wanted")
COMMUNITY_DEFAULTS = words("CONTRIBUTING.md SECURITY.md SUPPORT.md CODE_OF_CONDUCT.md")


@check("GH-19")
def check_gh_19(repo: Repo) -> Outcome:
    labels = dicts(repo.ask("labels?per_page=100"))
    names = {said(label, "name") for label in labels}
    problems: list[str] = []
    bare = sorted(
        said(label, "name")
        for label in labels
        if not said(label, "description").strip()
    )
    if bare:
        problems.append(f"labels without a description: {listing(bare)}")
    missing = [name for name in NEWCOMER_LABELS if name not in names]
    if missing:
        problems.append(f"missing labels: {', '.join(missing)}")
    return verdict(problems, f"{len(labels)} labels")


@check("GH-20")
def check_gh_20(repo: Repo) -> Outcome:
    only_public(repo)
    owner = repo.online.owner
    path = f"repos/{owner}/.github"
    status, data = repo.online.run("api", "--method", "GET", path)
    if status == NOT_FOUND and repo.described:
        return failed(f"no repository {owner}/.github with the defaults of the owner")
    if dig(answered(path, status, data), "private") is not False:
        return failed(
            f"{owner}/.github is private: GitHub lends the files of a public one only"
        )
    path += "/contents"
    held = dicts(answered(path, *repo.online.run("api", "--method", "GET", path)))
    names = {said(item, "name").upper() for item in held}
    found = [name for name in COMMUNITY_DEFAULTS if name.upper() in names]
    if found or ".GITHUB" in names:
        return passed(", ".join(found) or ".github/")
    return failed(f"{owner}/.github holds no community file at its root")


@check("GH-21")
def check_gh_21(repo: Repo) -> Outcome:
    only_public(repo)
    data = repo.described
    if (
        data.get("has_pull_requests") is False
        or data.get("pull_request_creation_policy") == "collaborators_only"
    ):
        return passed("only collaborators open pull requests")
    cap = as_dict(repo.ask("interaction-limits/pulls/creation-cap"))
    if cap.get("enabled") is not True:
        return failed("a person without write access may open any number")
    return passed(f"{said(cap, 'max_open_pull_requests')} at most")


# ==== the report


@dataclass(frozen=True)
class Result:
    """The status of one rule."""

    rule: Rule
    status: str
    detail: str


def skip_reasons(values: list[str]) -> dict[str, str]:
    """The rules of --skip in lower case, with the reason of `GH-13: a reason, with commas`."""
    found: dict[str, str] = {}
    for value in values:
        names, _, reason = value.partition(":")
        for name in names.split(","):
            if name.strip():
                found[name.strip().lower()] = reason.strip()
    return found


def selected(rule: Rule, only: list[str], profile: str) -> bool:
    """Whether a rule is in the report with these options."""
    if PROFILES.index(rule.profile) > PROFILES.index(profile):
        return False
    return not only or bool(rule.keys & set(only))


LEFT_OUT = "left out"


# ---- .kanon.toml

CONFIG = ".kanon.toml"
BASELINE_NOTE = """\
# The findings accepted for now, and how many problems each rule had. One of them fails again
# when it finds more. Written by --write-baseline.
"""
BASELINE_HEAD = re.compile(r"\s*\[\s*baseline\s*\]")
BASELINE_ROW = re.compile(r"""(\s*["']?([\w-]+)["']?\s*=\s*)\d+""")


@dataclass(frozen=True)
class Config:
    """What .kanon.toml says about how to audit its repository."""

    profile: str | None = None
    exclude: tuple[str, ...] = ()
    skip: dict[str, str] = field(default_factory=dict)
    baseline: dict[str, int] = field(default_factory=dict)


def read_config(text: str) -> Config:
    """The settings of .kanon.toml. ValueError names everything that is wrong in it."""
    data = parse_toml(text)
    errors = [
        f"unknown key {key}: it holds profile, exclude, skip and baseline"
        for key in sorted(set(data) - {"profile", "exclude", "skip", "baseline"})
    ]
    profile: object = data.get("profile")
    if profile is not None and profile not in PROFILES:
        errors.append(f"profile is one of {', '.join(PROFILES)}, not {profile!r}")
    exclude: object = data.get("exclude", [])
    globs = [item for item in as_list(exclude) if isinstance(item, str)]
    if not isinstance(exclude, list) or len(globs) != len(exclude):
        errors.append('exclude is a list of globs: ["docs/*"]')
    ids = {rule.rule_id for rule in RULES}
    for name in ("skip", "baseline"):
        if not isinstance(data.get(name, {}), dict):
            errors.append(f"{name} is a table: [{name}]")
        errors += [
            f"unknown rule {key} in [{name}]"
            for key in as_dict(data.get(name))
            if key not in ids
        ]
    skip = as_dict(data.get("skip"))
    errors += [
        f'{key} in [skip] needs its reason: {key} = "why"'
        for key, reason in skip.items()
        if not isinstance(reason, str) or not reason.strip()
    ]
    baseline: dict[str, int] = {}
    for key, number in as_dict(data.get("baseline")).items():
        if isinstance(number, int) and not isinstance(number, bool) and number > 0:
            baseline[key] = number
        else:
            errors.append(f"{key} in [baseline] is a number of problems, 1 or more")
    if errors:
        raise ValueError("; ".join(errors))
    return Config(
        profile=str(profile) if profile else None,
        exclude=tuple(globs),
        skip={key.lower(): str(reason).strip() for key, reason in skip.items()},
        baseline=baseline,
    )


def problems_in(detail: str) -> int:
    """How many problems the detail of a failure names, those of "and 4 more" included."""
    return sum(
        int(more[1]) if (more := re.match(r"and (\d+) more\b", part)) else weight(part)
        for part in detail.split("; ")
    )


def with_baseline(results: list[Result], baseline: dict[str, int]) -> list[Result]:
    """The results, where a failure the baseline accepts is known and no longer fails."""
    found: list[Result] = []
    for result in results:
        accepted = baseline.get(result.rule.rule_id, 0)
        if result.status != FAIL or not accepted:
            found.append(result)
        elif problems_in(result.detail) <= accepted:
            found.append(replace(result, status=KNOWN))
        else:
            detail = f"more than the {accepted} of the baseline: {result.detail}"
            found.append(replace(result, detail=detail))
    return found


def new_baseline(results: list[Result], old: dict[str, int]) -> dict[str, int]:
    """The failures of this run; a rule it did not judge keeps what the baseline says."""
    judged = {result.rule.rule_id for result in results if result.status != MANUAL}
    counted = {
        result.rule.rule_id: problems_in(result.detail)
        for result in results
        if result.status == FAIL
    }
    return {
        rule.rule_id: counted.get(rule.rule_id, old.get(rule.rule_id, 0))
        for rule in RULES
        if rule.rule_id in counted
        or (rule.rule_id in old and rule.rule_id not in judged)
    }


def in_baseline(text: str, baseline: dict[str, int]) -> str:
    """A .kanon.toml with these numbers in its table [baseline]; every other line stays as it is."""
    end = "\r\n" if "\r\n" in text else "\n"
    missing: dict[str, int] = dict(baseline)
    lines: list[str] = []
    inside = False
    after = 0  # the line where new rows go: below the last one of the table
    for line in text.splitlines(keepends=True):
        row = BASELINE_ROW.match(line) if inside else None
        ours = bool(row) or (inside and line.strip() in BASELINE_NOTE.splitlines())
        if line.lstrip().startswith("["):
            ours = inside = bool(BASELINE_HEAD.match(line))
        if ours and (not baseline or (row and row[2] not in baseline)):
            continue
        lines.append(
            f"{row[1]}{missing.pop(row[2], 0)}{line[row.end() :]}" if row else line
        )
        after = len(lines) if ours else after
    if not baseline:
        return "".join(lines).rstrip() + end
    rows = [f"{key} = {number}" for key, number in missing.items()]
    if not after:
        after = len(lines)
        rows = ["", "[baseline]", *BASELINE_NOTE.splitlines(), *rows]
    if rows and not lines[after - 1].endswith("\n"):
        lines[after - 1] += end
    return "".join(lines[:after] + [row + end for row in rows] + lines[after:])


def write_baseline(root: Path, profile: str, baseline: dict[str, int]) -> None:
    """Write the table [baseline] of .kanon.toml, and leave every other byte of it as it is."""
    path = root / CONFIG
    if path.is_symlink():
        raise ValueError("it is a symbolic link, and is not written")
    text = (
        path.read_bytes().decode("utf-8")
        if path.is_file()
        else f'# How repo-kanon audits this repository.\nprofile = "{profile}"\n'
    )
    before = read_config(text)
    if path.is_file() and before.baseline == baseline:
        return
    # the reader for Python 3.9 takes more than TOML allows: write no file that others refuse
    tables = sum(bool(BASELINE_HEAD.match(line)) for line in text.splitlines())
    if tables != ("baseline" in parse_toml(text)) or re.search("\"{3}|'{3}", text):
        raise ValueError(
            "it needs one plain table [baseline] and no text over several lines "
            "(three quotes): change that, and run again"
        )
    text = in_baseline(text, baseline)
    if read_config(text) != replace(before, baseline=baseline):
        raise ValueError(
            "its [baseline] is not a plain table: remove it, and run again"
        )
    path.write_bytes(text.encode("utf-8"))


def run_checks(
    repo: Repo, rules: list[Rule], left_out: dict[str, str] | None = None
) -> list[Result]:
    """Every selected rule, checked; one that is left out stays in the report, and says why."""
    results: list[Result] = []
    for rule in rules:
        function: CheckFn | None = CHECKS.get(rule.rule_id)
        reason = (left_out or {}).get(rule.rule_id.lower())
        if reason is not None:
            status, detail = skipped(f"{LEFT_OUT}: {reason or 'no reason given'}")
        elif function is None:
            status, detail = manual(
                MANUAL_NOTES.get(
                    rule.rule_id, f"not checked by the script: see {rule.section}.md"
                )
            )
        else:
            try:
                status, detail = function(repo)
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                RecursionError,
                subprocess.SubprocessError,
            ) as error:
                status, detail = manual(f"the check could not run: {error!r}")
        results.append(
            Result(rule=rule.under(repo.profile), status=status, detail=detail)
        )
    return results


def counts(results: list[Result]) -> dict[str, int]:
    """How many rules have each status."""
    return {
        status: sum(result.status == status for result in results)
        for status in (FAIL, KNOWN, PASS, MANUAL, SKIP)
    }


def plain(text: str, limit: int = LONGEST_LINE) -> str:
    """Text of the repository as one line, so that it cannot start a line of its own."""
    line = re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", text)
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def err(text: str) -> None:
    """A line of the errors: what a file says cannot start a line of its own there."""
    sys.stderr.write(plain(text) + "\n")


def cell(text: str) -> str:
    """Text that fits in a cell of a Markdown table."""
    return plain(text).replace("|", "\\|")


def beyond(profile: str) -> str:
    """What the larger profiles add: "65 rules of core and 27 of strict"."""
    larger: tuple[str, ...] = PROFILES[PROFILES.index(profile) + 1 :]
    counted = [
        f"{sum(rule.profile == name for rule in RULES)} rules of {name}"
        for name in larger
    ]
    return " and ".join(counted)


def starter_fits(repo: Repo) -> str:
    """Why the profile starter would do for this project, or nothing."""
    if len(repo.files) <= SMALL_PROJECT:
        return f"This project has {len(repo.files)} file(s)"
    if repo.is_shallow:
        return ""  # a part of the history does not say who works here
    authors = [
        line.casefold().split("\t")
        for line in repo.out(
            "log", "--since=1.year", "--format=%aN%x09%aE"
        ).splitlines()
        if "[bot]" not in line
    ]
    # one person may commit under two names, or from two addresses
    alone = any(len(set(column)) == 1 for column in zip(*authors))
    return "One person commits to this project" if alone else ""


# how many failures the top of the report explains
FIRST = 5
# what a stranger can abuse today, the most direct way first; the other rules follow by level
EXPOSED = words("LAY-06 CI-10 CI-15 CI-09 SEC-09 SEC-06 CI-02 CI-12 SEC-01 GH-10")
SENTENCE = re.compile(r"(?<=[.)]) (?=[A-Z`])")
RULES_URL = "https://github.com/DmytroPalahin/repo-kanon/blob/v{version}/skills/repo-kanon/references"


def by_weight(result: Result) -> tuple[int, int]:
    """The order in which failures are worth fixing."""
    name = result.rule.rule_id
    return (
        LEVELS.index(result.rule.level),
        EXPOSED.index(name) if name in EXPOSED else len(EXPOSED),
    )


def reference(section: str) -> str:
    """The texts of a section, or nothing beside a copy of this script in a project."""
    skill = Path(__file__).resolve().parent.parent
    name = f"references/{section}.md"
    if skill.is_file():  # the one file of a release is an archive, with the texts in it
        with zipfile.ZipFile(skill) as archive:
            return archive.read(name).decode("utf-8")
    if (skill / "SKILL.md").is_file() and (skill / name).is_file():
        return (skill / name).read_text(encoding="utf-8")
    return ""


def explained(rule: Rule, sentences: int = 2) -> list[str]:
    """Why a rule exists and how to follow it; a copy of this script in a project gives a link."""
    text = reference(rule.section)
    if text:
        _, _, block = text.partition(f"\n## {rule.rule_id} ")
        parts = re.findall(
            r"^- \*\*((?:Why|Fix):)\*\* (.+)$",
            block.partition("\n## ")[0],
            re.MULTILINE,
        )
        # a few sentences are enough to start; the reference has the rest
        return [
            f"{name} {' '.join(re.split(SENTENCE, words)[:sentences])}"
            for name, words in parts
        ]
    anchor = slugify(f"{rule.rule_id} · {rule.title}")
    url = RULES_URL.format(version=VERSION)
    return [f"Why, and how to fix it: {url}/{rule.section}.md#{anchor}"]


def worst_first(results: list[Result]) -> list[Result]:
    """The failures, in the order in which they are worth fixing."""
    return sorted(
        (result for result in results if result.status == FAIL), key=by_weight
    )


def first_screen(results: list[Result]) -> list[str]:
    """What to do first, each with its reason and its fix, then the ids of the rest."""
    failures = worst_first(results)
    if not failures:
        return []
    lines = ["", "## Do first", ""]
    for number, result in enumerate(failures[:FIRST], start=1):
        rule: Rule = result.rule
        lines.append(f"{number}. **{rule.rule_id}** ({rule.level}) {rule.title}")
        found = [f"Found: {plain(result.detail, 240)}", *explained(rule)]
        lines += [f"   - {line}" for line in found]
    rest = [
        f"{level}: {', '.join(ids)}"
        for level in LEVELS
        if (
            ids := [
                result.rule.rule_id
                for result in failures[FIRST:]
                if result.rule.level == level
            ]
        )
    ]
    if rest:
        lines += ["", f"Then {len(failures) - FIRST} more. {'. '.join(rest)}."]
    return lines


def must_line(results: list[Result]) -> list[str]:
    """How many of the must rules pass, among those the script can judge."""
    musts = [result.status for result in results if result.rule.level == "must"]
    judged = sum(status in {PASS, FAIL, KNOWN} for status in musts)
    if not judged:
        return []
    words = [f"**{musts.count(PASS)} of {judged} must rules pass**"]
    if musts.count(KNOWN):
        words.append(f"{musts.count(KNOWN)} known, in the baseline")
    if musts.count(MANUAL):
        words.append(f"{musts.count(MANUAL)} more for a person to check")
    return ["", ", ".join(words) + "."]


# level 1 of the OSPS Baseline: each requirement, then the rules that answer it
# (references/osps-baseline.md says what is left to a person)
OSPS_VERSION = "2026.08.28"
OSPS_LEVEL_1 = """
AC-01.01; AC-02.01; AC-03.01 GH-04; AC-03.02 GH-04; BR-01.01 CI-09; BR-01.03 CI-10 CI-15;
BR-03.01; BR-03.02; BR-07.01 GH-06; DO-01.01; DO-02.01; GV-02.01; GV-03.01 DOC-03; LE-02.01;
LE-02.02; LE-03.01 DOC-02; LE-03.02 DOC-02; QA-01.01; QA-01.02; QA-02.01 LAY-05; QA-04.01;
QA-05.01; QA-05.02; VM-02.01 DOC-04
"""


def osps_level_1(repo: Repo, results: list[Result]) -> dict[str, list[str]]:
    """The requirements by what the rules say of them; nothing when a rule did not run."""
    status = {result.rule.rule_id: result.status for result in results}
    found: dict[str, list[str]] = {"met": [], "failing": [], "person": []}
    for item in OSPS_LEVEL_1.split(";"):
        name, *rules = item.split()
        if not set(rules) <= set(status):
            return {}
        # a file with the ruleset proves nothing before GitHub answers
        rules = [rule for rule in rules if repo.github or rule[:3] != "GH-"]
        seen = {status[rule] for rule in rules} - {SKIP}
        key = "met" if seen == {PASS} else "person"
        found["failing" if seen & {FAIL, KNOWN} else key].append(name)
    return found


def osps_line(repo: Repo, results: list[Result]) -> list[str]:
    """How far the rules take a project towards level 1, with no word on compliance."""
    met, failing, person = map(len, osps_level_1(repo, results).values() or [[]] * 3)
    line = (
        f"OSPS Baseline {OSPS_VERSION}, level 1: of {met + failing + person} requirements, "
        f"{met} met by rules that pass, {failing} behind a rule that fails, {person} for a "
        "person to read. This is no proof of compliance."
    )
    return ["", line] if person else []


def packages_line(repo: Repo) -> list[str]:
    """The packages of a monorepo: a person sees whether the audit found the right ones."""
    if len(repo.packages) <= 1:
        return []
    declared = sorted(
        {package.workspace for package in repo.packages if package.workspace}
    )
    built = [
        f"`{plain(package.path, 120)}`" for package in repo.packages if package.builds
    ]
    line = f"Packages: {len(repo.packages)}"
    if declared:
        line += f" (the workspace of {' and '.join(f'`{name}`' for name in declared)})"
    more = len(built) - MAX_LISTED
    shown = ", ".join(built[:MAX_LISTED]) + (f" and {more} more" if more > 0 else "")
    line += f". Built to install: {shown}." if built else ". None is built to install."
    if repo.unread_manifests:
        line += f" Manifests not read: {repo.unread_manifests}."
    return ["", line]


def source_of(repo: Repo) -> str:
    """Which repository on GitHub was read, and with which rights."""
    if repo.github is None:
        return "GitHub not read (add --github)"
    source = f"GitHub `{repo.github.name}`"
    if repo.gh_repo is None:
        return f"{source} not read"
    if repo.visiting:
        return f"{source} as a visitor: it shows some settings to an admin only"
    return source


def markdown_report(repo: Repo, results: list[Result], hint: str = "") -> str:
    """The report for a person or an agent to read: what matters first, then every rule."""
    totals = counts(results)
    lines = [
        f"# repo-kanon audit of `{repo.root.name}`",
        *must_line(results),
        "",
        f"Profile **{repo.profile}**, {source_of(repo)}, audit {VERSION}.",
        "",
        " · ".join(
            f"{MARKS[status]} {count}"
            for status, count in totals.items()
            if count or status != KNOWN
        ),
        *packages_line(repo),
    ]
    if repo.unreadable:
        lines += ["", "## Files the audit could not read", ""]
        lines += [
            f"- `{plain(name)}` is {plain(why)}"
            for name, why in sorted(repo.unreadable.items())
        ]
        lines += [
            "",
            "Fix them first: every rule that reads them reports what it cannot see.",
        ]
    lines += first_screen(results)
    if beyond(repo.profile):
        lines += ["", f"Not checked: {beyond(repo.profile)} (--profile)."]
    lines += osps_line(repo, results)
    if hint:
        starter = sum(rule.profile == "starter" for rule in RULES)
        lines += [
            "",
            f"{hint}: `--profile starter` holds the {starter} rules to begin with.",
        ]
    left_out = [
        result.rule.rule_id for result in results if result.detail.startswith(LEFT_OUT)
    ]
    if left_out:
        lines += ["", f"Left out: {', '.join(left_out)}."]
    if repo.hidden:
        globs = plain(", ".join(repo.exclude), 240)
        lines += ["", f"Files not read: {repo.hidden}, left out by {globs}."]
    solved = [
        result.rule.rule_id
        for result in results
        if result.status == PASS and result.rule.rule_id in repo.baseline
    ]
    if solved and not repo.since:
        lines += [
            "",
            f"In the baseline, but solved: {', '.join(solved)} (--write-baseline drops them).",
        ]
    lines += ["", f"What each rule says, and why: {PAGES} (CI-09 is at rules/CI-09/)."]
    for prefix, (section, title) in SECTIONS.items():
        rows = [result for result in results if result.rule.prefix == prefix]
        if not rows:
            continue
        lines += [
            "",
            f"## {title} (references/{section}.md)",
            "",
            "| Rule | Level | Status | Detail |",
            "| --- | --- | --- | --- |",
        ]
        lines += [
            f"| {result.rule.rule_id} {cell(result.rule.title)} | {result.rule.level} | {MARKS[result.status]} | {cell(result.detail)} |"
            for result in rows
        ]
    return "\n".join(lines) + "\n"


# the widest line of the report in a terminal, and how many rules it still names one by one
WIDEST, FEW = 100, 20
BOLD, DIM, RED, GREEN = "1", "2", "31", "32"
STATUS_WORDS = {
    FAIL: "fail",
    KNOWN: "known, in the baseline",
    PASS: "pass",
    MANUAL: "for a person",
    SKIP: "do not apply",
}


def takes_colour() -> bool:
    """Whether this terminal shows colours, and nobody asked for none (no-color.org)."""
    return (
        not os.environ.get("NO_COLOR")
        and os.environ.get("TERM") != "dumb"
        and (os.name != "nt" or "WT_SESSION" in os.environ)
    )


def paint(text: str, *codes: str) -> str:
    """Text in the colours of these codes of ANSI; as it is without one."""
    return f"\033[{';'.join(codes)}m{text}\033[0m" if any(codes) else text


def wrapped(text: str, width: int, first: str = "", indent: str = "") -> list[str]:
    """Text of the repository in rows for a terminal, with nothing that could steer it."""
    return textwrap.wrap(
        plain(text),
        width,
        initial_indent=first,
        subsequent_indent=indent,
        break_on_hyphens=False,
        max_lines=2 if first else None,
        placeholder=" …",
    )


def the_rest(failures: list[Result]) -> str:
    """The failures that are not explained: how many by level and section, a must by its name."""
    musts = [item.rule.rule_id for item in failures if item.rule.level == "must"]
    by_level = Counter(item.rule.level for item in failures)
    by_section = Counter(item.rule.section for item in failures)
    levels = [f"{by_level[level]} {level}" for level in LEVELS if by_level[level]]
    if musts:
        levels[0] += f" ({', '.join(musts)})"
    sections = ", ".join(f"{name} {n}" for name, n in by_section.most_common())
    return f"Then {len(failures)} more: {', '.join(levels)}. By section: {sections}."


def terminal_report(
    repo: Repo, results: list[Result], hint: str = "", *, colour: bool = False
) -> str:
    """The report for a person at a terminal: one screen, and where the rest is."""
    width = max(40, min(shutil.get_terminal_size().columns, WIDEST))
    bold, dim, red, green = (code if colour else "" for code in (BOLD, DIM, RED, GREEN))
    totals = counts(results)
    summary = ", ".join(
        f"{totals[status]} {what}"
        for status, what in STATUS_WORDS.items()
        if totals[status]
    )
    source = source_of(repo).replace("`", "")
    must = "".join(must_line(results)).replace("**", "")
    title = (
        f"repo-kanon on {plain(repo.root.name, 60)}: {must or 'no must rule judged.'}"
    )
    lines = [paint(row, bold) for row in wrapped(title, width)]
    lines += wrapped(f"{summary}. Profile {repo.profile}. {source}.", width)
    for name, why in sorted(repo.unreadable.items()):
        lines += wrapped(f"Could not be read: {name} is {why}", width, indent="  ")
    failures = worst_first(results)
    for result in failures[:FIRST]:
        rule: Rule = result.rule
        title = f"✗ {rule.rule_id} ({rule.level}) {rule.title}"
        rows = wrapped(title, width, indent="  ")
        lines += ["", *(paint(row, bold, red) for row in rows)]
        reasons = [text for text in explained(rule, sentences=1) if text[3] == ":"]
        for text in (f"Found: {result.detail}", *reasons):
            lines += wrapped(text, width, first="  ", indent="    ")
        lines.append(paint(f"  {PAGES}rules/{rule.rule_id}/", dim))
    if len(results) <= FEW:
        colours = {FAIL: red, PASS: green}
        lines.append("")
        for result in results:
            row = f"{MARKS[result.status]:<9}{result.rule.rule_id} {result.rule.title}"
            lines.append(paint(plain(row, width), colours.get(result.status, dim)))
    elif failures[FIRST:]:
        lines += ["", *wrapped(the_rest(failures[FIRST:]), width)]
    else:
        lines.append("")
    if hint:
        lines += wrapped(f"{hint}: --profile starter is enough to begin with.", width)
    lines += wrapped(
        "Every rule: --full. One section: --only ci. The settings on GitHub: --github.",
        width,
    )
    return "\n".join(lines) + "\n"


def json_report(repo: Repo, results: list[Result]) -> str:
    """The report for a program to read."""
    return json.dumps(
        {
            "tool": "repo-kanon audit",
            "version": VERSION,
            "root": str(repo.root),
            "profile": repo.profile,
            "github": repo.github.name if repo.github else None,
            "counts": counts(results),
            "excluded": {"globs": repo.exclude, "files": repo.hidden},
            "unreadable": repo.unreadable,
            "packages": [
                {
                    "path": package.path,
                    "kind": package.kind,
                    "name": plain(package.name, 120),
                    "version": plain(package.version, LONGEST_VERSION),
                    "builds_package": package.builds,
                    "workspace": package.workspace,
                }
                for package in repo.packages
            ],
            "manifests_not_read": repo.unread_manifests,
            "osps_baseline": {"version": OSPS_VERSION, **osps_level_1(repo, results)},
            "results": [
                {
                    "id": result.rule.rule_id,
                    "title": result.rule.title,
                    "level": result.rule.level,
                    "profile": result.rule.profile,
                    "section": result.rule.section,
                    "status": result.status,
                    "detail": result.detail,
                }
                for result in results
            ],
        },
        ensure_ascii=False,
        indent=2,
    )


def arguments(argv: list[str] | None) -> argparse.Namespace:
    """The command line."""
    parser = argparse.ArgumentParser(
        description="Audit a repository against the rules of repo-kanon. It changes nothing "
        f"but, with --write-baseline, {CONFIG}, whose settings the options override."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="the repository (default: the current folder)",
    )
    parser.add_argument(
        "--profile", choices=PROFILES, help="the rules to check (default: core)"
    )
    parser.add_argument(
        "--github",
        nargs="?",
        const="auto",
        metavar="OWNER/REPO",
        help="also read the settings of GitHub, with gh",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="sections or rules, comma-separated or repeated: ci,security,DOC-06",
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="RULE[: REASON]",
        help="a rule not to check, with the reason the report shows: 'GH-13: why'; repeated, "
        "or several rules separated by commas",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOBS",
        help="files to leave out, comma-separated or repeated globs where * crosses folders: "
        "skills/*/assets/* for templates whose links name files of another repository",
    )
    parser.add_argument(
        "--commits-since",
        metavar="REV",
        help="take the history up to REV as it is, and read only later commits: "
        "the commit that adopted the rules, or origin/main in CI, where a pull request "
        "cannot change what main already holds",
    )
    parser.add_argument(
        "--json", action="store_true", help="print JSON instead of Markdown"
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="print every rule in a terminal too, as in a pipe or a file",
    )
    parser.add_argument(
        "--fail-on",
        default="none",
        help="levels whose failure exits with 1: none, must, must,should",
    )
    parser.add_argument(
        "--write-baseline",
        action="store_true",
        help=f"accept the failures of this run for now: write them to {CONFIG}, where they no "
        "longer fail until a rule finds more problems than it has today",
    )
    return parser.parse_args(argv)


def repository_root(path: Path) -> Path:
    """The top of the Git repository that holds this folder, or the folder."""
    top = (git_output(path, "rev-parse", "--show-toplevel") or "").strip()
    return Path(top) if top else path


def names_in(values: list[str]) -> list[str]:
    """The names of an option that takes several, with commas or given more than once."""
    return [item.strip() for item in ",".join(values).split(",") if item.strip()]


def wrong_options(
    github: str | None, only: list[str], skip: dict[str, str], levels: set[str]
) -> list[str]:
    """What the command line names and does not exist."""
    errors: list[str] = []
    if github and github != "auto" and not is_repository_name(github):
        errors.append(
            f"--github takes OWNER/REPO, not {github}; the path of a folder goes before "
            f"it: {Path(sys.argv[0]).name} FOLDER --github"
        )
    if levels - set(LEVELS):
        errors.append(
            f"unknown level {', '.join(sorted(levels - set(LEVELS)))} in --fail-on"
        )
    known = {key for rule in RULES for key in rule.keys}
    errors += [
        f"unknown section or rule {item} in --only"
        for item in only
        if item not in known
    ]
    ids = {rule.rule_id.lower() for rule in RULES}
    errors += [f"unknown rule {item} in --skip" for item in skip if item not in ids]
    return errors


def github_of(wanted: str | None, root: Path) -> GitHub | None:
    """GitHub, for the repository that --github names, or the one that gh sees here."""
    if not wanted:
        return None
    name = detect_repository(root) if wanted == "auto" else wanted
    if name is None:
        err("warning: gh does not see a GitHub repository here; GitHub is not read")
        return None
    return GitHub(name=name, root=root)


def show(report: str) -> None:
    """Print it; a terminal that cannot show a character gets its number, not an error."""
    encoding = sys.stdout.encoding or "utf-8"
    sys.stdout.write(report.encode(encoding, "backslashreplace").decode(encoding))


def main(argv: list[str] | None = None) -> int:
    """Audit, print the report, and exit with 1 when a rule of a --fail-on level fails."""
    options = arguments(argv)
    folder = Path(options.path).resolve()
    if not folder.is_dir():
        err(f"error: {folder} is not a folder")
        return 2
    root = repository_root(folder)
    try:
        path = root / CONFIG
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        config = read_config(text)
    except (OSError, ValueError) as error:
        err(f"error: {CONFIG}: {error}")
        return 2
    only = [item.lower() for item in names_in(options.only)]
    skip = {**config.skip, **skip_reasons(options.skip)}
    levels = set(names_in([options.fail_on])) - {"none"}
    errors = wrong_options(options.github, only, skip, levels)
    if errors:
        for error in errors:
            err(f"error: {error}")
        return 2
    profile = options.profile or config.profile or "core"
    repo = Repo(
        root=root,
        profile=profile,
        github=github_of(options.github, root),
        since=options.commits_since,
        exclude=(*config.exclude, *names_in(options.exclude)),
    )
    repo.baseline = config.baseline
    since = repo.since or ""
    known_commit = ("rev-parse", "--verify", "--quiet", since + "^{commit}")
    if since and repo.is_git and (since[0] == "-" or repo.git(*known_commit) is None):
        err(f"error: --commits-since: {since} is no commit here; in CI, fetch-depth: 0")
        return 2
    if repo.github and repo.gh_repo is None:
        err(
            f"warning: GitHub shows no repository {repo.github.name} to this account (gh "
            "auth status); its settings are not read"
        )
    rules = [rule for rule in RULES if selected(rule, only, profile)]
    for larger in PROFILES[PROFILES.index(profile) + 1 :]:
        named = [
            rule.rule_id
            for rule in RULES
            if rule.profile == larger and rule.rule_id.lower() in only
        ]
        if named:
            err(
                f"warning: {', '.join(named)} belong to the {larger} profile and are not "
                f"checked: add --profile {larger}"
            )
    # the size of the project says something only when nobody chose a profile
    chosen = bool(options.profile or config.profile or only)
    hint = "" if chosen else starter_fits(repo)
    results = run_checks(repo, rules, skip)
    if options.write_baseline:
        repo.baseline = new_baseline(results, config.baseline)
        try:
            write_baseline(root, profile, repo.baseline)
        except (OSError, ValueError) as error:
            err(f"error: {CONFIG}: {error}")
            return 2
        err(f"{CONFIG}: a baseline of {len(repo.baseline)} rule(s)")
    results = with_baseline(results, repo.baseline)
    if options.json:
        show(json_report(repo, results) + "\n")
    elif options.full or not sys.stdout.isatty():
        show(markdown_report(repo, results, hint))
    else:
        show(terminal_report(repo, results, hint, colour=takes_colour()))
    return int(
        any(result.status == FAIL and result.rule.level in levels for result in results)
    )


if __name__ == "__main__":
    raise SystemExit(main())
