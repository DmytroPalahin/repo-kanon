"""The rules about AI: agents in workflows, the policy, the files that steer agents."""

from __future__ import annotations

import textwrap

import pytest

import audit
import kanon_reader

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


# --------------------------------------------------------------------------- CI-15


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(agent(permissions="{contents: write}"), id="the action asks"),
        pytest.param(
            agent("openai/codex-action@v1", permissions="write-all"), id="Codex asks"
        ),
        pytest.param(agent(options=OPEN), id="open, and holds nothing"),
        pytest.param(
            agent(options=f"{OPEN}\nprompt: Label ${{{{ github.event.issue.title }}}}"),
            id="words of a stranger, and holds nothing",
        ),
        pytest.param(
            agent(
                options=f'{OPEN}\nclaude_args: --allowedTools "Bash(gh issue view:*)" --disallowedTools "Bash"'
            ),
            id="named commands only",
        ),
        pytest.param(
            agent(options=f"{OPEN}\nprompt: Use your Bash tool, allowed tools are few"),
            id="a prompt that speaks of Bash",
        ),
        pytest.param(
            agent(options=ANY_COMMAND, on="issues:\n  types: [labeled]"),
            id="a label starts it",
        ),
        pytest.param(
            agent(options=ANY_COMMAND, on="pull_request"), id="a fork gets nothing"
        ),
        pytest.param(
            agent(options=ANY_COMMAND, on="schedule"), id="the clock starts it"
        ),
        pytest.param(
            agent(GEMINI, permissions="write-all", job=f"if: {MEMBERS}"),
            id="members only",
        ),
        pytest.param(
            agent(GEMINI, permissions="write-all", job="if: github.actor == 'owner'"),
            id="one person",
        ),
        pytest.param(
            agent(
                GEMINI,
                on="workflow_run",
                permissions="write-all",
                job="if: github.event.workflow_run.pull_requests[0]",
            ),
            id="no pull request of a fork",
        ),
        pytest.param(
            {
                ".github/workflows/agent.yml": textwrap.dedent("""\
                    on: issue_comment
                    jobs:
                      ask:
                        steps:
                          - run: gh api repos/o/r/collaborators/$WHO/permission
                      answer:
                        needs: ask
                        steps:
                          - run: codex exec "$TASK"
                """)
            },
            id="a job before it asks",
        ),
    ],
)
def test_ci_15_passes_an_agent_that_strangers_cannot_misuse(make_repo, outcome, files):
    assert outcome(make_repo(files), "CI-15") == ("pass", "1 workflow(s) with an agent")


@pytest.mark.parametrize(
    ("files", "power"),
    [
        pytest.param(agent(options=ANY_COMMAND), "any command", id="Bash"),
        pytest.param(
            agent(options=OPEN, permissions="{contents: write}"),
            "contents: write",
            id="writes",
        ),
        pytest.param(
            agent(options=OPEN, permissions=""), "the default token", id="default"
        ),
        pytest.param(
            agent(options=f"{OPEN}\nnpm: ${{{{ secrets.NPM_TOKEN }}}}"),
            "NPM_TOKEN",
            id="secret",
        ),
        pytest.param(
            agent(options=OPEN, job="cache-mode: write"),
            "a cache it can write",
            id="cache",
        ),
        pytest.param(
            agent(GEMINI, permissions="{id-token: write}"),
            "id-token: write",
            id="nobody asks",
        ),
        pytest.param(
            agent(
                GEMINI,
                permissions="{contents: write}",
                job="if: github.actor != 'dependabot[bot]' && !contains('a', github.actor)",
            ),
            "contents: write",
            id="a bot is kept out, not a stranger",
        ),
        pytest.param(
            {
                ".github/workflows/agent.yml": textwrap.dedent("""\
                    on: issue_comment
                    permissions: {contents: read}
                    jobs:
                      answer:
                        steps:
                          - run: claude -p "$TASK" --dangerously-skip-permissions
                """)
            },
            "any command",
            id="a command",
        ),
    ],
)
def test_ci_15_names_what_a_stranger_gets(make_repo, outcome, files, power):
    status, detail = outcome(make_repo(files), "CI-15")
    assert status == "fail"
    assert detail.startswith(".github/workflows/agent.yml: answer: ")
    assert detail.endswith(f"gives a stranger {power}")


def test_ci_15_fails_the_workflow_of_the_attack_on_cline(make_repo, outcome):
    """The options of the triage agent that the title of an issue could steer, in short."""
    options = (
        'allowed_non_write_users: "*"\n'
        "anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}\n"
        "github_token: ${{ secrets.GITHUB_TOKEN }}\n"
        'claude_args: --model any --allowedTools "Bash,Read,Write,Edit,Glob,Grep"\n'
        "prompt: |\n  **Title:** ${{ github.event.issue.title }}"
    )
    status, detail = outcome(make_repo(agent(options=options)), "CI-15")
    assert status == "fail"
    assert detail.endswith("any command and their own words in its prompt")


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


# --------------------------------------------------------------------------- SEC-15


@pytest.mark.parametrize(
    ("rules", "alone"),
    [
        ("* @owner", ""),
        ("/.claude/ @owner\nAGENTS.md @owner", ""),
        ("* @owner\n.claude/**/*.json", ".claude/hooks/run.json"),
        ("*.md @owner", ".claude/hooks/run.json"),
        ("/.claude/* @owner\n*.md @owner", ".claude/hooks/run.json"),
        ("# * @owner\n/docs/ @owner", ".claude/hooks/run.json; AGENTS.md"),
    ],
)
def test_sec_15_reads_codeowners_as_github_does(make_repo, outcome, rules, alone):
    files = {".claude/hooks/run.json": "{}\n", "AGENTS.md": "# Agents\n"}
    root = make_repo({**files, ".github/CODEOWNERS": f"{rules}\n"})
    expected = (
        ("fail", f"no owner in CODEOWNERS: {alone}") if alone else ("pass", "2 file(s)")
    )
    assert outcome(root, "SEC-15") == expected


@pytest.mark.parametrize(
    ("pattern", "covered", "left_out"),
    [
        # the examples of the documentation of GitHub
        ("*", "a/b.md", None),
        ("*.js", "x/y.js", "x/y.jsx"),
        ("/build/logs/", "build/logs/a/b", "x/build/logs/a"),
        ("docs/*", "docs/start.md", "docs/build/start.md"),
        ("apps/", "x/apps/y/z", "apps"),
        ("**/logs", "deeply/nested/logs/x", "deeply/logs.txt"),
        ("/apps/github", "apps/github", "apps/githubs"),
        ("/AGENTS.md", "AGENTS.md", "docs/AGENTS.md"),
        ("a/**/b/**/c", "a/b/x/c/d", "a/x/c"),
    ],
)
def test_a_pattern_of_codeowners(pattern, covered, left_out):
    assert audit.is_owned(covered, pattern)
    assert left_out is None or not audit.is_owned(left_out, pattern)


@pytest.mark.parametrize(
    ("hidden", "name"),
    [
        ("\u200b", "U+200B"),
        ("\u202e", "U+202E"),
        ("\U000e0041\U000e0042", "U+E0041"),
        ("\ufe01\ufe02", "U+FE01"),
    ],
)
def test_sec_15_names_the_line_of_a_hidden_character(make_repo, outcome, hidden, name):
    text = f"# Agents\n\nRun the tests.{hidden}\n"
    root = make_repo({"AGENTS.md": text, "CODEOWNERS": "* @owner\n"})
    assert outcome(root, "SEC-15") == ("fail", f"AGENTS.md:3 hides {name}")


def test_sec_15_leaves_the_characters_of_emoji_alone(make_repo, outcome):
    wales = "\U0001f3f4\U000e0067\U000e0062\U000e0077\U000e006c\U000e0073\U000e007f"
    text = f"# Agents \u2764\ufe0f \U0001f469\u200d\U0001f4bb {wales}\n"
    root = make_repo({"AGENTS.md": text, "CODEOWNERS": "* @owner\n"})
    assert outcome(root, "SEC-15") == ("pass", "1 file(s)")


def test_sec_15_does_not_apply_without_such_a_file(make_repo, outcome):
    assert (
        outcome(make_repo({"README.md": "# Demo\n"}), "SEC-15")[0] == kanon_reader.SKIP
    )


def test_sec_15_says_once_that_there_is_no_codeowners(make_repo, outcome):
    root = make_repo({"AGENTS.md": "# A\n", "CLAUDE.md": "@AGENTS.md\n"})
    assert outcome(root, "SEC-15") == ("fail", "no CODEOWNERS gives them an owner")
