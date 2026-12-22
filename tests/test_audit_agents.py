"""The rules about AI: agents in workflows, the policy, the files that steer agents."""

from __future__ import annotations

import textwrap

import pytest

CLAUDE = "anthropics/claude-code-action@v1"
GEMINI = "google-github-actions/run-gemini-cli@v0"
MEMBERS = 'contains(fromJSON(\'["OWNER", "MEMBER"]\'), github.event.comment.author_association)'


def agent(
    uses: str = CLAUDE,
    options: str = "",
    *,
    on: str = "issues",
    job: str = "",
    permissions: str = "{contents: read, issues: write}",
) -> dict[str, str]:
    """A workflow whose only job runs an agent."""
    lines = (
        ["on:", *textwrap.indent(on, "  ").splitlines()] if ":" in on else [f"on: {on}"]
    )
    lines += ["jobs:", "  answer:"]
    lines += [f"    permissions: {permissions}"] if permissions else []
    lines += textwrap.indent(job, "    ").splitlines()
    lines += ["    steps:", f"      - uses: {uses}", "        with:"]
    lines += textwrap.indent(options or "model: any", "          ").splitlines()
    return {".github/workflows/agent.yml": "\n".join(lines) + "\n"}


OPEN = 'allowed_non_write_users: "*"'
ANY_COMMAND = f'{OPEN}\nclaude_args: --allowedTools "Bash,Read"'


# --------------------------------------------------------------------------- DOC-18


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("We accept AI-generated code that you have tested.", "pass"),
        ("Say when you worked with an LLM.", "pass"),
        ("The use of AI\nis not allowed here.", "pass"),
        ("The AI SDK has three packages.", "fail"),
        ("We aim for a maintainable library.", "fail"),
    ],
)
def test_doc_18_reads_a_policy_and_not_a_product(make_repo, outcome, text, status):
    root = make_repo({"CONTRIBUTING.md": f"# Contributing\n\n{text}\n"})
    assert outcome(root, "DOC-18")[0] == status


@pytest.mark.parametrize("name", ["AI_POLICY.md", ".github/ai-usage-policy.md"])
def test_doc_18_accepts_a_file_of_its_own(make_repo, outcome, name):
    root = make_repo({name: "# AI\n", "CONTRIBUTING.md": "# Contributing\n"})
    assert outcome(root, "DOC-18") == ("pass", name)
