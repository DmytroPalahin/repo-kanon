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
Copied from repo-kanon into a project as tools/kanon_audit.py, it runs in CI with
`make audit`. It needs nothing but Python 3.9 or newer and git.
"""

from __future__ import annotations

import argparse
import base64
import configparser
from dataclasses import dataclass, field, replace
import datetime as dt
import fnmatch
from functools import cached_property
import importlib
import importlib.util
import itertools
import json
import math
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Optional
import unicodedata
import urllib.parse

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    Data = dict[str, object]
    Match = Optional[re.Match[str]]
    Outcome = tuple[str, str]
    CheckFn = Callable[["Repo"], Outcome]

VERSION = "0.3.0"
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
GH-04 must core A ruleset kept in the repository protects the default branch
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
PASS, FAIL, KNOWN, SKIP, MANUAL = "pass", "fail", "known", "skip", "manual"
MARKS: dict[str, str] = {
    PASS: "✓ pass",
    FAIL: "✗ fail",
    KNOWN: "• known",
    SKIP: "- skip",
    MANUAL: "? manual",
}


def words(names: str) -> tuple[str, ...]:
    """Names written in one text, with a space between them."""
    return tuple(names.split())


MAX_FILE = 1024 * 1024
MAX_LISTED = 6
RECENT_COMMITS = 30
RECENT_MAIN = 20
SMALL_HISTORY = 3
SMALL_PROJECT = 20
COOLDOWN_DAYS = 7
MIN_TOPICS, MAX_TOPICS = 3, 20
MAX_DESCRIPTION = 350
FULL_HEALTH = 100
STALE_DAYS = 30
ALERT_DAYS = 7
LISTED = 100
GH_TIMEOUT = 60
GITLEAKS_TIMEOUT = 300
OK, NO_CONTENT, FORBIDDEN, NOT_FOUND = 200, 204, 403, 404
ACTIONS_APP = (
    15368  # the GitHub Actions app: the source a required check must come from
)
ADMIN_ROLE = 5  # actor_id of the repository role "admin" in a ruleset
KANON_MARK = "Copied from repo-kanon"

CODE_SUFFIXES = words(".py .ts .tsx .js .mjs .cjs .go .rs .rb .java")
ROOT_CODE_ALLOWED = re.compile(
    r"^(?:conftest\.py|setup\.py|noxfile\.py|manage\.py|[\w.-]+\.config(?:\.[\w-]+)*\.[cm]?[jt]s"
    r"|(?:vitest|jest)\.[\w.-]+\.[cm]?[jt]s|\.[\w.-]+rc\.[cm]?[jt]s)$"
)
# the code a language keeps at the root, and the manifest that says so
ROOT_CODE_OF_THE_LANGUAGE = {"go.mod": r"\.go$", "Cargo.toml": r"^build\.rs$"}
LOCK_FILES = words(
    "uv.lock poetry.lock pdm.lock Pipfile.lock package-lock.json pnpm-lock.yaml "
    "yarn.lock bun.lock bun.lockb"
)
TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
)
WORKFLOW_FILE = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")
ACTION_FILE = re.compile(r"^\.github/actions/.+/action\.ya?ml$")
VENDORED = re.compile(
    r"^(vendor|third_party|node_modules|\.claude/skills|\.agents/skills)/"
)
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
# assembled so that this file does not look like a key to the hooks that search for one
PRIVATE_KEY = re.compile("-----BEGIN " + r"[A-Z ]*" + "PRIVATE KEY-----")
ENV_READ = re.compile(
    r"""os\.environ(?:\.get)?\s*[\[(]\s*["']([A-Z][A-Z0-9_]*)["']"""
    r"""|os\.getenv\(\s*["']([A-Z][A-Z0-9_]*)["']"""
    r"""|process\.env\.([A-Z][A-Z0-9_]*)|process\.env\[\s*["']([A-Z][A-Z0-9_]*)["']"""
)
ENV_ANY = re.compile(
    r"\bos\.environ\b|\bos\.getenv\b|\bprocess\.env\b|import\.meta\.env\b"
)
# the environment handed on to a child process whole, which reads no setting by itself
ENV_PASSED = re.compile(
    r"\*\*os\.environ\b|\benv\s*=\s*os\.environ\b|\.\.\.process\.env\b"
)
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
WRITE_SCOPES = ("contents", "id-token", "attestations", "artifact-metadata")
PUBLISH_STEP = re.compile(
    r"pypa/gh-action-pypi-publish|\bnpm (?:stage )?publish\b|\bpnpm publish\b|\byarn npm publish\b|\btwine upload\b|\buv publish\b"
)
RELEASE_STEP = re.compile(
    r"\bgh release (create|upload)\b|softprops/action-gh-release|ncipollo/release-action"
)

# documents, in any case of letters, with the endings GitHub renders
DOCUMENT_NAME = re.compile(r"^[\w-]+(?:\.(?:md|rst|txt|adoc))?$", flags=re.IGNORECASE)
LICENSE_NAME = re.compile(
    r"^(?:(?:un)?licen[sc]e|copying)(?:-[\w.]+?)?(?:\.(?:md|rst|txt|adoc))?$",
    flags=re.IGNORECASE,
)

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
LAST_MINOR = 99  # of Python 3, in a range of tox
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
SKIPS_PYTHON = re.compile(
    r"skip[_-]missing[_-]interpreters(?!\s*[= ]\s*false)|\btox\b.* -s\b", re.IGNORECASE
)
STAGED = re.compile(r"\b(?:lint|nano)-staged\b")
STAGED_FILE = re.compile(
    r"^(?:\.lintstagedrc(?:\.\w+)?|(?:lint|nano)-staged\.config\.\w+)$"
)
SECRET_SEARCH = re.compile(
    r"\b(?:gitleaks|trufflehog|detect-secrets|ggshield|secretlint)\b"
)
GUIDE = re.compile(r"^(?:(?:docs?|\.github)/(?:[\w-]+/)*)?[\w.-]+\.(?:md|rst|txt)$")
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
TOX_SOURCE = re.compile(
    r"^[ \t]*(?:skip_?sdist|no_package|use_?develop|skip_install)\s*=\s*(?:true|1)\b"
    r"|^[ \t]*package\s*=\s*[\"']?(?:editable|skip|external)\b",
    re.IGNORECASE | re.MULTILINE,
)
# a command that takes the version of a tool from the lock file
LOCKED = re.compile(
    r"(?:^|&&|;)\s*(?:uv run|poetry run|pdm run|hatch run|pnpm|npm|npx|yarn|bun|bunx)\b"
)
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
PRIVILEGED = ("pull_request_target", "workflow_run")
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
RELEASE_LEVEL = 2  # a changelog names its releases in headings of the first two levels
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
DEVELOPMENT = re.compile(
    r"(?:dev|alpha|beta|snapshot|next|canary|rc|\d[ab]\d|-)", re.IGNORECASE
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


class SettledError(Exception):
    """Ends a check early: GitHub gave no answer, or the rule does not apply."""

    def __init__(self, outcome: Outcome) -> None:
        super().__init__(*outcome)
        self.outcome: Outcome = outcome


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
    return bool(RELEASE_STEP.search(text) or PUBLISH_STEP.search(text))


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
    lines = [toml_uncomment(line).strip() for line in text.splitlines()]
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
            rows = [value]
            depth = value.count("[") - value.count("]")
            while value[:1] in {"[", "{"} and depth > 0 and index < len(lines):
                rows.append(lines[index])
                depth += rows[-1].count("[") - rows[-1].count("]")
                index += 1
            keys = [key.strip().strip("\"'") for key in match[1].split(".")]
            target = toml_path(table, ".".join(keys[:-1]))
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
    ends = os.environ.get("PATHEXT", "").split(os.pathsep) if os.name == "nt" else [""]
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
    def python(self) -> bool:
        """A Python project."""
        return self.has("pyproject.toml", "setup.py", "requirements.txt") is not None

    @cached_property
    def node(self) -> bool:
        """A Node.js project."""
        return "package.json" in self.file_set

    @property
    def holds_code(self) -> bool:
        """A project with a manifest."""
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
        """The version the manifest names."""
        if self.python:
            return said(self.pyproject, "project", "version") or None
        return said(self.package_json, "version") or None

    @cached_property
    def builds_package(self) -> bool:
        """The project builds something to install."""
        if self.python:
            return "build-system" in self.pyproject
        return self.node and self.package_json.get("private") is not True

    @cached_property
    def runnable(self) -> bool:
        """Something people install or run, not only read: a package, a command, a start script."""
        commands: object = dig(
            self.pyproject, "project", "scripts"
        ) or self.package_json.get("bin")
        return (
            self.builds_package
            or bool(commands)
            or bool(dig(self.package_json, "scripts", "start"))
        )

    @cached_property
    def ecosystems(self) -> set[str]:
        """The Dependabot ecosystems the repository uses."""
        docker = r"(?:^|.*/)(?:Dockerfile|[^/]+\.Dockerfile|Dockerfile\.[^/]+)$"
        compose = r"(?:^|.*/)(?:docker-)?compose(?:\.[\w-]+)?\.ya?ml$"
        uses = {
            "github-actions": self.workflow_files,
            "uv": "uv.lock" in self.file_set,
            "pip": self.python and "uv.lock" not in self.file_set,
            "npm": self.node,
            "pre-commit": self.precommit is not None,
            "docker": self.matching(re.compile(docker)),
            "docker-compose": self.matching(re.compile(compose)),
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
    def env_names(self) -> set[str]:
        """The environment variables the code (not its tests or tools) reads."""
        found: list[tuple[str, ...]] = []
        for text in self.product_code:
            found += ENV_READ.findall(text)
        return {name for groups in found for name in groups if name}

    @cached_property
    def reads_environment(self) -> bool:
        """The code reads the environment, by name or through a mapping."""
        return any(
            ENV_ANY.search(ENV_PASSED.sub("", text)) for text in self.product_code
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
            lambda name: bool(PUBLISH_STEP.search(self.read(name))),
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
    def publishes(self) -> list[tuple[str, str, Data]]:
        """The jobs that upload to a package registry."""
        return [job for job in self.jobs if PUBLISH_STEP.search(json.dumps(job[2]))]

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
                text = body if isinstance(body, str) else json.dumps(body)
                found.append(Command(runner, name, f"{call} {name}", words, text))

        targets: dict[str, MakeTarget] = self.makefile.targets
        add(
            "make",
            "make",
            "g?make",
            {k: "\n".join(v.recipe) for k, v in targets.items()},
        )
        manager = said(self.package_json, "packageManager").split("@")[0]
        for lock, tool in (
            ("pnpm-lock.yaml", "pnpm"),
            ("yarn.lock", "yarn"),
            ("bun.lock", "bun"),
        ):
            manager = manager or (tool if lock in self.file_set else "")
        manager = manager or "npm"
        scripts = as_dict(self.package_json.get("scripts"))
        runners = f"{NODE_RUNNERS}|{re.escape(manager)}"
        add("package.json", f"{manager} run", runners, scripts)
        just = self.read(self.has("justfile", "Justfile", ".justfile"))
        add("just", "just", "just", {**just_recipes(just)})
        tasks = self.has("Taskfile.yml", "Taskfile.yaml")
        add("Taskfile", "task", "task", as_dict(self.yaml(tasks).get("tasks")))
        tox = self.read(self.has("tox.ini", "tox.toml")) + (
            json.dumps(dig(self.pyproject, "tool", "tox") or "").strip('"')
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
        return self.read("tox.ini") or self.read("tox.toml")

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
    if repo.python:
        groups["Python"] = ("__pycache__", ".venv")
    if repo.node:
        groups["Node"] = ("node_modules",)
    problems = [
        f"nothing for {what} ({', '.join(patterns)})"
        for what, patterns in groups.items()
        if not any(pattern in text for pattern in patterns)
    ]
    ignored = repo.out("ls-files", "-ci", "--exclude-standard")
    if ignored.strip():
        problems.append(
            f"tracked files that .gitignore ignores: {listing(ignored.split())}"
        )
    return verdict(problems)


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
    problems.extend(
        f"{lock} is not marked linguist-generated"
        for lock in repo.lock_files
        if not any(
            fnmatch.fnmatch(lock, pattern) and "linguist-generated" in line
            for pattern, line in rules
        )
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
    if not repo.holds_code:
        return skipped("no manifest (pyproject.toml, package.json)")
    problems: list[str] = []
    if repo.python and not repo.has(".python-version"):
        problems.append("no .python-version")
    if repo.node and not (
        repo.has(".nvmrc", ".node-version") or repo.package_json.get("packageManager")
    ):
        problems.append("no .nvmrc and no packageManager in package.json")
    if not repo.lock_files:
        problems.append("no lock file (uv.lock, package-lock.json, pnpm-lock.yaml)")
    return verdict(
        problems,
        f"lock file {', '.join(repo.lock_files)}; compare it with the manifest: uv lock --check, npm ci --dry-run",
    )


@check("LAY-06")
def check_lay_06(repo: Repo) -> Outcome:
    """No large file, no file named like a secret, no private key; gitleaks when installed."""
    problems: list[str] = []
    large = [
        f"{name} ({repo.size(name) // 1024} KB)"
        for name in repo.files
        if repo.size(name) > MAX_FILE
    ]
    if large:
        problems.append(f"over 1 MB: {listing(large)}")
    named = [name for name in repo.files if SECRET_NAME.search(name)]
    keys = [name for name in repo.text_files if PRIVATE_KEY.search(repo.read(name))]
    # a test suite holds certificates and .env files of its own: a person looks once
    samples = sorted({name for name in named + keys if TEST_FOLDER.search(name)})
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
        note = (
            f"look once that these belong to the tests only: {listing(samples)}; {note}"
        )
    return verdict(problems, note)


@check("LAY-07")
def check_lay_07(repo: Repo) -> Outcome:
    names = repo.env_names
    if not names and not repo.reads_environment:
        return skipped("the code reads no environment variable")
    example = repo.has(".env.example", ".env.sample", ".env.template")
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
    if "importlinter" in repo.read("pyproject.toml"):
        found.append("pyproject.toml (import-linter)")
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


@check("QA-10")
def check_qa_10(repo: Repo) -> Outcome:
    scripts = [
        name
        for name in repo.text_files
        if name.endswith((".sh", ".bash"))
        or re.match(r"#!.*\b(ba)?sh\b", repo.read(name)[:80])
    ]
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
    ruff: Data = as_dict(dig(repo.pyproject, "tool", "ruff")) or load_toml(
        repo.read(repo.has("ruff.toml", ".ruff.toml"))
    )
    hooks = "\n".join(hook.text for hook in repo.hooks)
    if repo.python and (ruff or "ruff" in hooks or repo.runs("ruff")):
        select: list[object] = as_list(dig(ruff, "lint", "select")) or as_list(
            ruff.get("select")
        )
        if not {"PGH", "ALL", "PGH004"} & {text_of(code) for code in select}:
            problems.append("Ruff does not select PGH, which refuses a blanket noqa")
    flat = [name for name in repo.files if "eslint.config" in name]
    configs = repo.read("package.json") + "".join(map(repo.read, flat))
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


def branches_measured(repo: Repo) -> bool:
    """Whether coverage.py counts the branches, wherever it is configured."""
    if dig(repo.pyproject, "tool", "coverage", "run", "branch") is True:
        return True
    if any(re.search(r"--(?:cov-)?branch\b", line) for line, _ in repo.checking):
        return True
    for name, section in (
        (".coveragerc", "run"),
        ("setup.cfg", "coverage:run"),
        ("tox.ini", "coverage:run"),
    ):
        config = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            config.read_string(repo.read(repo.has(name)))
            if config.getboolean(section, "branch", fallback=False):
                return True
        except (configparser.Error, ValueError):
            continue
    return False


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
    if repo.python and not problems and not branches_measured(repo):
        problems.append("the coverage does not count branches (branch = true)")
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
    if (
        repo.python
        and dig(repo.pyproject, "tool", "coverage", "run", "branch") is not True
    ):
        problems.append("[tool.coverage.run] does not set branch = true")
    return verdict(problems)


def versions_in(matrix: Data) -> list[str]:
    """The versions of Python or Node of a matrix: a list under a key, or in the entries of include."""
    found: list[str] = []
    for holder in (matrix, *map(as_dict, as_list(matrix.get("include")))):
        for key, value in holder.items():
            if VERSION_KEY.search(key):
                found += [text_of(item) for item in as_list(value) or [value]]
    return list(dict.fromkeys(found))


def matrix_versions(repo: Repo) -> tuple[list[str], Data] | None:
    """The versions the tests run on and the strategy of their job: in CI, else in another workflow."""
    names = [name for name in (repo.ci_workflow,) if name]
    names += [name for name in repo.workflow_files if name not in names]
    for name in names:
        for job in jobs_of(repo.yaml(name)).values():
            strategy = as_dict(job.get("strategy"))
            versions = versions_in(as_dict(strategy.get("matrix")))
            if versions:
                return versions, strategy
    return None


@check("TST-03")
def check_tst_03(repo: Repo) -> Outcome:
    """The matrix tests the oldest version the manifest allows, and every job runs to its end."""
    if not repo.builds_package:
        return skipped(
            "not a package: it runs on the one version of .python-version or .nvmrc"
        )
    declared = said(repo.pyproject, "project", "requires-python") if repo.python else ""
    declared = declared or said(repo.package_json, "engines", "node")
    lowest = re.search(r">=?\s*v?(\d+(?:\.\d+)?)", declared)
    if not lowest:
        return skipped("the manifest declares no oldest version")
    found = matrix_versions(repo)
    if found is None:
        by_tox = tox_versions(repo.tox) if repo.profile != "strict" else []
        lines = [repo.tox, *(line for line, _ in repo.checking)]
        if lowest[1] in by_tox and any(map(SKIPS_PYTHON.search, lines)):
            return manual(
                f"tox may skip Python {lowest[1]}: see that a run of CI tested it"
            )
        if lowest[1] in by_tox:
            return passed(f"tox tests {', '.join(by_tox)}")
        return failed(
            f"the manifest allows {declared}, and CI has no matrix of versions"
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
    if not any(
        version == lowest[1] or version.split(".")[0] == lowest[1]
        for version in versions
    ):
        problems.append(
            f"the matrix ({', '.join(versions)}) does not test {lowest[1]}, the oldest allowed"
        )
    if strategy.get("fail-fast") is not False:
        problems.append("the matrix does not set fail-fast: false")
    classifiers = {
        text_of(item).rsplit("::", 1)[-1].strip()
        for item in as_list(dig(repo.pyproject, "project", "classifiers"))
        if re.search(r"Python :: 3\.\d+$", text_of(item))
    }
    if classifiers and not stable <= classifiers <= tested:
        problems.append(
            f"the classifiers name {', '.join(sorted(classifiers))}, the matrix tests {', '.join(versions)}"
        )
    return verdict(problems, f"tests {', '.join(versions)}")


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
    if repo.profile != "strict" and repo.tox and not TOX_SOURCE.search(repo.tox):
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
    pytest: Data = as_dict(dig(repo.pyproject, "tool", "pytest")) or as_dict(
        dig(repo.pyproject, "tool", "pytest", "ini_options")
    )
    pytest = as_dict(pytest.get("ini_options")) or pytest
    problems: list[str] = []
    if "error" not in texts(pytest.get("filterwarnings")):
        problems.append('filterwarnings does not start with "error"')
    options = " ".join(texts(pytest.get("addopts")))
    if pytest.get("strict") is not True and not (
        "--strict-markers" in options and "--strict-config" in options
    ):
        problems.append("pytest is not strict (strict = true)")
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
CI_BADGE = re.compile(r"actions/workflows/(?P<file>[\w.-]+\.ya?ml)/badge\.svg")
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


@check("DOC-15")
def check_doc_15(repo: Repo) -> Outcome:
    text = repo.readme
    if not text:
        return failed("README.md is missing")
    sections = [line for line, level, _ in headings(text) if level > 1]
    top = "\n".join(text.splitlines()[: sections[0] - 1]) if sections else text
    top = without_comments(top)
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
    if repo.ci_workflow and not any(
        f".github/workflows/{name}" in repo.workflow_files
        for name in CI_BADGE.findall(top)
    ):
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


@check("FLOW-09")
def check_flow_09(repo: Repo) -> Outcome:
    """The required check must pass on an up-to-date branch, and merged branches go."""
    main = repo.read_json(".github/rulesets/main.json")
    problems: list[str] = []
    rules = rules_of(main.get("rules"))
    if "required_status_checks" not in rules:
        problems.append("main.json requires no status check")
    elif (
        rules["required_status_checks"].get("strict_required_status_checks_policy")
        is not True
    ):
        problems.append(
            "main.json does not require an up-to-date branch (strict_required_status_checks_policy)"
        )
    if (
        repo.gh_repo is not None
        and repo.gh_repo.get("delete_branch_on_merge") is not True
    ):
        problems.append("merged branches are not deleted (delete_branch_on_merge)")
    note = "" if repo.github else "delete_branch_on_merge not read (--github)"
    return verdict(problems, note)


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
    if repo.python and "version" in as_list(dig(repo.pyproject, "project", "dynamic")):
        return manual(f"the version is dynamic: compare it with {name} by hand")
    if not repo.version:
        return failed("the manifest has no version")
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
    return verdict(problems, note)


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


@check("FLOW-12", "makes_releases")
def check_flow_12(repo: Repo) -> Outcome:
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
    if "push" not in on or (branches and repo.branch not in branches):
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


def gate_problems(repo: Repo) -> list[str]:
    """What the last job of CI lacks to gather the others."""
    jobs = jobs_of(repo.yaml(repo.ci_workflow))
    gate = next(
        (job_id for job_id, job in jobs.items() if job_name(job_id, job) == "CI"), None
    )
    if gate is None:
        return ["no job named CI gathers the others"]
    job: Data = jobs[gate]
    problems: list[str] = []
    missing = sorted(set(jobs) - {gate} - set(texts(job.get("needs"))))
    if missing:
        problems.append(f"the job CI does not need {', '.join(missing)}")
    if "always()" not in said(job, "if"):
        problems.append("the job CI does not run with if: always()")
    if "result" not in json.dumps(job):
        problems.append("the job CI does not read needs.*.result")
    return problems


@check("CI-05")
def check_ci_05(repo: Repo) -> Outcome:
    if repo.ci_workflow is None:
        return failed("no CI workflow")
    return verdict(gate_problems(repo))


def concurrency_of(workflow: Data) -> tuple[str, object]:
    """(group, cancel-in-progress) of a workflow."""
    value: object = workflow.get("concurrency")
    if isinstance(value, str):
        return value, None
    return said(value, "group"), as_dict(value).get("cancel-in-progress")


@check("CI-06")
def check_ci_06(repo: Repo) -> Outcome:
    """CI cancels an outdated run of a pull request; the release has its own group and never cancels."""
    if repo.ci_workflow is None:
        return failed("no CI workflow")
    group, cancel = concurrency_of(repo.yaml(repo.ci_workflow))
    problems: list[str] = []
    if "github.workflow" not in group or "github.ref" not in group:
        problems.append("CI has no concurrency group of github.workflow and github.ref")
    if "pull_request" not in text_of(cancel):
        problems.append("cancel-in-progress is not limited to pull requests")
    if repo.release_workflow:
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


@check("CI-08")
def check_ci_08(repo: Repo) -> Outcome:
    if not repo.lock_files:
        return skipped("no lock file")
    if not repo.workflow_files:
        return skipped("no workflow")
    problems: list[str] = []
    for name in repo.workflow_files:
        text = repo.read(name)
        uses_uv = "setup-uv" in text or bool(re.search(r"\buv (sync|run)\b", text))
        if (
            "uv.lock" in repo.lock_files
            and uses_uv
            and not re.search(r"UV_LOCKED|UV_FROZEN|--locked|--frozen", text)
        ):
            problems.append(f"{name} runs uv without UV_LOCKED=1")
        for line in (raw.split(" #")[0] for raw in text.splitlines()):
            if line.lstrip().startswith("#"):
                continue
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
        fetched = json.dumps([step.get("run"), step.get("with")])
        is_checkout = "checkout" in said(step, "uses") or bool(
            re.search(
                r"\bgh pr checkout\b|\bgit (?:fetch|pull|checkout|clone)\b", fetched
            )
        )
        if (
            is_checkout
            and PR_HEAD.search(f"{fetched} {json.dumps(step.get('env'))}")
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
        job_id for job_id, job in jobs.items() if RELEASE_STEP.search(json.dumps(job))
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
    for name in repo.workflow_files:
        if name == repo.release_workflow:
            continue
        workflow = repo.yaml(name)
        holders: list[tuple[str, Data]] = [
            ("the workflow", workflow),
            *jobs_of(workflow).items(),
        ]
        for holder, data in holders:
            # Scorecard and a deployment of GitHub Pages prove their identity with a token too
            proves = bool(
                re.search(
                    r"ossf/scorecard-action|actions/deploy-pages", json.dumps(data)
                )
            )
            problems.extend(
                f"{name}: {holder} asks for {scope}: write"
                for scope, level in permissions_of(data).items()
                if scope in WRITE_SCOPES
                and level == "write"
                and not (proves and scope == "id-token")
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
    found = json.dumps(asked)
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
    if ages and max(ages) >= COOLDOWN_DAYS:
        return passed(f"Renovate waits {max(ages):g} days ({name})")
    wanted = f'minimumReleaseAge: "{COOLDOWN_DAYS} days"'
    if ages:
        waits = f"{max(ages):g} of {COOLDOWN_DAYS} days"
        return failed(f"Renovate waits {waits}: set {wanted} in {name}")
    preset = RENOVATE_PRESET.search(text)
    if preset:
        return manual(
            f"{name} takes its rules from {preset[1]}: read that it sets {wanted}"
        )
    return failed(f"Renovate takes a release at once: set {wanted} in {name}")


@check("SEC-03")
def check_sec_03(repo: Repo) -> Outcome:
    """Dependabot updates every ecosystem, grouped, after a cooldown of a week; or Renovate does."""
    name = repo.has(".github/dependabot.yml", ".github/dependabot.yaml")
    if name is None:
        return renovate_outcome(repo) or failed(
            "no .github/dependabot.yml and no Renovate"
        )
    updates = {
        said(item, "package-ecosystem"): as_dict(item)
        for item in as_list(repo.yaml(name).get("updates"))
    }
    problems = [
        f"no entry for {ecosystem}"
        for ecosystem in sorted(repo.ecosystems - set(updates))
    ]
    for ecosystem, update in updates.items():
        cooldown = as_dict(update.get("cooldown"))
        days: object = cooldown.get("default-days")
        if not update.get("schedule"):
            problems.append(f"{ecosystem} has no schedule")
        if not isinstance(days, int) or days < COOLDOWN_DAYS:
            problems.append(
                f"{ecosystem} has no cooldown.default-days of {COOLDOWN_DAYS} or more"
            )
        if ecosystem in NO_SEMVER_COOLDOWN and any(
            key.startswith("semver-") for key in cooldown
        ):
            problems.append(
                f"{ecosystem} sets semver-*-days, which it does not support"
            )
        if not update.get("groups"):
            problems.append(f"{ecosystem} has no group")
    return verdict(problems, f"{', '.join(sorted(updates))}")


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
        if re.search(
            r"secrets\.\w*(TOKEN|PASSWORD|PYPI|NPM)\w*", text, flags=re.IGNORECASE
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
        policies = dicts(dig(repo.api(path)[1], "branch_policies"))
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
    for kind, path in ALERTS.items():
        status, data = repo.online.get(f"{path}?state=open&per_page=100")
        if status == NOT_FOUND or (
            status == FORBIDDEN and "disabled" in text_of(data).lower()
        ):
            continue  # the feature is off: GH-06, GH-07 and GH-09 say so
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
    elif name == ".npmrc":
        data = dict(re.findall(r"(?m)^\s*([\w-]+)\s*=\s*(\S+)", repo.read(name)))
    else:
        data = repo.yaml(name)
    return dig(data, *keys.split("."))


@check("SEC-13")
def check_sec_13(repo: Repo) -> Outcome:
    """Each package manager waits a day or more, by a setting or by its version."""
    problems: list[str] = []
    waiting: list[str] = []
    manager, _, version = said(repo.package_json, "packageManager").partition("@")
    numbers = tuple(int(part) for part in re.findall(r"\d+", version)[:2])
    for lock in repo.lock_files:
        # Yarn 1 cannot wait
        if lock not in WAITS or "# yarn lockfile v1" in repo.read(lock)[:200]:
            continue
        name, unit, *places = WAITS[lock].split()
        found = [setting_at(repo, place) for place in places]
        days = max(
            (in_days(item, unit) for item in found if item is not None), default=-1
        )
        if days < 0:
            unasked = WAITS_UNASKED.get(name)
            days = int(manager == name.lower() and bool(unasked) and numbers >= unasked)
        waiting.append(f"{name} waits {days:g} day(s)")
        if days < 1:
            file, _, key = places[-1].partition(":")
            told = waiting[-1] if days else f"{name} takes a release at once"
            problems.append(f"{told}: set {key} in {file}")
    if not waiting:
        return skipped("no lock file of a package manager that can wait")
    return verdict(problems, ", ".join(waiting))


@check("SEC-14")
def check_sec_14(repo: Repo) -> Outcome:
    """An environment with a reviewer, or npm's staged publishing, stands before the registry."""
    if not repo.publishes:
        return skipped("nothing is published to PyPI or npm")
    jobs = [
        (f"{name}: {job_id}", environment_of(job))
        for name, job_id, job in repo.publishes
        if "npm stage publish" not in json.dumps(job)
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
    keys = ("target", "enforcement", "conditions", "rules", "bypass_actors")
    return [
        f"{name} differs from GitHub in {key}: make rulesets"
        for key in keys
        if differs(data.get(key), as_dict(live).get(key))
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


@check("GH-04")
def check_gh_04(repo: Repo) -> Outcome:
    name = ".github/rulesets/main.json"
    return ruleset_outcome(
        repo, name, main_ruleset_problems(repo, repo.read_json(name))
    )


@check("GH-05", "makes_releases")
def check_gh_05(repo: Repo) -> Outcome:
    return ruleset_outcome(
        repo,
        name=".github/rulesets/release-tags.json",
        problems=tag_ruleset_problems(repo),
    )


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
    status, data = repo.online.get("vulnerability-alerts")
    if status == NOT_FOUND:
        problems.append("Dependabot alerts are off")
    elif status != NO_CONTENT:
        answered("vulnerability-alerts", status, data)
    status, data = repo.api("automated-security-fixes")
    if status != OK or as_dict(data).get("enabled") is not True:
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
    if status != OK:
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
    if status == NOT_FOUND:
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


def explained(rule: Rule) -> list[str]:
    """Why a rule exists and how to follow it; a copy of this script in a project gives a link."""
    skill = Path(__file__).resolve().parent.parent
    reference = skill / "references" / f"{rule.section}.md"
    if (skill / "SKILL.md").is_file() and reference.is_file():
        text = reference.read_text(encoding="utf-8")
        _, _, block = text.partition(f"\n## {rule.rule_id} ")
        parts = re.findall(
            r"^- \*\*((?:Why|Fix):)\*\* (.+)$",
            block.partition("\n## ")[0],
            re.MULTILINE,
        )
        # two sentences are enough to start; the reference has the rest
        return [
            f"{name} {' '.join(re.split(SENTENCE, words)[:2])}" for name, words in parts
        ]
    anchor = slugify(f"{rule.rule_id} · {rule.title}")
    url = RULES_URL.format(version=VERSION)
    return [f"Why, and how to fix it: {url}/{rule.section}.md#{anchor}"]


def first_screen(results: list[Result]) -> list[str]:
    """What to do first, each with its reason and its fix, then the ids of the rest."""
    failures = sorted(
        (result for result in results if result.status == FAIL), key=by_weight
    )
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


def markdown_report(repo: Repo, results: list[Result], hint: str = "") -> str:
    """The report for a person or an agent to read: what matters first, then every rule."""
    totals = counts(results)
    source = (
        f"GitHub `{repo.github.name}`"
        if repo.github
        else "GitHub not read (add --github)"
    )
    lines = [
        f"# repo-kanon audit of `{repo.root.name}`",
        *must_line(results),
        "",
        f"Profile **{repo.profile}**, {source}, audit {VERSION}.",
        "",
        " · ".join(
            f"{MARKS[status]} {count}"
            for status, count in totals.items()
            if count or status != KNOWN
        ),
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


def main(argv: list[str] | None = None) -> int:
    """Audit, print the report, and exit with 1 when a rule of a --fail-on level fails."""
    options = arguments(argv)
    folder = Path(options.path).resolve()
    if not folder.is_dir():
        err(f"error: {folder} is not a folder")
        return 2
    root = repository_root(folder)
    github: GitHub | None = None
    if options.github:
        name = detect_repository(root) if options.github == "auto" else options.github
        if name is None:
            err("warning: gh does not see a GitHub repository here; GitHub is not read")
        else:
            github = GitHub(name=name, root=root)
    try:
        path = root / CONFIG
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        config = read_config(text)
    except (OSError, ValueError) as error:
        err(f"error: {CONFIG}: {error}")
        return 2
    profile = options.profile or config.profile or "core"
    repo = Repo(
        root=root,
        profile=profile,
        github=github,
        since=options.commits_since,
        exclude=(*config.exclude, *names_in(options.exclude)),
    )
    repo.baseline = config.baseline
    since = repo.since or ""
    known_commit = ("rev-parse", "--verify", "--quiet", since + "^{commit}")
    if since and repo.is_git and (since[0] == "-" or repo.git(*known_commit) is None):
        err(f"error: --commits-since: {since} is no commit here; in CI, fetch-depth: 0")
        return 2
    only = [item.lower() for item in names_in(options.only)]
    skip = {**config.skip, **skip_reasons(options.skip)}
    levels = set(names_in([options.fail_on])) - {"none"}
    known = {key for rule in RULES for key in rule.keys}
    errors: list[str] = []
    if levels - set(LEVELS):
        errors.append(
            f"unknown level {', '.join(sorted(levels - set(LEVELS)))} in --fail-on"
        )
    errors += [
        f"unknown section or rule {item} in --only"
        for item in only
        if item not in known
    ]
    errors += [
        f"unknown rule {item} in --skip"
        for item in skip
        if item not in {rule.rule_id.lower() for rule in RULES}
    ]
    if errors:
        for error in errors:
            err(f"error: {error}")
        return 2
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
    report = (
        json_report(repo, results)
        if options.json
        else markdown_report(repo, results, hint)
    )
    # a terminal that cannot show a character gets its number, not an error
    encoding = sys.stdout.encoding or "utf-8"
    report = report.encode(encoding, "backslashreplace").decode(encoding)
    sys.stdout.write(report if report.endswith("\n") else report + "\n")
    return int(
        any(result.status == FAIL and result.rule.level in levels for result in results)
    )


if __name__ == "__main__":
    raise SystemExit(main())
