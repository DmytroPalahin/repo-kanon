"""The report for a person: what matters first, with its reason and its fix, then every rule."""

from __future__ import annotations

import importlib
from pathlib import Path
import re
import shutil
import sys

import pytest

import audit

SKILL = Path(audit.__file__).resolve().parent.parent
ROOT = SKILL.parent.parent


def result(rule_id: str, status: str = "fail", detail: str = "something is missing"):
    rule = next(rule for rule in audit.RULES if rule.rule_id == rule_id)
    return audit.Result(rule=rule, status=status, detail=detail)


@pytest.fixture
def report(make_repo, repo_of):
    repo = repo_of(make_repo({"README.md": "# demo\n"}))
    return lambda *results: audit.markdown_report(repo, list(results))


def top_of(text: str) -> list[str]:
    """The ids of the rules under "Do first"."""
    return [
        line.split("**")[1]
        for line in text.splitlines()
        if line[:1].isdigit() and ". **" in line
    ]


def test_the_report_opens_with_the_must_rules(report):
    text = report(
        result("CI-09", "pass"),
        result("SEC-01"),
        result("CI-02", "known"),
        result("GH-06", "manual"),
        result("LAY-02", "pass"),
        result("TST-01", "skip"),
    )
    assert text.splitlines()[2] == (
        "**1 of 3 must rules pass**, 1 known, in the baseline, 1 more for a person to check."
    )


def test_a_run_without_a_must_rule_counts_none(report):
    text = report(result("LAY-02"), result("GH-06", "manual"))
    assert "must rules pass" not in text


def test_what_a_stranger_can_abuse_comes_first_and_at_most_five(report):
    ids = ["LAY-02", "QA-05", "DOC-01", "CI-09", "CI-10", "SEC-01", "SEC-08", "GH-07"]
    text = report(*map(result, ids))
    assert top_of(text) == ["CI-10", "CI-09", "SEC-01", "DOC-01", "GH-07"]
    assert "Then 3 more. should: LAY-02, QA-05. nice: SEC-08." in text.splitlines()


def test_the_rules_a_stranger_can_abuse_are_must():
    levels = {rule.rule_id: rule.level for rule in audit.RULES}
    assert {levels[name] for name in audit.EXPOSED} == {"must"}


def test_a_clean_run_has_nothing_to_do_first(report):
    text = report(result("SEC-01", "pass"), result("CI-02", "known"))
    assert "Do first" not in text
    assert "Then " not in text


def test_each_item_has_what_was_found_why_and_the_fix(report):
    lines = report(result("CI-09", detail="ci.yml: " + "x" * 400)).splitlines()
    start = lines.index("## Do first") + 2
    title, found, why, fix = lines[start : start + 4]
    assert title.startswith("1. **CI-09** (must) ")
    assert found.startswith("   - Found: ci.yml: xxx")
    assert found.endswith("x…")
    assert len(found) < 260
    assert why.startswith("   - Why: ")
    assert fix.startswith("   - Fix: ")
    # the table below has all of it
    assert "x" * 400 in "\n".join(lines)


def test_the_sample_of_the_readme_is_a_real_run(tmp_path, git, repo_of):
    root = tmp_path / "webhooks"
    shutil.copytree(ROOT / "evals" / "harden-ci-keep-tools" / "files", root)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    repo = repo_of(root, profile="starter")
    rules = [rule for rule in audit.RULES if rule.profile == "starter"]
    text = audit.markdown_report(repo, audit.run_checks(repo, rules))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    sample = re.search(r"```text\n(\*\*.+?)```", readme, re.DOTALL)
    assert sample
    lines = [line.rstrip(" …") for line in sample[1].splitlines() if line]
    assert len(lines) > 8
    assert [line for line in lines if line not in text] == []


@pytest.mark.parametrize("rule", audit.RULES, ids=lambda rule: rule.rule_id)
def test_every_rule_explains_itself(rule):
    assert [line.split(":")[0] for line in audit.explained(rule)] == ["Why", "Fix"]


def test_a_copy_in_a_project_links_to_the_reference(tmp_path, monkeypatch):
    # a references/ of the project itself is not the one of the skill
    (tmp_path / "references").mkdir()
    (tmp_path / "references" / "ci.md").write_text("\n## CI-09 x\n\n- **Fix:** no\n")
    (tmp_path / "tools").mkdir()
    copy = tmp_path / "tools" / "kanon_audit.py"
    copy.write_bytes(Path(audit.__file__).read_bytes())
    monkeypatch.syspath_prepend(str(copy.parent))
    module = importlib.import_module("kanon_audit")
    monkeypatch.delitem(sys.modules, "kanon_audit")
    for rule in module.RULES:
        (line,) = module.explained(rule)
        url = line.partition(": ")[2]
        base = f"https://github.com/DmytroPalahin/repo-kanon/blob/v{audit.VERSION}/"
        assert url.startswith(base)
        path, _, anchor = url[len(base) :].partition("#")
        assert path == f"skills/repo-kanon/references/{rule.section}.md"
        text = (SKILL / "references" / f"{rule.section}.md").read_text("utf-8")
        assert anchor in audit.anchors(text), rule.rule_id
