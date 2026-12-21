"""The files of the skill, of the plugin and of the evals agree with each other.

These tests read the repository as it stands. They catch what no linter sees: a rule whose
text and check drifted apart, a version bumped in one place only, a template that names a
placeholder SKILL.md does not explain, a copy of a tool that is no longer a copy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "repo-kanon"


# ---- tools ----


@pytest.mark.parametrize("name", ["commit_msg.py", "changelog.py"])
def test_tools_are_copies_of_the_templates(name):
    template = SKILL / "assets" / "tools" / name
    assert (ROOT / "tools" / name).read_bytes() == template.read_bytes(), (
        f"tools/{name} differs from {template.relative_to(ROOT)}: change the template, then copy it"
    )
