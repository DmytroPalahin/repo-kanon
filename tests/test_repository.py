"""The files of the skill, of the plugin and of the evals agree with each other.

These tests read the repository as it stands. They catch what no linter sees: a rule whose
text and check drifted apart, a version bumped in one place only, a template that names a
placeholder SKILL.md does not explain, a copy of a tool that is no longer a copy.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re

import pytest

import audit
import kanon_reader

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "repo-kanon"
REFERENCES = SKILL / "references"
EVALS = ROOT / "evals"

SKILL_MD_MAX_LINES = 500
DESCRIPTION_MAX = 1024
FILE_MAX = (
    256 * 1024
)  # Claude's plugin directory holds back a plugin with a larger file
PORTABLE_FIELDS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}
COMMON_FIELDS = {
    "name",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
RULE_HEADING = re.compile(
    r"^## (?P<id>[A-Z]+-\d{2}) · (?P<title>.+)\n\n"
    r"- \*\*Level:\*\* (?P<level>\w+)(?: \((?P<strict>\w+) in strict\))? · \*\*Profile:\*\* (?P<profile>\w+)",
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


def frontmatter(path: Path) -> tuple[dict[str, str], str]:
    """The `key: value` lines of a YAML front matter (nested keys as `parent.key`), and the body."""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path.name} starts with its front matter"
    head, body = text[4:].split("\n---\n", 1)
    fields: dict[str, str] = {}
    parent = ""
    for line in head.splitlines():
        match = re.match(r"^(?P<indent>\s*)(?P<key>[\w-]+):\s*(?P<value>.*)$", line)
        assert match, f"{path.name}: a front matter line is not `key: value`: {line!r}"
        if match["indent"]:
            fields[f"{parent}.{match['key']}"] = match["value"].strip("\"'")
        else:
            parent = match["key"]
            fields[parent] = match["value"].strip("\"'")
    return fields, body


def rules_in_references() -> dict[str, tuple[str, str, str, str]]:
    """Every rule of the catalogue: (title, level, profile, file)."""
    found: dict[str, tuple[str, str, str, str]] = {}
    for path in sorted(REFERENCES.glob("*.md")):
        for match in RULE_HEADING.finditer(path.read_text(encoding="utf-8")):
            assert match["id"] not in found, f"{match['id']} appears twice"
            found[match["id"]] = (
                match["title"].strip(),
                "/".join(filter(None, (match["level"], match["strict"]))),
                match["profile"],
                path.name,
            )
    return found


def load_json(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


# ---- SKILL.md ----


def test_skill_frontmatter_follows_the_agent_skills_format():
    fields, body = frontmatter(SKILL / "SKILL.md")
    assert fields["name"] == SKILL.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fields["name"])
    assert 0 < len(fields["description"]) <= DESCRIPTION_MAX
    assert "<" not in fields["description"]
    assert ">" not in fields["description"]
    assert fields["license"] == "MIT"
    assert len(body.splitlines()) < SKILL_MD_MAX_LINES
    # claude.ai refuses an upload whose front matter holds any other key
    assert {name.split(".")[0] for name in fields} <= PORTABLE_FIELDS


def test_no_file_of_the_skill_is_too_large_for_the_plugin_directory():
    large = [
        path.name
        for path in SKILL.rglob("*")
        if "__pycache__" not in path.parts and path.stat().st_size > FILE_MAX
    ]
    assert large == []


def test_every_file_skill_md_names_exists():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`((?:references|assets|scripts)/[^`\s*{}<>]+)`", text))
    assert named, "SKILL.md names the files of the skill"
    missing = sorted(path for path in named if not (SKILL / path).exists())
    assert missing == []


def test_every_reference_is_reachable_from_skill_md():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for path in REFERENCES.glob("*.md"):
        named = f"references/{path.name}" in text
        by_section = (
            path.name in SECTIONS.values() and "references/<section>.md" in text
        )
        assert named or by_section, f"SKILL.md never leads to references/{path.name}"


def test_every_placeholder_of_the_templates_is_explained_in_skill_md():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    used: set[str] = set()
    for path in (SKILL / "assets").rglob("*"):
        if path.is_file() and path.suffix != ".png":
            used |= set(
                re.findall(r"\{\{([A-Z_]+)\}\}", path.read_text(encoding="utf-8"))
            )
    assert used, "the templates have placeholders"
    unexplained = sorted(name for name in used if f"{{{{{name}}}}}" not in text)
    assert unexplained == []


def templates_table() -> dict[str, set[str]]:
    """{template: rules it serves} of references/templates.md."""
    text = (REFERENCES / "templates.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `([^`]+)` \| .+ \| ([A-Z0-9, -]+) \|$", text, re.MULTILINE)
    assert len({name for name, _ in rows}) == len(rows)
    return {name: set(rules.split(", ")) for name, rules in rows}


def test_every_template_names_the_rules_it_serves():
    table = templates_table()
    files = {
        path.relative_to(SKILL).as_posix()
        for path in (SKILL / "assets").rglob("*")
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(SKILL).parts)
    }
    assert set(table) == files | {"scripts/audit.py"}
    ids = {rule.rule_id for rule in audit.RULES}
    assert {name: rules - ids for name, rules in table.items() if rules - ids} == {}


def test_whatever_says_to_copy_the_audit_names_its_two_files():
    """A half without the other does not run."""
    lines = [
        (path.name, line)
        for path in [SKILL / "SKILL.md", *REFERENCES.glob("*.md")]
        for line in path.read_text(encoding="utf-8").splitlines()
        if "scripts/audit.py" in line and "kanon_audit.py" in line
    ]
    assert len(lines) >= 7
    half = [
        f"{name}: {line[:60]}" for name, line in lines if "kanon_reader" not in line
    ]
    assert half == []


def test_the_readme_counts_the_templates_of_each_profile():
    order = {rule.rule_id: audit.PROFILES.index(rule.profile) for rule in audit.RULES}
    smallest = [
        min(order[name] for name in rules) for rules in templates_table().values()
    ]
    starter, core, strict = (
        sum(index <= limit for index in smallest) for limit in range(3)
    )
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    row = f"| Templates it can draw on | {starter} | {core} | all {strict} |"
    assert row in readme


def test_a_rule_that_names_a_template_is_on_its_line():
    table = templates_table()
    absent = []
    for path in REFERENCES.glob("*.md"):
        for block in path.read_text(encoding="utf-8").split("\n## ")[1:]:
            rule = re.match(r"[A-Z]+-\d\d(?= )", block)
            if not rule:
                continue
            for name in re.findall(r"`(assets/[^`\s*{}<>]+)`", block):
                absent += [
                    f"{rule[0]}: {name}"
                    for row, rules in table.items()
                    if row == name and rule[0] not in rules
                ]
    assert absent == []


# ---- the catalogue and the audit ----


def test_the_catalogue_and_the_audit_have_the_same_rules():
    catalogue = rules_in_references()
    table = {rule.rule_id: rule for rule in audit.RULES}
    assert sorted(catalogue) == sorted(table)
    for rule_id, (title, level, profile, _) in catalogue.items():
        rule = table[rule_id]
        levels = "/".join(dict.fromkeys((rule.level, rule.strict_level)))
        assert (title, level, profile) == (rule.title, levels, rule.profile), rule_id


def test_must_is_kept_for_real_risk_and_strict_asks_as_much_as_before():
    core = [rule for rule in audit.RULES if rule.profile != "strict"]
    starter = [rule for rule in core if rule.profile == "starter"]
    assert 20 <= len(starter) <= 30
    # to protect the default branch from other people is for a project that has them
    assert {rule.rule_id for rule in core if rule.level == "must"} - {
        rule.rule_id for rule in starter
    } == {"GH-04"}
    assert 15 <= sum(rule.level == "must" for rule in core) <= 20
    assert sum(rule.under("strict").level == "must" for rule in audit.RULES) == 41
    assert {rule.strict_level for rule in core if rule.level == "must"} == {"must"}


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


def test_the_numbers_of_rules_in_the_documents_are_true():
    total = len(audit.RULES)
    core = sum(rule.profile != "strict" for rule in audit.RULES)
    starter = sum(rule.profile == "starter" for rule in audit.RULES)
    must = sum(rule.level == "must" for rule in audit.RULES if rule.profile != "strict")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    description = frontmatter(SKILL / "SKILL.md")[0]["description"]
    assert f"<strong>{total} explained rules</strong>" in readme
    assert f"img.shields.io/badge/rules-{total}-" in readme
    assert f"| checks {total} rules:" in readme
    assert (
        f"follow all {total} rules?** No. `starter` has {starter} and `core` has {core},"
        in readme
    )
    assert f"In `core`,\n{must} rules are **must**" in readme
    assert f"{total} explained rules" in description
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert f"should have. {core} rules, the {starter} included." in skill
    assert f"no secrets. {starter} rules," in skill
    assert f"checked in CI. {total - core} more rules." in skill
    for prefix, file_name in SECTIONS.items():
        count = sum(rule.rule_id.startswith(f"{prefix}-") for rule in audit.RULES)
        row = re.search(
            rf"\(skills/repo-kanon/references/{re.escape(file_name)}\) \| (\d+) \|",
            readme,
        )
        assert row, f"README.md has a row for {file_name}"
        assert int(row[1]) == count, file_name
    assert f"| Rules | {starter} | {core} | all {total} |" in readme


# ---- the plugin ----


def test_the_version_is_the_same_in_the_plugin_skill_md_and_the_audit():
    plugin = load_json(ROOT / ".claude-plugin" / "plugin.json")
    fields, _ = frontmatter(SKILL / "SKILL.md")
    assert re.fullmatch(r"\d+\.\d+\.\d+", str(plugin["version"]))
    assert fields["metadata.version"] == plugin["version"]
    assert plugin["version"] == audit.VERSION


def test_the_common_manifest_says_the_same_as_the_one_of_claude_code():
    """Agent Plugins 1.0.0, the one version that Codex reads: https://agent-plugins.org.

    The format refuses other fields, and Claude Code finds the evals by `experimental`.
    """
    common = load_json(ROOT / "plugin.json")
    claude = load_json(ROOT / ".claude-plugin" / "plugin.json")
    assert common.pop("$schema") == (
        "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    )
    assert claude.pop("experimental") == {"evals": "evals"}
    assert common == claude
    assert set(common) <= COMMON_FIELDS


def test_the_marketplace_lists_this_plugin():
    plugin = load_json(ROOT / ".claude-plugin" / "plugin.json")
    marketplace = load_json(ROOT / ".claude-plugin" / "marketplace.json")
    entries = marketplace["plugins"]
    assert isinstance(entries, list)
    assert [entry["name"] for entry in entries] == [plugin["name"]]
    assert entries[0]["source"] == "./"
    assert entries[0].get("version", plugin["version"]) == plugin["version"]
    assert plugin["name"] == SKILL.name


# ---- tools and evals ----


@pytest.mark.parametrize("name", ["commit_msg.py", "changelog.py"])
def test_tools_are_copies_of_the_templates(name):
    template = SKILL / "assets" / "tools" / name
    assert (ROOT / "tools" / name).read_bytes() == template.read_bytes(), (
        f"tools/{name} differs from {template.relative_to(ROOT)}: change the template, then copy it"
    )


CASES = sorted(path for path in EVALS.iterdir() if (path / "case.yaml").is_file())


def test_there_are_eval_cases():
    assert CASES


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_each_eval_case_has_a_prompt_graders_and_a_project(case):
    case_yaml = (case / "case.yaml").read_text(encoding="utf-8")
    assert re.search(r'^schema_version: "1\.1"$', case_yaml, flags=re.MULTILINE)
    assert re.search(rf"^name: {re.escape(case.name)}$", case_yaml, flags=re.MULTILINE)
    assert re.search(r"^expected_outcome: \|$", case_yaml, flags=re.MULTILINE)
    assert re.search(
        r"scaffold_script: place-files\.sh$", case_yaml, flags=re.MULTILINE
    )
    prompt = (case / "prompt.md").read_text(encoding="utf-8")
    assert prompt.startswith("---\n")
    assert prompt.split("\n---\n", 1)[1].strip(), "the prompt is not empty"
    graders = sorted((case / "graders").glob("*.md"))
    assert graders
    for grader in graders:
        assert re.fullmatch(r"\d{2}-[a-z0-9-]+\.md", grader.name)
        fields, statement = frontmatter(grader)
        assert fields["type"] == "llm"
        assert statement.strip()
    assert any((case / "files").iterdir())
    assert os.access(case / "place-files.sh", os.X_OK)


# ---- the promises of the README about the scripts ----

WRITES = {
    "write_text",
    "write_bytes",
    "unlink",
    "mkdir",
    "rename",
    "rmdir",
    "touch",
    "symlink_to",
}
NETWORK = {"socket", "http", "urllib.request", "ftplib", "smtplib", "ssl"}


AUDIT = ("audit.py", "kanon_reader.py")  # the rules, and what reads a repository


def calls_of(*scripts: str) -> tuple[ast.Module, list[ast.Call]]:
    """The statements of scripts of the skill, as one tree, and every call in them."""
    tree = ast.Module(body=[], type_ignores=[])
    for script in scripts:
        text = (SKILL / "scripts" / script).read_text(encoding="utf-8")
        tree.body += ast.parse(text).body
    return tree, [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def called_name(call: ast.Call) -> str:
    """The name after the last dot: subprocess.run gives run."""
    return getattr(call.func, "attr", getattr(call.func, "id", ""))


def constants(call: ast.Call) -> list[object]:
    """The arguments of a call that are written out."""
    return [arg.value for arg in call.args if isinstance(arg, ast.Constant)]


@pytest.mark.parametrize(
    ("scripts", "programs", "writes"),
    [
        (AUDIT, {"git", "gh", "gitleaks"}, {"write_bytes"}),
        (("pin_actions.py",), {"git"}, {"write_bytes"}),
    ],
    ids=["audit", "pin_actions"],
)
def test_a_script_runs_and_writes_what_the_readme_says(scripts, programs, writes):
    tree, calls = calls_of(*scripts)
    # every program is looked up with tool(), in PATH only, and started without a shell
    assert {
        name
        for call in calls
        if called_name(call) == "tool"
        for name in constants(call)
    } == programs
    assert [constants(call) for call in calls if called_name(call) == "which"] == [[]]
    for call in calls:
        owner = getattr(getattr(call.func, "value", None), "id", "")
        if owner == "subprocess":
            assert called_name(call) == "run"
            assert "shell" not in {keyword.arg for keyword in call.keywords}
            program = call.args[0]
            assert isinstance(program, ast.List)
            assert not isinstance(program.elts[0], ast.Constant)
        assert owner != "os" or called_name(call) not in {"system", "popen", "execv"}
        assert called_name(call) not in {"eval", "exec", "Popen"}
    assert {called_name(call) for call in calls} & WRITES == writes
    for call in calls:
        if called_name(call) == "open":
            assert constants(call) == ["rb"]
    imported = {
        name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for name in [getattr(node, "module", None), *(item.name for item in node.names)]
        if name
    }
    assert not imported & NETWORK


def test_what_reads_a_repository_writes_nothing():
    _, calls = calls_of("kanon_reader.py")
    assert not {called_name(call) for call in calls} & WRITES


def test_the_audit_writes_its_baseline_and_nothing_else():
    tree, calls = calls_of(*AUDIT)
    writer = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "write_baseline"
    )
    written = [call for call in ast.walk(writer) if isinstance(call, ast.Call)]
    everywhere = [call for call in calls if called_name(call) in WRITES]
    assert len(everywhere) == 1
    assert everywhere[0] in written
    # and only when the option asks for it
    assert sum(called_name(call) == "write_baseline" for call in calls) == 1


def test_the_audit_only_reads_github():
    _, calls = calls_of(*AUDIT)
    asked = [
        constants(call)
        for call in calls
        if called_name(call) == "run"
        and getattr(getattr(call.func, "value", None), "id", "") != "subprocess"
    ]
    assert len(asked) >= 5
    for words in asked:
        assert (
            words[:3] == ["api", "--method", "GET"]
            or words[:2] == ["api", "graphql"]
            or words[:2] == ["pr", "list"]
            or words[:1] == ["list"]
            or words[:2] == ["repo", "view"]
        ), words
    for name in AUDIT:
        text = (SKILL / "scripts" / name).read_text(encoding="utf-8")
        assert not re.search(r"\bmutation\b\s*[({]", text)


@pytest.mark.parametrize(
    ("makefile", "workflows"),
    [
        ("Makefile", ".github/workflows"),
        (
            "skills/repo-kanon/assets/Makefile",
            "skills/repo-kanon/assets/github/workflows",
        ),
    ],
)
def test_the_makefile_names_the_events_of_the_workflows(makefile, workflows):
    """`make actions-policy` sends them: a missing one stops a workflow on GitHub (GH-13)."""
    line = re.search(
        r"^EVENTS +:= (.+)$", (ROOT / makefile).read_text("utf-8"), re.MULTILINE
    )
    assert line is not None
    used = {
        event
        for path in (ROOT / workflows).glob("*.yml")
        for event in kanon_reader.triggers(
            kanon_reader.as_dict(
                kanon_reader.YamlReader(path.read_text("utf-8")).document()
            )
        )
    }
    assert line[1].split() == sorted(used)


def test_the_skill_names_the_rules_of_each_reference():
    text = (ROOT / "skills/repo-kanon/SKILL.md").read_text("utf-8")
    ranges = re.findall(r"`references/[\w-]+\.md` \| (\w+-\d+) to (\w+-\d+) \|", text)
    ids: dict[str, list[str]] = {}
    for rule in audit.RULES:
        ids.setdefault(rule.rule_id.partition("-")[0], []).append(rule.rule_id)
    assert dict(ranges) == {min(group): max(group) for group in ids.values()}


def test_every_rule_says_where_it_comes_from():
    """A page it rests on, or the plain word that it is a choice of this project."""
    named: dict[str, list[str]] = {}
    for path in REFERENCES.glob("*.md"):
        for block in re.split(r"^## ", path.read_text("utf-8"), flags=re.MULTILINE)[1:]:
            if re.match(r"[A-Z]+-\d{2} · ", block):
                rule = block.partition(" ")[0]
                named[rule] = re.findall(
                    r"^- \*\*Source:\*\* (.+)$", block, re.MULTILINE
                )
    assert set(named) == {rule.rule_id for rule in audit.RULES}
    wrong = {
        rule: lines
        for rule, lines in named.items()
        if len(lines) != 1
        or not re.search(r"\]\(https://|^a choice of this project", lines[0])
    }
    assert wrong == {}


def test_the_table_of_the_osps_baseline_is_the_one_of_the_script():
    text = (REFERENCES / "osps-baseline.md").read_text("utf-8")
    rows = re.findall(
        r"^\| ([A-Z]{2}-\d\d\.\d\d) \|[^|]+\|([^|]*)\|([^|]*)\|$",
        text,
        re.MULTILINE,
    )
    table = {name: re.findall(r"[A-Z]+-\d{2}", rules) for name, rules, _ in rows}
    script = {
        name: rules for name, *rules in map(str.split, audit.OSPS_LEVEL_1.split(";"))
    }
    assert table == script
    assert len(script) == 24
    assert {rule for rules in script.values() for rule in rules} <= {
        rule.rule_id for rule in audit.RULES
    }
    # a requirement no rule answers says what a person reads
    assert [
        name for name, rules, reads in rows if not rules.strip() and not reads.strip()
    ] == []
    assert audit.OSPS_VERSION in text
    assert f"versions/{audit.OSPS_VERSION.replace('.', '-')}.html" in text
