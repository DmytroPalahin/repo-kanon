"""The script of action.yml, run as GitHub runs it: the audit as a step of a workflow."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

import audit
import kanon_reader

ROOT = Path(__file__).resolve().parent.parent
ACTION = kanon_reader.as_dict(
    kanon_reader.YamlReader(
        (ROOT / "action.yml").read_text(encoding="utf-8")
    ).document()
)
(STEP,) = kanon_reader.dicts(kanon_reader.dig(ACTION, "runs", "steps"))
SCRIPT = kanon_reader.said(STEP, "run")
TEMPLATE = ROOT / "skills/repo-kanon/assets/github/workflows/repo-kanon.yml"
DEFAULTS = {
    "AUDIT_PATH": ".",
    "AUDIT_PROFILE": "",
    "AUDIT_FAIL_ON": "must",
    "AUDIT_COMMITS_SINCE": "",
}


@pytest.fixture
def run_action(tmp_path):
    """run_action(root, AUDIT_…=value): (exit code, log, summary, outputs)."""

    def run(root: Path, **inputs: str) -> tuple[int, str, str, str]:
        files = {
            "GITHUB_OUTPUT": tmp_path / "output",
            "GITHUB_STEP_SUMMARY": tmp_path / "summary",
        }
        for path in files.values():
            path.write_text("", encoding="utf-8")
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", SCRIPT],
            cwd=root,
            env={
                "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
                "RUNNER_TEMP": str(tmp_path),
                "GITHUB_ACTION_PATH": str(ROOT),
                **{name: str(path) for name, path in files.items()},
                **DEFAULTS,
                **inputs,
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        summary, output = (
            files[name].read_text(encoding="utf-8")
            for name in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT")
        )
        return result.returncode, result.stdout, summary, output

    return run


def test_every_input_reaches_the_script_as_a_variable():
    """Pasted into the script, the title of a pull request could run a command."""
    assert "${{" not in SCRIPT
    assert set(kanon_reader.as_dict(ACTION["inputs"])) == {
        value.removeprefix("${{ inputs.").removesuffix(" }}")
        for value in kanon_reader.texts(
            list(kanon_reader.as_dict(STEP["env"]).values())
        )
    }
    assert set(DEFAULTS) == set(kanon_reader.as_dict(STEP["env"]))


def readme_section() -> str:
    """What the README says about the action."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    return readme.split("## 🤖 On every pull request\n")[1].split("\n## ")[0]


def test_the_readme_shows_a_workflow_that_keeps_the_rules(make_repo, outcome):
    section = readme_section()
    workflow = section.split("```yaml\n")[1].split("```")[0]
    root = make_repo({".github/workflows/ci.yml": workflow})
    for rule in ("CI-01", "CI-02", "CI-03", "CI-04", "CI-06", "CI-09", "CI-10"):
        assert outcome(root, rule)[0] == "pass", rule
    inputs = kanon_reader.as_dict(ACTION["inputs"])
    rows = [line.split("`")[1] for line in section.splitlines() if line[:3] == "| `"]
    assert sorted(rows) == sorted(inputs)
    (_, call) = kanon_reader.dicts(
        kanon_reader.dig(
            kanon_reader.YamlReader(workflow).document(), "jobs", "audit", "steps"
        )
    )
    assert set(kanon_reader.as_dict(call["with"])) <= set(inputs)


def test_the_template_is_the_workflow_of_the_readme():
    """The skill copies the one, a person the other: they get the same workflow."""
    shown = readme_section().split("```yaml\n")[1].split("```")[0]
    template = TEMPLATE.read_text(encoding="utf-8")
    assert (
        kanon_reader.YamlReader(template).document()
        == kanon_reader.YamlReader(shown).document()
    )


def test_the_readme_and_the_template_call_the_action_of_this_version():
    """A release changes both, or they name the audit of the release before."""
    for text in (readme_section(), TEMPLATE.read_text(encoding="utf-8")):
        called = re.findall(r"uses: DmytroPalahin/repo-kanon@(\S+)", text)
        assert called == [f"v{audit.VERSION}"]


def test_this_repository_runs_the_template_with_its_actions_pinned():
    """Below its first comment, the workflow of this repository is the template."""

    def body(path: Path) -> str:
        text = path.read_text(encoding="utf-8").split("\non:\n")[1]
        return re.sub(r"(uses: [\w./-]+)@\S+(?: # v[\d.]+)?", r"\1", text)

    own = ROOT / ".github" / "workflows" / "repo-kanon.yml"
    assert body(own) == body(TEMPLATE)
    pins = re.findall(r"uses: \S+@(\S+)", own.read_text(encoding="utf-8"))
    assert len(pins) == 2
    assert all(re.fullmatch(r"[0-9a-f]{40}", pin) for pin in pins)


def test_a_failure_of_the_level_fails_the_step_and_leaves_the_report(
    make_repo, run_action, tmp_path
):
    root = make_repo(
        {
            ".github/workflows/ci.yml": "on: push\njobs:\n  a:\n    steps:\n      - run: make\n"
        }
    )
    code, log, summary, output = run_action(root)
    assert code == 1
    assert f"**[CI-02]({audit.PAGES}rules/CI-02/)** (must)" in summary
    assert "::error title=repo-kanon::A rule" in log
    assert output == f"report={tmp_path / 'repo-kanon.md'}\n"


def test_every_rule_of_the_summary_leads_to_its_page(make_repo, run_action, tmp_path):
    _, log, summary, _ = run_action(make_repo({"README.md": "# x\n"}))
    report = (tmp_path / "repo-kanon.md").read_text(encoding="utf-8")
    assert report in log
    assert "](https" not in report
    linked = re.findall(r"^\| \[(\S+)\]\((\S+)\) ", summary, flags=re.MULTILINE)
    checked = {rule.rule_id for rule in audit.RULES if rule.profile != "strict"}
    assert {name for name, _ in linked} == checked
    assert all(address == f"{audit.PAGES}rules/{name}/" for name, address in linked)
    # nothing but the links was added
    assert re.sub(r"\[(\S+-\d\d)\]\(https\S+?/\)", r"\1", summary) == report


def test_the_inputs_choose_the_profile_and_the_levels(make_repo, run_action):
    root = make_repo({"README.md": "# demo\n"})
    code, log, summary, _ = run_action(
        root, AUDIT_FAIL_ON="none", AUDIT_PROFILE="starter"
    )
    assert code == 0
    assert "Profile **starter**" in summary
    assert "::error" not in log


@pytest.mark.parametrize(
    "inputs",
    [
        {"AUDIT_PATH": "--write-baseline"},
        {"AUDIT_PATH": ". --write-baseline"},
        {"AUDIT_PATH": "$(touch made)"},
        {"AUDIT_PROFILE": "core --write-baseline"},
        {"AUDIT_PROFILE": "core; touch made"},
        {"AUDIT_FAIL_ON": "must --write-baseline"},
        {"AUDIT_FAIL_ON": "`touch made`"},
        {"AUDIT_COMMITS_SINCE": "--output=made"},
        {"AUDIT_COMMITS_SINCE": "origin/main; touch made"},
        {"AUDIT_COMMITS_SINCE": "origin/main"},
    ],
)
def test_an_input_is_neither_a_command_nor_another_option(
    make_repo, run_action, inputs
):
    root = make_repo({"README.md": "# demo\n"})
    code, log, _, _ = run_action(root, **inputs)
    assert code == 2
    assert "::error title=repo-kanon::The audit did not run" in log
    assert sorted(path.name for path in root.iterdir()) == [".git", "README.md"]


def commands(log: str) -> list[str]:
    """The lines of a log that the runner reads as commands: it trims them first."""
    found: list[str] = []
    stop = ""
    for line in log.splitlines():
        if stop:
            stop = "" if line == f"::{stop}::" else stop
        elif line.startswith("::stop-commands::"):
            stop = line.removeprefix("::stop-commands::")
            assert re.fullmatch(r"[0-9a-f]{32}", stop)
        elif line.lstrip().startswith(("::", "##[")):
            found.append(line)
    assert not stop
    return found


DID_NOT_RUN = "::error title=repo-kanon::The audit did not run: the lines above say why"


def test_the_report_cannot_give_commands_to_the_runner(make_repo, run_action):
    """GitHub reads the lines of a log that start with `::`: they are switched off first."""
    code, log, _, _ = run_action(make_repo({"README.md": "# demo\n"}))
    assert code == 1
    start = log.index("::stop-commands::")
    word = log[start:].split("\n", 1)[0].removeprefix("::stop-commands::")
    assert start < log.index("repo-kanon audit of") < log.index(f"\n::{word}::\n")
    assert [line.split("::")[1] for line in commands(log)] == ["error title=repo-kanon"]


@pytest.mark.skipif(
    sys.version_info < (3, 11), reason="the key is read with tomllib only"
)
def test_an_error_cannot_give_commands_to_the_runner(make_repo, run_action):
    """The errors quote .kanon.toml, which a pull request can write.

    The next test gives every Python an audit that writes such errors.
    """
    root = make_repo({".kanon.toml": '"x\\n::warning::taken" = 1\n'})
    code, log, _, _ = run_action(root)
    assert code == 2
    assert "taken" in log
    assert commands(log) == [DID_NOT_RUN]


def test_all_the_audit_writes_is_inside_the_block(make_repo, run_action, tmp_path):
    """Whatever the audit prints, and where: a traceback also quotes what it read."""
    script = tmp_path / "action" / "skills" / "repo-kanon" / "scripts" / "audit.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import sys\n"
        "sys.stdout.write('::warning::out')\n"
        "sys.stderr.write('::warning::err\\n  ::error::err\\n##[error]err')\n"
        "sys.exit(2)\n",
        encoding="utf-8",
    )
    code, log, _, _ = run_action(
        make_repo({}), GITHUB_ACTION_PATH=str(tmp_path / "action")
    )
    assert code == 2
    assert "::warning::out::warning::err\n  ::error::err\n##[error]err\n" in log
    assert commands(log) == [DID_NOT_RUN]


def test_the_report_is_utf_8_whatever_the_machine_writes(make_repo, run_action):
    """On Windows a redirected Python writes the code page, and -I leaves PYTHONUTF8 out."""
    _, log, summary, _ = run_action(
        make_repo({"README.md": "# demo\n"}), LC_ALL="en_US.ISO8859-1"
    )
    assert "✗ fail" in summary
    assert "\\u2717" not in log


def test_the_audit_imports_nothing_from_the_repository(make_repo, run_action):
    """`python -c` has the current folder first in its path: -I leaves it out."""
    taken = "raise SystemExit('taken')\n"
    names = ("secrets.py", "json.py", "kanon_reader.py", "tools/kanon_reader.py")
    root = make_repo({**dict.fromkeys(names, taken), "README.md": "# demo\n"})
    code, log, _, _ = run_action(root)
    assert code == 1
    assert "taken" not in log
    assert [line.split("::")[1] for line in commands(log)] == ["error title=repo-kanon"]
