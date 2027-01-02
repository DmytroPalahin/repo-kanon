"""audit.py from the command line: options, reports and exit codes."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import audit

STRICT_RULES = sum(rule.profile == "strict" for rule in audit.RULES)
STARTER_RULES = sum(rule.profile == "starter" for rule in audit.RULES)


def run(capsys, *argv: str) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of audit.main."""
    code = audit.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def results_of(capsys, *argv: str) -> dict[str, tuple[str, str]]:
    """{rule id: (status, detail)} of a JSON report."""
    code, out, _ = run(capsys, *argv, "--json")
    assert code == 0
    return {
        item["id"]: (item["status"], item["detail"])
        for item in json.loads(out)["results"]
    }


# --------------------------------------------------------------------------- exit codes


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        pytest.param([], 0, id="no --fail-on"),
        pytest.param(["--fail-on", "none"], 0, id="none"),
        pytest.param(["--fail-on", "must,should"], 0, id="must and should hold"),
        pytest.param(["--fail-on", "nice"], 1, id="SEC-08 is nice"),
        pytest.param(["--fail-on", "must, nice"], 1, id="spaces around the levels"),
        pytest.param(["--profile", "strict", "--fail-on", "must"], 0, id="strict must"),
        pytest.param(
            ["--profile", "strict", "--fail-on", "should"], 1, id="FLOW-07 is should"
        ),
    ],
)
def test_fail_on_exits_with_1_when_a_rule_of_that_level_fails(
    capsys, model_root, argv, code
):
    assert run(capsys, str(model_root), *argv)[0] == code


def test_fail_on_an_unknown_level_exits_with_2(capsys, model_root):
    code, out, err = run(capsys, str(model_root), "--fail-on", "must,urgent")
    assert code == 2
    assert err == "error: unknown level urgent in --fail-on\n"
    assert out == ""  # refused before any check runs


def test_unknown_names_in_only_and_skip_exit_with_2(capsys, model_root):
    code, out, err = run(capsys, str(model_root), "--only", "ci,CI-99", "--skip", "ci")
    assert code == 2
    assert out == ""
    assert err == (
        "error: unknown section or rule ci-99 in --only\n"
        "error: unknown rule ci in --skip\n"
    )


def test_only_a_strict_rule_in_the_core_profile_warns(capsys, model_root):
    code, _, err = run(
        capsys, str(model_root), "--profile", "core", "--only", "FLOW-07"
    )
    assert code == 0
    assert err == (
        "warning: FLOW-07 belong to the strict profile and are not checked: "
        "add --profile strict\n"
    )


def test_a_path_that_is_not_a_folder_exits_with_2(capsys, tmp_path):
    missing = tmp_path / "missing"
    code, out, err = run(capsys, str(missing))
    assert code == 2
    assert out == ""
    assert err == f"error: {missing} is not a folder\n"


def test_an_unknown_profile_is_refused_by_argparse(capsys, model_root):
    with pytest.raises(SystemExit, match="2"):
        audit.main([str(model_root), "--profile", "lenient"])
    assert "invalid choice: 'lenient'" in capsys.readouterr().err


# --------------------------------------------------------------------------- reports


def test_the_json_report(capsys, model_root):
    code, out, _ = run(capsys, str(model_root), "--json")
    assert code == 0
    data = json.loads(out)
    assert list(data) == [
        "tool",
        "version",
        "root",
        "profile",
        "github",
        "counts",
        "excluded",
        "unreadable",
        "packages",
        "manifests_not_read",
        "osps_baseline",
        "results",
    ]
    assert (data["packages"], data["manifests_not_read"]) == (
        [
            {
                "path": ".",
                "kind": "python",
                "name": "demo",
                "version": "0.1.0",
                "builds_package": False,
                "workspace": "",
            }
        ],
        0,
    )
    assert data["tool"] == "repo-kanon audit"
    assert data["version"] == audit.VERSION
    assert Path(data["root"]) == model_root.resolve()
    assert (data["profile"], data["github"], data["unreadable"]) == ("core", None, {})
    assert list(data["counts"]) == ["fail", "known", "pass", "manual", "skip"]
    assert (
        sum(data["counts"].values())
        == len(data["results"])
        == len(audit.RULES) - STRICT_RULES
    )
    first = data["results"][0]
    assert first == {
        "id": "LAY-01",
        "title": first["title"],
        "level": "should",
        "profile": "core",
        "section": "structure",
        "status": "pass",
        "detail": first["detail"],
    }


def test_the_strict_profile_checks_every_rule(capsys, model_root):
    code, out, _ = run(capsys, str(model_root), "--json", "--profile", "strict")
    data = json.loads(out)
    assert code == 0
    assert len(data["results"]) == len(audit.RULES)
    assert data["counts"] == {
        "fail": 2,
        "known": 0,
        "pass": 74,
        "manual": 26,
        "skip": 21,
    }
    failing = sorted(item["id"] for item in data["results"] if item["status"] == "fail")
    assert failing == ["FLOW-07", "SEC-08"]


def test_the_markdown_report(capsys, model_root):
    code, out, _ = run(capsys, str(model_root))
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "# repo-kanon audit of `demo`"
    assert lines[2].startswith("**")
    assert "must rules pass**" in lines[2]
    assert (
        lines[4]
        == f"Profile **core**, GitHub not read (add --github), audit {audit.VERSION}."
    )
    assert f"Not checked: {STRICT_RULES} rules of strict (--profile)." in lines
    assert out.count(audit.PAGES) == 1  # said once: a link in each row is text to read
    assert "## Do first" in lines
    assert any(line.startswith("1. **SEC-08** (nice) ") for line in lines)
    assert "## Structure (references/structure.md)" in lines
    assert "| Rule | Level | Status | Detail |" in lines
    assert "## Files the audit could not read" not in out
    assert out.endswith("\n")


def test_the_strict_report_hides_no_rule(capsys, model_root):
    _, out, _ = run(capsys, str(model_root), "--profile", "strict")
    assert "Not checked" not in out


def test_the_starter_profile_checks_its_rules_and_counts_the_others(capsys, model_root):
    code, out, _ = run(capsys, str(model_root), "--profile", "starter")
    assert code == 0
    core = len(audit.RULES) - STRICT_RULES - STARTER_RULES
    assert (
        f"Not checked: {core} rules of core and {STRICT_RULES} rules of strict (--profile)."
        in out.splitlines()
    )
    _, out, _ = run(capsys, str(model_root), "--profile", "starter", "--json")
    assert len(json.loads(out)["results"]) == STARTER_RULES


def test_a_rule_of_a_larger_profile_is_named(capsys, model_root):
    argv = ("--profile", "starter", "--only", "CI-05,FLOW-05,CI-09")
    code, out, err = run(capsys, str(model_root), *argv)
    assert code == 0
    assert "| CI-09 " in out
    assert err == (
        "warning: CI-05 belong to the core profile and are not checked: add --profile core\n"
        "warning: FLOW-05 belong to the strict profile and are not checked: add --profile strict\n"
    )


HINT = f"`--profile starter` holds the {STARTER_RULES} rules to begin with."


def test_the_report_proposes_starter_to_a_small_project(capsys, make_repo):
    root = str(make_repo({"main.py": "print()\n"}))
    assert f"This project has 1 file(s): {HINT}" in run(capsys, root)[1].splitlines()
    # who names a profile, or one rule, has chosen
    assert HINT not in run(capsys, root, "--profile", "core")[1]
    assert HINT not in run(capsys, root, "--only", "LAY-01")[1]


def test_the_report_proposes_starter_to_a_person_alone(capsys, make_repo, git):
    files = {f"docs/{number}.md": "# Page\n" for number in range(30)}
    root = make_repo(files, message="📝 docs: add pages")
    out = run(capsys, str(root))[1]
    assert f"One person commits to this project: {HINT}" in out.splitlines()
    commit = ("commit", "--allow-empty", "--message", "work")
    git(root, "-c", "user.name=dependabot[bot]", "-c", "user.email=bot@x.test", *commit)
    git(root, "-c", "user.name=The Same Person", *commit)
    assert HINT in run(capsys, str(root))[1]
    git(root, "-c", "user.name=Another", "-c", "user.email=another@x.test", *commit)
    assert HINT not in run(capsys, str(root))[1]


def test_the_report_lists_the_must_before_the_nice(capsys, make_repo):
    root = make_repo({"main.py": "print()\n"})
    _, out, _ = run(capsys, str(root), "--only", "LAY-01,SEC-08")
    urgent = [line for line in out.splitlines() if line.startswith(("1. **", "2. **"))]
    assert [line.split("**")[1] for line in urgent] == ["LAY-01", "SEC-08"]


def test_a_pipe_in_a_detail_does_not_break_the_table(make_repo, repo_of):
    rule = next(rule for rule in audit.RULES if rule.rule_id == "LAY-01")
    result = audit.Result(rule=rule, status="fail", detail="a | b\nc")
    report = audit.markdown_report(repo_of(make_repo({})), [result])
    assert "| a \\| b c |" in report


# --------------------------------------------------------------------------- --only, --skip, --exclude


@pytest.mark.parametrize(
    ("only", "prefixes"),
    [
        pytest.param("ci", {"CI"}, id="a section by its prefix"),
        pytest.param("security", {"SEC"}, id="a section by its file"),
        pytest.param("GitHub settings", {"GH"}, id="a section by its title"),
        pytest.param("DOC-06", {"DOC"}, id="a rule"),
        pytest.param("doc-06, qa", {"DOC", "QA"}, id="a list, in any case"),
    ],
)
def test_only_selects_sections_and_rules(capsys, model_root, only, prefixes):
    results = results_of(capsys, str(model_root), "--profile", "strict", "--only", only)
    assert {rule.split("-")[0] for rule in results} == prefixes


def test_only_a_rule_selects_that_rule(capsys, model_root):
    assert list(results_of(capsys, str(model_root), "--only", "DOC-06")) == ["DOC-06"]


def test_only_repeated_keeps_every_value(capsys, model_root):
    results = results_of(
        capsys, str(model_root), "--only", "DOC-06", "--only", "LAY-01,LAY-02"
    )
    assert sorted(results) == ["DOC-06", "LAY-01", "LAY-02"]


def test_skip_keeps_the_rule_in_the_report_without_checking_it(capsys, model_root):
    results = results_of(
        capsys, str(model_root), "--only", "structure", "--skip", "lay-01, LAY-02"
    )
    nothing = ("skip", "left out: no reason given")
    assert results["LAY-01"] == results["LAY-02"] == nothing
    assert results["LAY-03"][0] == "pass"


def test_skip_shows_the_reason_and_may_be_repeated(capsys, model_root):
    argv = (
        str(model_root),
        "--only",
        "structure",
        "--skip",
        "LAY-01: a flat layout, by choice",
        "--skip",
        "LAY-02",
    )
    results = results_of(capsys, *argv)
    assert results["LAY-01"] == (
        "skip",
        "left out: a flat layout, by choice",
    )
    assert results["LAY-02"][1] == "left out: no reason given"
    code, out, _ = run(capsys, *argv)
    assert code == 0
    assert "Left out: LAY-01, LAY-02." in out
    assert "| - skip | left out: a flat layout, by choice |" in out


def test_skip_does_not_bring_back_a_rule_that_only_leaves_out(capsys, model_root):
    results = results_of(
        capsys, str(model_root), "--only", "LAY-01", "--skip", "DOC-06: later"
    )
    assert list(results) == ["LAY-01"]


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["--exclude", "main.py", "--exclude", "app.py"], id="repeated"),
        pytest.param(["--exclude", "main.py, app.py"], id="comma-separated"),
        pytest.param(
            ["--exclude", "main.py", "--exclude", "app.py,"],
            id="both, with an empty item",
        ),
    ],
)
def test_exclude_keeps_every_value(capsys, make_repo, argv):
    root = make_repo({"main.py": "", "app.py": "", "src/demo/a.py": ""})
    assert results_of(capsys, str(root), "--only", "LAY-01") == {
        "LAY-01": (
            "fail",
            "code at the root: app.py; main.py; move it under src/, tools/ or scripts/",
        )
    }
    assert results_of(capsys, str(root), "--only", "LAY-01", *argv) == {
        "LAY-01": ("pass", "top-level folders: src/")
    }


def test_exclude_keeps_the_last_value_alone_out(capsys, make_repo):
    root = make_repo({"main.py": "", "app.py": ""})
    results = results_of(capsys, str(root), "--only", "LAY-01", "--exclude", "app.py")
    assert results == {
        "LAY-01": (
            "fail",
            "code at the root: main.py; move it under src/, tools/ or scripts/",
        )
    }


# --------------------------------------------------------------------------- the folder and GitHub


def test_a_subfolder_is_audited_from_the_root_of_its_repository(capsys, model_root):
    code, out, _ = run(
        capsys, str(model_root / "src" / "demo"), "--json", "--only", "LAY-01"
    )
    assert code == 0
    assert Path(json.loads(out)["root"]) == model_root.resolve()


def test_a_folder_outside_git_is_audited_as_it_is(capsys, make_repo):
    root = make_repo({"main.py": ""}, git=False)
    results = results_of(capsys, str(root), "--only", "LAY-01,FLOW-04")
    assert results["LAY-01"][0] == "fail"
    assert results["FLOW-04"][0] in ("skip", "fail")


def test_commits_since_is_given_to_the_rules_of_the_history(capsys, model_root):
    results = results_of(
        capsys, str(model_root), "--only", "FLOW-04", "--commits-since", "HEAD"
    )
    assert results["FLOW-04"][0] == "pass"


@pytest.mark.parametrize("revision", ["origin/main", "--output=made", "-n1"])
def test_commits_since_names_a_commit_of_the_repository(capsys, make_repo, revision):
    """An unknown revision read no commit and said nothing; an option went to git."""
    root = make_repo({"README.md": "# demo\n"}, message="✨ feat: start the demo")
    before = sorted(path.name for path in root.iterdir())
    code, out, err = run(capsys, str(root), f"--commits-since={revision}")
    assert (code, out) == (2, "")
    assert err == (
        f"error: --commits-since: {revision} is no commit here; in CI, fetch-depth: 0\n"
    )
    assert sorted(path.name for path in root.iterdir()) == before


def test_commits_since_is_not_asked_of_a_folder_without_git(capsys, make_repo):
    root = make_repo({"README.md": "# demo\n"}, git=False)
    assert run(capsys, str(root), "--commits-since", "origin/main")[0] == 0


def test_github_auto_without_gh_warns_and_reads_no_setting(capsys, model_root):
    code, out, err = run(capsys, str(model_root), "--github", "--only", "GH-03")
    assert code == 0
    assert (
        err == "warning: gh does not see a GitHub repository here; GitHub is not read\n"
    )
    assert "GitHub not read (add --github)" in out


@pytest.mark.parametrize(
    "name",
    [
        *(".", "..", "./app", "../app", "/work/app", "app", "owner/", "owner/.."),
        *("a/b/c", "https://github.com/owner/demo", "owner/demo --json"),
    ],
)
def test_a_path_after_github_is_not_taken_for_a_repository(
    capsys, monkeypatch, model_root, name
):
    # the line to copy names the file that was started
    monkeypatch.setattr("sys.argv", ["/work/repo-kanon.pyz"])
    code, out, err = run(capsys, str(model_root), "--github", name)
    assert (code, out) == (2, "")
    assert err == (
        f"error: --github takes OWNER/REPO, not {name}; the path of a folder goes before it: "
        "repo-kanon.pyz FOLDER --github\n"
    )


@pytest.mark.parametrize("name", ["owner/demo", "Some-One/.github", "a_b/x.y-z_1"])
def test_the_names_github_allows_are_taken(capsys, model_root, name):
    code, out, err = run(capsys, str(model_root), "--github", name, "--only", "GH-07")
    assert code == 0
    # no gh in the tests: the report and the errors both say that nothing was read
    assert f"GitHub `{name}` not read, audit" in out
    assert err == (
        f"warning: GitHub shows no repository {name} to this account (gh auth status); "
        "its settings are not read\n"
    )


def test_github_named_without_gh_reports_what_gh_did_not_answer(capsys, model_root):
    code, out, _ = run(
        capsys,
        str(model_root),
        "--json",
        "--github",
        "owner/demo",
        "--only",
        "GH-03,GH-10",
    )
    assert code == 0
    data = json.loads(out)
    assert data["github"] == "owner/demo"
    details = {item["id"]: (item["status"], item["detail"]) for item in data["results"]}
    # the rules that read the repository itself say that GitHub did not answer
    assert details["GH-03"] == (
        "manual",
        (
            "GitHub did not answer for the repository: check gh auth status, "
            "and that the account can see it"
        ),
    )
    assert details["GH-10"] == (
        "manual",
        "GitHub answered nothing to actions/permissions/workflow: gh is not installed",
    )


def test_gh_07_is_manual_when_gh_does_not_answer(capsys, model_root):
    results = results_of(
        capsys, str(model_root), "--github", "owner/demo", "--only", "GH-07"
    )
    assert results["GH-07"][0] == "manual"


def test_the_script_runs_as_a_program(project, model_root):
    """python3 audit.py, as the skill runs it: standard library only."""
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(project / "skills/repo-kanon/scripts/audit.py"),
            str(model_root),
            "--only",
            "LAY-01",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "| LAY-01 " in result.stdout


NO_READER = (
    "error: kanon_reader.py of the same release of repo-kanon has to be next to "
    "kanon_audit.py: copy the two files together\n"
)


@pytest.fixture
def copied(project, tmp_path):
    """copied(*options): the audit as a project carries it, run on the model; its folder."""
    tools = tmp_path / "tools"
    tools.mkdir()
    scripts = project / "skills/repo-kanon/scripts"
    shutil.copy(scripts / "audit.py", tools / "kanon_audit.py")
    shutil.copy(scripts / "kanon_reader.py", tools)
    # nothing of the machine that runs the tests decides where Python keeps what it compiles
    env = {name: value for name, value in os.environ.items() if "PYTHON" not in name}

    def run(*options: str, on: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, *options, str(tools / "kanon_audit.py"), str(on)],
            capture_output=True,
            encoding="utf-8",
            env=env,
            cwd=on,
            check=False,
        )

    return tools, run


@pytest.mark.parametrize(
    "options", [["-I"], []], ids=["as the action", "as make audit"]
)
def test_a_copy_finds_its_other_half_and_leaves_nothing_behind(
    copied, model_root, options
):
    """-I leaves the folder of a script out of the path; the audit writes only its baseline."""
    tools, run = copied
    result = run(*options, on=model_root)
    assert result.returncode == 0, result.stderr
    assert "| LAY-01 " in result.stdout
    assert sorted(path.name for path in tools.iterdir()) == [
        "kanon_audit.py",
        "kanon_reader.py",
    ]


@pytest.mark.parametrize(
    "reader",
    [None, "PASS = 'pass'\n"],
    ids=["missing", "of another release"],
)
def test_a_copy_without_its_other_half_says_what_to_do(copied, model_root, reader):
    tools, run = copied
    (tools / "kanon_reader.py").unlink()
    if reader:
        (tools / "kanon_reader.py").write_text(reader, encoding="utf-8")
    result = run("-I", on=model_root)
    assert (result.returncode, result.stdout, result.stderr) == (2, "", NO_READER)


def test_an_error_inside_the_other_half_is_not_hidden(copied, model_root):
    """Only its absence has a message of its own: another fault shows where it is."""
    tools, run = copied
    (tools / "kanon_reader.py").write_text("import no_such_module\n", encoding="utf-8")
    result = run("-I", on=model_root)
    assert result.returncode == 1
    assert "No module named 'no_such_module'" in result.stderr
