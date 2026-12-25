"""The projects of the evals, laid out as place-files.sh does, and what the audit finds in them.

The files of evals/*/files/ have faults on purpose: these tests keep the faults the
graders count on, so that a change to a case or to the audit does not hide them.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

import audit
import kanon_reader

DATE = "2026-11-02T10:00:00Z"
CASES = [
    "harden-ci-keep-tools",
    "setup-python-package-strict",
    "setup-typescript-library",
]


@pytest.fixture(scope="module")
def placed(tmp_path_factory, evals, git_template):
    """placed[case]: the folder of a case, a Git repository with the commit of place-files.sh."""
    found = {}
    for case in CASES:
        script = (evals / case / "place-files.sh").read_text(encoding="utf-8")
        message = re.search(r'commit -q -m "([^"]+)"', script)
        assert message, case
        root = tmp_path_factory.mktemp(case)
        shutil.copytree(evals / case / "files", root, dirs_exist_ok=True)
        shutil.copytree(git_template, root / ".git")
        env = {
            "GIT_AUTHOR_DATE": DATE,
            "GIT_COMMITTER_DATE": DATE,
            "GIT_AUTHOR_NAME": "Sam Doe",
            "GIT_AUTHOR_EMAIL": "sam@example.com",
            "GIT_COMMITTER_NAME": "Sam Doe",
            "GIT_COMMITTER_EMAIL": "sam@example.com",
        }
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-q",
                "--no-verify",
                "-m",
                message.group(1),
            ],
            cwd=root,
            check=True,
            env={**os.environ, **env},
        )
        found[case] = root
    return found


@pytest.fixture(scope="module")
def verdicts(placed):
    """verdicts[case][rule]: (status, detail) of the strict profile."""
    found = {}
    for case, root in placed.items():
        repo = kanon_reader.Repo(root=root, profile="strict", github=None, since=None)
        results = audit.run_checks(repo, audit.RULES)
        assert repo.unreadable == {}, case
        found[case] = {
            result.rule.rule_id: (result.status, result.detail) for result in results
        }
    return found


@pytest.mark.parametrize(
    ("rule", "detail"),
    [
        ("CI-10", "runs on pull_request_target"),
        ("CI-02", ""),
        ("SEC-01", "not pinned to a commit"),
        ("CI-03", "no timeout-minutes"),
        ("CI-04", "checkout keeps the token"),
        ("FLOW-04", "'Release 1.4.2'"),
    ],
)
def test_harden_ci_keep_tools_fails_the_rules_of_workflows(verdicts, rule, detail):
    status, found = verdicts["harden-ci-keep-tools"][rule]
    assert status == "fail"
    assert detail in found


def test_harden_ci_keep_tools_skips_the_lock_file_it_does_not_have(verdicts):
    assert verdicts["harden-ci-keep-tools"]["CI-08"][0] == "skip"


@pytest.mark.parametrize(
    ("rule", "detail"),
    [
        ("CI-01", "no workflow in .github/workflows/"),
        ("CI-05", "no CI workflow"),
        ("CI-06", "no CI workflow"),
        ("CI-07", "no workflow"),
    ],
)
def test_setup_python_package_strict_has_no_ci(verdicts, rule, detail):
    assert verdicts["setup-python-package-strict"][rule] == ("fail", detail)


@pytest.mark.parametrize("rule", ["CI-02", "CI-03", "CI-04", "CI-09", "CI-10"])
def test_setup_python_package_strict_skips_the_rules_of_workflows(verdicts, rule):
    assert verdicts["setup-python-package-strict"][rule] == ("skip", "no workflow")


def test_setup_python_package_strict_follows_the_commit_convention(verdicts):
    assert verdicts["setup-python-package-strict"]["FLOW-04"][0] in ("pass", "fail")
    assert "'✨ feat: tidy" not in verdicts["setup-python-package-strict"]["FLOW-04"][1]


def test_setup_typescript_library_has_no_type_checker_hook(verdicts):
    status, detail = verdicts["setup-typescript-library"]["QA-12"]
    assert status == "fail"
    assert "(node)" in detail


@pytest.mark.parametrize("case", CASES)
def test_every_case_lacks_the_ruleset_of_main(verdicts, case):
    assert verdicts[case]["GH-04"] == ("fail", "no .github/rulesets/main.json")


@pytest.mark.parametrize("case", CASES)
def test_every_case_reads_no_setting_of_github(verdicts, case):
    for rule, (status, _) in verdicts[case].items():
        if rule.startswith("GH-") and rule not in ("GH-04", "GH-05", "GH-14", "GH-18"):
            assert status in ("manual", "skip"), (case, rule)


@pytest.mark.parametrize("case", CASES)
def test_the_json_report_of_a_case_parses(placed, case):
    repo = kanon_reader.Repo(root=placed[case], profile="core", github=None, since=None)
    data = json.loads(audit.json_report(repo, audit.run_checks(repo, audit.RULES[:5])))
    assert [item["id"] for item in data["results"]] == [
        "LAY-01",
        "LAY-02",
        "LAY-03",
        "LAY-04",
        "LAY-05",
    ]
