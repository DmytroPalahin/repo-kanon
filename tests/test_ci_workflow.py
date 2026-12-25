"""The CI job is the only check that a merge and a release look at: its script is tried here.

A machine of macOS that died is replaced once. A test that failed is never repeated, and no
other job may be skipped, cancelled or failed.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

import kanon_reader

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def jobs(name: str) -> dict[str, kanon_reader.Data]:
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    return kanon_reader.jobs_of(
        kanon_reader.as_dict(kanon_reader.YamlReader(text).document())
    )


@pytest.mark.skipif(not shutil.which("jq"), reason="the script of the job needs jq")
@pytest.mark.parametrize(
    ("changed", "passes"),
    [
        ({}, True),
        ({"test-macos": "cancelled", "test-macos-again": "success"}, True),
        ({"test-macos": "cancelled", "test-macos-again": "failure"}, False),
        ({"test-macos": "cancelled", "test-macos-again": "cancelled"}, False),
        ({"test-macos": "cancelled"}, False),
        ({"test-macos": "failure"}, False),
        ({"test-macos": "skipped"}, False),
        ({"lint": "failure"}, False),
        ({"dependencies": "skipped"}, False),
        ({"test": "cancelled", "test-macos-again": "success"}, False),
    ],
)
def test_the_ci_job_passes_when_every_job_did(tmp_path, changed, passes):
    gate = jobs("ci.yml")["ci"]
    (script,) = [step["run"] for step in kanon_reader.dicts(gate["steps"])]
    results = dict.fromkeys(kanon_reader.texts(gate["needs"]), "success")
    results |= {"test-macos-again": "skipped"} | changed
    output = tmp_path / "output"
    run = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", str(script)],
        cwd=tmp_path,
        env={
            "PATH": str(Path(shutil.which("jq") or "").parent) + ":/usr/bin:/bin",
            "NEEDS": json.dumps({k: {"result": v} for k, v in results.items()}),
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (run.returncode == 0) is passes, run.stdout + run.stderr
    assert output.exists() is passes
    assert not passes or output.read_text(encoding="utf-8") == "passed=true\n"


def test_only_a_machine_that_died_is_replaced():
    first, again = (jobs("ci.yml")[name] for name in ("test-macos", "test-macos-again"))
    assert again["if"] == (
        "${{ !cancelled() && needs.test-macos.result == 'cancelled' }}"
    )
    assert first["steps"] == again["steps"] == jobs("ci.yml")["test"]["steps"]


def test_the_release_waits_for_the_word_of_the_ci_job():
    release = jobs("release.yml")["release"]
    assert release["needs"] == "checks"
    assert release["if"] == (
        "${{ !cancelled() && needs.checks.outputs.passed == 'true' }}"
    )
