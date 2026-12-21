"""The files of the skill, of the plugin and of the evals agree with each other.

These tests read the repository as it stands. They catch what no linter sees: a rule whose
text and check drifted apart, a version bumped in one place only, a template that names a
placeholder SKILL.md does not explain, a copy of a tool that is no longer a copy.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest

import audit

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "repo-kanon"
REFERENCES = SKILL / "references"

RULE_HEADING = re.compile(
    r"^## (?P<id>[A-Z]+-\d{2}) · (?P<title>.+)\n\n"
    r"- \*\*Level:\*\* (?P<level>\w+) · \*\*Profile:\*\* (?P<profile>\w+)",
    flags=re.MULTILINE,
)
SECTIONS = {
    "LAY": "structure.md",
    "QA": "quality.md",
    "TST": "tests.md",
    "CI": "ci.md",
    "SEC": "security.md",
    "DOC": "docs.md",
    "FLOW": "workflow.md",
    "GH": "github-settings.md",
}


def rules_in_references() -> dict[str, tuple[str, str, str, str]]:
    """Every rule of the catalogue: (title, level, profile, file)."""
    found: dict[str, tuple[str, str, str, str]] = {}
    for path in sorted(REFERENCES.glob("*.md")):
        for match in RULE_HEADING.finditer(path.read_text(encoding="utf-8")):
            assert match["id"] not in found, f"{match['id']} appears twice"
            found[match["id"]] = (
                match["title"].strip(),
                match["level"],
                match["profile"],
                path.name,
            )
    return found


# ---- the catalogue and the audit ----


def test_the_catalogue_and_the_audit_have_the_same_rules():
    catalogue = rules_in_references()
    table = {rule.rule_id: rule for rule in audit.RULES}
    assert sorted(catalogue) == sorted(table)
    for rule_id, (title, level, profile, _) in catalogue.items():
        rule = table[rule_id]
        assert (title, level, profile) == (rule.title, rule.level, rule.profile), (
            rule_id
        )


def test_each_rule_is_in_the_file_of_its_section():
    for rule_id, (*_, file_name) in rules_in_references().items():
        assert SECTIONS[rule_id.split("-")[0]] == file_name, rule_id


@pytest.mark.parametrize("part", ["Why", "Check", "Fix"])
def test_each_rule_explains_why_how_to_check_and_how_to_fix(part):
    for path in REFERENCES.glob("*.md"):
        blocks = re.split(
            r"^## (?=[A-Z]+-\d{2} )",
            path.read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        )
        for block in blocks[1:]:
            assert f"- **{part}:**" in block, f"{block.split()[0]} has no {part}"


# ---- tools ----


@pytest.mark.parametrize("name", ["commit_msg.py", "changelog.py"])
def test_tools_are_copies_of_the_templates(name):
    template = SKILL / "assets" / "tools" / name
    assert (ROOT / "tools" / name).read_bytes() == template.read_bytes(), (
        f"tools/{name} differs from {template.relative_to(ROOT)}: change the template, then copy it"
    )
