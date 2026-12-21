"""The Repo of audit.py: the files it reads, what it cannot read, and the catalogue of rules."""

from __future__ import annotations

import json
import sys

import pytest

import audit

# --------------------------------------------------------------------------- the catalogue


def test_the_catalogue_holds_108_rules_with_unique_ids():
    ids = [rule.rule_id for rule in audit.RULES]
    assert len(ids) == 117
    assert len(set(ids)) == 117


def test_every_rule_has_a_known_level_profile_and_section():
    for rule in audit.RULES:
        assert rule.level in audit.LEVELS, rule
        assert rule.profile in ("core", "strict"), rule
        assert rule.prefix in audit.SECTIONS, rule


def test_every_rule_has_a_check_or_a_note_for_people():
    without = {rule.rule_id for rule in audit.RULES} - set(audit.CHECKS)
    assert without == set(audit.MANUAL_NOTES) == {"TST-05", "FLOW-06"}
    assert set(audit.CHECKS) <= {rule.rule_id for rule in audit.RULES}


def test_a_check_that_raises_is_reported_for_people(make_repo, repo_of, monkeypatch):
    def broken(repo):
        raise KeyError("x")

    monkeypatch.setitem(audit.CHECKS, "LAY-01", broken)
    rule = next(rule for rule in audit.RULES if rule.rule_id == "LAY-01")
    results = audit.run_checks(repo_of(make_repo({"a": "x"})), [rule])
    assert [(result.status, result.detail) for result in results] == [
        ("manual", "the check could not run: KeyError('x')")
    ]


def test_a_rule_without_a_check_is_manual_with_its_note(make_repo, repo_of):
    rule = next(rule for rule in audit.RULES if rule.rule_id == "TST-05")
    [result] = audit.run_checks(repo_of(make_repo({"a": "x"})), [rule])
    assert result.status == "manual"
    assert result.detail == audit.MANUAL_NOTES["TST-05"]


# --------------------------------------------------------------------------- files


def test_files_are_tracked_or_new_and_not_ignored(make_repo, repo_of):
    root = make_repo(
        {
            ".gitignore": "build/\n*.log\n",
            "src/a.py": "",
            "build/out.txt": "",
            "debug.log": "",
        }
    )
    assert repo_of(root).files == [".gitignore", "src/a.py"]


def test_files_without_git_are_every_file_but_git(tmp_path, repo_of):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/config").write_text("", encoding="utf-8")
    repo = repo_of(tmp_path)
    assert repo.is_git is False
    assert repo.files == ["src/a.py"]
    assert repo.folders == frozenset({"src"})


@pytest.mark.parametrize(
    ("exclude", "expected"),
    [
        ((), ["README.md", "docs/a.md", "skills/x/assets/b.md"]),
        (("skills/*/assets/*",), ["README.md", "docs/a.md"]),
        (("*.md",), []),
        (("docs/*", "README.md"), ["skills/x/assets/b.md"]),
    ],
)
def test_exclude_leaves_out_globs_where_a_star_crosses_folders(
    make_repo, repo_of, exclude, expected
):
    root = make_repo({"README.md": "", "docs/a.md": "", "skills/x/assets/b.md": ""})
    assert repo_of(root, exclude=exclude).files == expected


def test_text_files_leave_out_binary_and_large_files(make_repo, repo_of):
    root = make_repo(
        {
            "a.txt": "text",
            "logo.png": b"\x89PNG\0\0",
            "big.txt": "x" * (audit.MAX_FILE + 1),
        }
    )
    assert repo_of(root).text_files == ["a.txt"]


def test_read_returns_an_empty_text_for_a_missing_file(make_repo, repo_of):
    repo = repo_of(make_repo({"a.txt": "é"}))
    assert repo.read("a.txt") == "é"
    assert repo.read("missing.txt") == ""
    assert repo.read(None) == ""
    assert repo.has("missing.txt", "a.txt") == "a.txt"
    assert repo.has("missing.txt") is None


def test_read_replaces_bytes_that_are_not_utf_8(make_repo, repo_of):
    repo = repo_of(make_repo({"latin.txt": b"caf\xe9"}))
    assert repo.read("latin.txt") == "caf\ufffd"


# --------------------------------------------------------------------------- unreadable files


def test_invalid_package_json_is_listed_as_unreadable(make_repo, repo_of):
    repo = repo_of(make_repo({"package.json": "{not json"}))
    assert repo.package_json == {}
    assert list(repo.unreadable) == ["package.json"]
    assert repo.unreadable["package.json"].startswith("not valid JSON: ")


def test_invalid_ruleset_is_listed_as_unreadable(make_repo, outcome, repo_of):
    root = make_repo({".github/rulesets/main.json": "{\n  'name': 'main'\n}\n"})
    repo = repo_of(root)
    audit.CHECKS["GH-04"](repo)
    assert ".github/rulesets/main.json" in repo.unreadable


@pytest.mark.skipif(
    sys.version_info < (3, 11), reason="tomllib reads TOML from Python 3.11"
)
def test_invalid_pyproject_is_listed_as_unreadable(make_repo, repo_of):
    repo = repo_of(make_repo({"pyproject.toml": "[project\nname = 'x'\n"}))
    assert repo.pyproject == {}
    assert repo.unreadable["pyproject.toml"].startswith("not valid TOML: ")


@pytest.mark.skipif(
    sys.version_info >= (3, 11), reason="the fallback reads TOML before 3.11"
)
def test_before_python_3_11_an_invalid_pyproject_goes_unnoticed(make_repo, repo_of):
    repo = repo_of(make_repo({"pyproject.toml": "[project\nname = 'x'\n"}))
    assert isinstance(repo.pyproject, dict)
    assert repo.unreadable == {}


def test_the_report_names_the_files_it_could_not_read(make_repo, repo_of):
    repo = repo_of(make_repo({"package.json": "[1,"}))
    results = audit.run_checks(repo, audit.RULES)
    report = audit.markdown_report(repo, results, hidden=0)
    assert (
        "## Files the audit could not read\n\n- `package.json` is not valid JSON: "
        in report
    )
    assert (
        "Fix them first: every rule that reads them reports what it cannot see."
        in report
    )
    data = json.loads(audit.json_report(repo, results))
    assert list(data["unreadable"]) == ["package.json"]


# --------------------------------------------------------------------------- the stack


@pytest.mark.parametrize(
    ("files", "python", "node", "builds", "runnable"),
    [
        ({"pyproject.toml": "[project]\nname = 'x'\n"}, True, False, False, False),
        (
            {"pyproject.toml": "[build-system]\n[project]\nname = 'x'\n"},
            True,
            False,
            True,
            True,
        ),
        (
            {"pyproject.toml": "[project.scripts]\nx = 'x:main'\n"},
            True,
            False,
            False,
            True,
        ),
        ({"requirements.txt": ""}, True, False, False, False),
        ({"package.json": "{}"}, False, True, True, True),
        ({"package.json": '{"private": true}'}, False, True, False, False),
        (
            {"package.json": '{"private": true, "scripts": {"start": "node ."}}'},
            False,
            True,
            False,
            True,
        ),
        (
            {"package.json": '{"private": true, "bin": "cli.js"}'},
            False,
            True,
            False,
            True,
        ),
        ({"README.md": ""}, False, False, False, False),
    ],
)
def test_the_stack_of_the_project(
    make_repo, repo_of, files, python, node, builds, runnable
):
    repo = repo_of(make_repo(files))
    assert (repo.python, repo.node, repo.builds_package, repo.runnable) == (
        python,
        node,
        builds,
        runnable,
    )
    assert repo.holds_code is (python or node)


@pytest.mark.parametrize(
    ("files", "version"),
    [
        ({"pyproject.toml": '[project]\nversion = "1.2.3"\n'}, "1.2.3"),
        ({"pyproject.toml": "[project]\n"}, None),
        ({"package.json": '{"version": "4.5.6"}'}, "4.5.6"),
        ({"package.json": "{}"}, None),
    ],
)
def test_the_version_of_the_manifest(make_repo, repo_of, files, version):
    assert repo_of(make_repo(files)).version == version


def test_test_files_leave_out_vendored_code(make_repo, repo_of):
    root = make_repo(
        {
            "tests/test_a.py": "",
            "src/b.test.ts": "",
            "node_modules/x/test_c.py": "",
            "src/a.py": "",
        }
    )
    assert repo_of(root).test_files == ["src/b.test.ts", "tests/test_a.py"]


def test_the_release_workflow_is_release_yml_or_one_a_tag_starts(make_repo, repo_of):
    root = make_repo(
        {".github/workflows/publish.yml": "on:\n  push:\n    tags: [v*]\n"}
    )
    assert repo_of(root).release_workflow == ".github/workflows/publish.yml"
    root = make_repo({".github/workflows/publish.yml": "on: push\n"})
    assert repo_of(root).release_workflow is None


def test_publishing_jobs(make_repo, repo_of):
    workflow = "on: push\njobs:\n  a:\n    steps:\n      - run: npm publish\n  b:\n    steps:\n      - run: echo\n"
    repo = repo_of(make_repo({".github/workflows/x.yml": workflow}))
    assert [(name, job_id) for name, job_id, _ in repo.publishes] == [
        (".github/workflows/x.yml", "a")
    ]


def test_ci_commands_hold_the_recipes_of_the_make_targets(make_repo, repo_of):
    files = {
        "Makefile": "check: lint\n\techo check\nlint:\n\truff check\nother:\n\tnever\n",
        ".github/workflows/ci.yml": "on: push\njobs:\n  a:\n    steps:\n      - run: make check\n",
    }
    commands = repo_of(make_repo(files)).ci_commands.splitlines()
    assert commands == ["make check", "echo check", "ruff check"]


def test_the_audit_in_ci(make_repo, repo_of):
    files = {
        "Makefile": "audit:\n\tpython3 skills/repo-kanon/scripts/audit.py .\n",
        ".github/workflows/ci.yml": "on: push\njobs:\n  a:\n    steps:\n      - run: make audit\n",
    }
    assert repo_of(make_repo(files)).audit_in_ci is True
    files["Makefile"] = "audit:\n\techo\n"
    assert repo_of(make_repo(files)).audit_in_ci is False


def test_env_names_are_read_from_the_code_only(make_repo, repo_of):
    root = make_repo(
        {
            "src/app.py": 'A = os.environ["APP_KEY"]\nB = os.getenv("APP_MODE")\n',
            "src/web.ts": "const c = process.env.WEB_PORT;\n",
            "tests/test_a.py": 'os.environ["TEST_ONLY"]\n',
        }
    )
    assert repo_of(root).env_names == {"APP_KEY", "APP_MODE", "WEB_PORT"}


@pytest.mark.parametrize(
    "code",
    [
        "x = os.environ.copy()\nx['PORT']\n",
        "child = dict(os.environ.copy())\n",
    ],
)
def test_a_copy_of_the_environment_counts_as_a_read(make_repo, repo_of, code):
    """A copy may be read afterwards: LAY-07 asks for a check by hand, it does not skip."""
    assert repo_of(make_repo({"src/app.py": code})).reads_environment is True
