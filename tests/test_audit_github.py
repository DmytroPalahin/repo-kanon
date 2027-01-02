"""Rules of audit.py that read GitHub, answered by a fake GitHub: no gh, no network."""

from __future__ import annotations

import datetime as dt
import json
import subprocess

import pytest

import audit
import kanon_reader

# a day ago, and years ago: GitHub writes its times in ISO 8601, in UTC
RECENT = (dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=1)).strftime(
    "%Y-%m-%dT%H:%M:%SZ"
)
OLD = "2020-01-01T00:00:00Z"

GOOD_REPOSITORY = {
    "private": False,
    "default_branch": "main",
    "description": "A demo project",
    "topics": ["demo", "tests", "kanon"],
    "homepage": "https://example.com",
    "has_wiki": False,
    "has_projects": False,
    "has_discussions": False,
    "allow_merge_commit": True,
    "allow_squash_merge": True,
    "allow_rebase_merge": False,
    "delete_branch_on_merge": True,
    "allow_update_branch": True,
    "security_and_analysis": {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
    },
}


def events_policy(*events: str) -> dict[str, object]:
    """An Actions policy as GitHub gives it by its id: the list leaves the rules out."""
    rule = {
        "type": "restrict_action_events",
        "parameters": {"allowed_events": list(events)},
    }
    return {"id": 5, "enforcement": "active", "rules": [rule]}


GOOD_ANSWERS: dict[str, tuple[int, object]] = {
    "": (200, GOOD_REPOSITORY),
    "license": (200, {"license": {"spdx_id": "MIT"}}),
    "codeowners/errors": (200, {"errors": []}),
    "rules/branches/main": (200, [{"type": "pull_request"}, {"type": "deletion"}]),
    "vulnerability-alerts": (204, None),
    "automated-security-fixes": (200, {"enabled": True, "paused": False}),
    "private-vulnerability-reporting": (200, {"enabled": True}),
    "code-scanning/default-setup": (
        200,
        {
            "state": "configured",
            "languages": ["actions", "python"],
            "query_suite": "default",
        },
    ),
    "actions/permissions/workflow": (
        200,
        {
            "default_workflow_permissions": "read",
            "can_approve_pull_request_reviews": False,
        },
    ),
    "actions/permissions": (200, {"enabled": True, "sha_pinning_required": True}),
    "actions/permissions/fork-pr-contributor-approval": (
        200,
        {"approval_policy": "all_external_contributors"},
    ),
    "actions/policies": (
        200,
        {"total_count": 1, "policies": [{"id": 5, "enforcement": "active"}]},
    ),
    "actions/policies/5": (
        200,
        events_policy("pull_request", "push", "schedule", "workflow_dispatch"),
    ),
    "interaction-limits/pulls/creation-cap": (
        200,
        {"enabled": True, "max_open_pull_requests": 3, "include_drafts": True},
    ),
    "community/profile": (200, {"health_percentage": 100, "files": {}}),
    "labels?per_page=100": (
        200,
        [
            {"name": "enhancement", "description": "New feature or request"},
            {"name": "bug", "description": "Something isn't working"},
            {"name": "good first issue", "description": "Good for newcomers"},
            {"name": "help wanted", "description": "Extra attention is needed"},
        ],
    ),
    "issue list open": (200, [{"number": 7, "labels": [{"name": "bug"}]}]),
    "issue list closed": (
        200,
        [
            {
                "number": 1,
                "stateReason": "COMPLETED",
                "body": "## Done when\n\n- [x] it works\n",
            },
            {"number": 5, "stateReason": "NOT_PLANNED", "body": "- [ ] never done\n"},
        ],
    ),
    "pr list open": (200, [{"number": 8, "updatedAt": RECENT}]),
    "dependabot/alerts?state=open&per_page=100": (
        200,
        [{"number": 3, "created_at": RECENT}],
    ),
    "code-scanning/alerts?state=open&per_page=100": (200, []),
    "secret-scanning/alerts?state=open&per_page=100": (200, []),
    "repos/owner/.github": (200, {"private": False}),
    "repos/owner/.github/contents": (
        200,
        [{"name": "CONTRIBUTING.md"}, {"name": "profile"}],
    ),
    "actions/secrets": (200, {"secrets": []}),
    "api graphql": (200, {"data": {"repository": {"usesCustomOpenGraphImage": True}}}),
    "pr list": (
        200,
        [
            {
                "number": 2,
                "author": {"login": "sam"},
                "headRefName": "feat/x",
                "closingIssuesReferences": [{"number": 1}],
            },
            {
                "number": 3,
                "author": {"login": "app/dependabot"},
                "headRefName": "dependabot/x",
                "closingIssuesReferences": [],
            },
        ],
    ),
}

GITHUB_RULES = [
    "DOC-02",
    "DOC-11",
    "FLOW-01",
    "FLOW-02",
    "FLOW-03",
    "FLOW-09",
    "GH-01",
    "GH-02",
    "GH-03",
    "GH-06",
    "GH-07",
    "GH-08",
    "GH-09",
    "GH-10",
    "GH-11",
    "GH-12",
    "GH-13",
    "GH-15",
    "GH-16",
    "GH-17",
    "GH-19",
    "GH-20",
    "GH-21",
    "FLOW-14",
    "FLOW-15",
    "FLOW-16",
    "SEC-12",
]


def ruleset_answers(model_ruleset: dict[str, object]) -> dict[str, tuple[int, object]]:
    """GitHub holding the ruleset of the file, with ids and extra keys of its own."""
    live = {**model_ruleset, "id": 7, "source": "owner/demo"}
    return {
        "rulesets?per_page=100": (200, [{"id": 7, "name": model_ruleset["name"]}]),
        "rulesets/7": (200, live),
    }


@pytest.fixture
def main_ruleset(model):
    return json.loads(model[".github/rulesets/main.json"])


@pytest.mark.parametrize("rule", GITHUB_RULES)
def test_a_well_set_repository_passes(outcome, model_root, fake_github, rule):
    github = fake_github(GOOD_ANSWERS)
    status, detail = outcome(model_root, rule, profile="strict", github=github)
    assert status == "pass", detail


def test_gh_04_compares_the_ruleset_with_github(
    outcome, model_root, fake_github, main_ruleset
):
    github = fake_github({**GOOD_ANSWERS, **ruleset_answers(main_ruleset)})
    assert outcome(model_root, "GH-04", github=github) == ("pass", "")
    changed = {
        **main_ruleset,
        "enforcement": "evaluate",
        "rules": main_ruleset["rules"][:2],
    }
    github = fake_github({**GOOD_ANSWERS, **ruleset_answers(changed)})
    status, detail = outcome(model_root, "GH-04", github=github)
    assert status == "fail"
    assert detail == (
        ".github/rulesets/main.json differs from GitHub in enforcement: make rulesets; "
        ".github/rulesets/main.json differs from GitHub in rules: make rulesets"
    )


def test_gh_04_a_ruleset_missing_on_github(outcome, model_root, fake_github):
    github = fake_github({**GOOD_ANSWERS, "rulesets?per_page=100": (200, [])})
    assert outcome(model_root, "GH-04", github=github) == (
        "fail",
        ".github/rulesets/main.json is not on GitHub: make rulesets",
    )


def test_gh_04_github_does_not_list_the_rulesets(outcome, model_root, fake_github):
    assert outcome(model_root, "GH-04", github=fake_github(GOOD_ANSWERS)) == (
        "pass",
        "the file; GitHub did not list the rulesets",
    )


BAD_ANSWERS = [
    pytest.param(
        "GH-01",
        {"": (200, {**GOOD_REPOSITORY, "description": "", "topics": ["one"]})},
        "no description; 1 topics, 3 to 20 expected",
        id="GH-01",
    ),
    pytest.param(
        "GH-01",
        {"": (200, {**GOOD_REPOSITORY, "description": "x" * 400})},
        "the description is longer than a sentence",
        id="GH-01 long",
    ),
    pytest.param(
        "GH-03",
        {"": (200, {**GOOD_REPOSITORY, "allow_update_branch": False})},
        "allow_update_branch is not true",
        id="GH-03 update branch",
    ),
    pytest.param(
        "GH-03",
        {
            "": (
                200,
                {
                    **GOOD_REPOSITORY,
                    "allow_merge_commit": False,
                    "allow_squash_merge": False,
                    "allow_rebase_merge": True,
                },
            )
        },
        "neither merge commits nor squashes are allowed; the strict profile allows both merge commits and squashes; allow_rebase_merge is not false",
        id="GH-03 methods",
    ),
    pytest.param(
        "GH-06",
        {
            "": (
                200,
                {
                    **GOOD_REPOSITORY,
                    "security_and_analysis": {"secret_scanning": {"status": "enabled"}},
                },
            )
        },
        "off: secret_scanning_push_protection",
        id="GH-06",
    ),
    pytest.param(
        "GH-07",
        {
            "vulnerability-alerts": (404, "Not Found"),
            "automated-security-fixes": (200, {"enabled": False}),
        },
        "Dependabot alerts are off; Dependabot security updates are off",
        id="GH-07",
    ),
    pytest.param(
        "GH-08",
        {"private-vulnerability-reporting": (200, {"enabled": False})},
        "private vulnerability reporting: enabled is false",
        id="GH-08",
    ),
    pytest.param(
        "GH-09",
        {
            "code-scanning/default-setup": (
                200,
                {"state": "configured", "languages": ["python"]},
            )
        },
        "it does not analyse actions",
        id="GH-09 languages",
    ),
    pytest.param(
        "GH-09",
        {"code-scanning/default-setup": (200, {"state": "not-configured"})},
        "the default setup is not configured",
        id="GH-09 setup",
    ),
    pytest.param(
        "GH-10",
        {
            "actions/permissions/workflow": (
                200,
                {"default_workflow_permissions": "write"},
            )
        },
        "the default token can write; workflows can approve pull requests",
        id="GH-10",
    ),
    pytest.param(
        "GH-11",
        {"actions/permissions": (200, {"enabled": True})},
        "actions pinned to a commit: sha_pinning_required is unset",
        id="GH-11",
    ),
    pytest.param(
        "GH-12",
        {
            "actions/permissions/fork-pr-contributor-approval": (
                200,
                {"approval_policy": "first_time_contributors"},
            )
        },
        "approval_policy is first_time_contributors",
        id="GH-12",
    ),
    pytest.param(
        "GH-13",
        {"actions/policies/5": (200, events_policy("push"))},
        "the policy allows push; the workflows use pull_request, push, schedule, workflow_dispatch",
        id="GH-13 events",
    ),
    pytest.param(
        "GH-13",
        {"actions/policies": (200, {"policies": []})},
        "no active policy restricts the events",
        id="GH-13 none",
    ),
    pytest.param(
        "GH-13",
        {
            "actions/policies": (
                200,
                {"policies": [{"id": 5, "enforcement": "disabled"}]},
            )
        },
        "no active policy restricts the events",
        id="GH-13 disabled",
    ),
    pytest.param(
        "GH-13",
        {
            "actions/policies/5": (
                200,
                {
                    **events_policy("push"),
                    "conditions": {
                        "workflow_path": {"include": [".github/workflows/ci.yml"]}
                    },
                },
            )
        },
        "no active policy restricts the events",
        id="GH-13 for one workflow",
    ),
    pytest.param(
        "GH-15",
        {
            "community/profile": (
                200,
                {
                    "health_percentage": 85,
                    "files": {"code_of_conduct": None, "license": {}},
                },
            )
        },
        "85%; missing: code_of_conduct",
        id="GH-15",
    ),
    pytest.param(
        "GH-16",
        {
            "api graphql": (
                200,
                {"data": {"repository": {"usesCustomOpenGraphImage": False}}},
            )
        },
        "no social preview",
        id="GH-16",
    ),
    pytest.param(
        "GH-17",
        {"labels?per_page=100": (200, [{"name": "bug"}])},
        "missing labels: enhancement",
        id="GH-17",
    ),
    pytest.param(
        "GH-19",
        {
            "labels?per_page=100": (
                200,
                [{"name": "bug", "description": ""}, {"name": "help wanted"}],
            )
        },
        "labels without a description: bug; help wanted; missing labels: good first issue",
        id="GH-19",
    ),
    pytest.param(
        "GH-20",
        {"repos/owner/.github": (404, "gh: Not Found (HTTP 404)")},
        "no repository owner/.github with the defaults of the owner",
        id="GH-20 missing",
    ),
    pytest.param(
        "GH-20",
        {"repos/owner/.github": (200, {"private": True})},
        "owner/.github is private",
        id="GH-20 private",
    ),
    pytest.param(
        "GH-20",
        {"repos/owner/.github/contents": (200, [{"name": "README.md"}])},
        "owner/.github holds no community file at its root",
        id="GH-20 empty",
    ),
    pytest.param(
        "FLOW-14",
        {"issue list open": (200, [{"number": 7, "labels": []}, {"number": 9}])},
        "open issues without a label: #7; #9",
        id="FLOW-14",
    ),
    pytest.param(
        "FLOW-15",
        {
            "issue list closed": (
                200,
                [
                    {
                        "number": 4,
                        "stateReason": "COMPLETED",
                        "body": "- [x] a\n- [ ] b\n",
                    }
                ],
            )
        },
        "closed as completed with items not ticked: #4",
        id="FLOW-15",
    ),
    pytest.param(
        "FLOW-16",
        {"pr list open": (200, [{"number": 8, "updatedAt": OLD}, {"number": 9}])},
        "open pull requests untouched for more than 30 days: #8 (",
        id="FLOW-16",
    ),
    pytest.param(
        "SEC-12",
        {
            "secret-scanning/alerts?state=open&per_page=100": (
                200,
                [{"number": 2, "created_at": OLD}],
            )
        },
        "secret scanning alerts open for more than 7 days: #2 (",
        id="SEC-12",
    ),
    pytest.param(
        "DOC-02",
        {"license": (200, {"license": {"spdx_id": "NOASSERTION"}})},
        "GitHub does not recognise LICENSE",
        id="DOC-02",
    ),
    pytest.param(
        "DOC-11",
        {"codeowners/errors": (200, {"errors": [{"line": 1}]})},
        "GitHub finds 1 error(s) in .github/CODEOWNERS",
        id="DOC-11",
    ),
    pytest.param(
        "FLOW-01",
        {"rules/branches/main": (200, [{"type": "deletion"}])},
        "no rule of GitHub requires a pull request on main",
        id="FLOW-01",
    ),
    pytest.param(
        "FLOW-02",
        {
            "pr list": (
                200,
                [
                    {
                        "number": 4,
                        "author": {"login": "sam"},
                        "closingIssuesReferences": [],
                    }
                ],
            )
        },
        "pull requests that close no issue: #4",
        id="FLOW-02",
    ),
    pytest.param(
        "FLOW-03",
        {
            "pr list": (
                200,
                [{"number": 4, "author": {"login": "sam"}, "headRefName": "my-branch"}],
            )
        },
        "branches not named <type>/<what>: my-branch",
        id="FLOW-03",
    ),
    pytest.param(
        "FLOW-09",
        {"": (200, {**GOOD_REPOSITORY, "delete_branch_on_merge": False})},
        "merged branches are not deleted (delete_branch_on_merge)",
        id="FLOW-09",
    ),
    pytest.param(
        "SEC-06",
        {"actions/secrets": (200, {"secrets": [{"name": "PYPI_API_TOKEN"}]})},
        "a stored secret PYPI_API_TOKEN",
        id="SEC-06",
    ),
]


@pytest.mark.parametrize(("rule", "answers", "detail"), BAD_ANSWERS)
def test_a_setting_of_github_that_breaks_the_rule(
    model_with, outcome, fake_github, rule, answers, detail
):
    changes: dict[str, object] = {}
    if rule == "SEC-06":
        changes[".github/workflows/npm.yml"] = (
            "on: workflow_dispatch\njobs:\n  publish:\n    environment: npm\n"
            "    permissions:\n      id-token: write\n    steps:\n      - run: npm publish\n"
        )
    github = fake_github({**GOOD_ANSWERS, **answers})
    status, found = outcome(model_with(changes), rule, profile="strict", github=github)
    assert status == "fail"
    assert detail in found


@pytest.mark.parametrize(
    ("rule", "suffix"),
    [
        ("GH-08", "private-vulnerability-reporting"),
        ("GH-10", "actions/permissions/workflow"),
        ("GH-15", "community/profile"),
        ("GH-16", "api graphql"),
        ("GH-17", "labels?per_page=100"),
        ("GH-19", "labels?per_page=100"),
        ("GH-20", "repos/owner/.github"),
        ("FLOW-14", "issue list open"),
        ("FLOW-15", "issue list closed"),
        ("FLOW-16", "pr list open"),
        ("SEC-12", "code-scanning/alerts?state=open&per_page=100"),
        ("DOC-02", "license"),
        ("DOC-11", "codeowners/errors"),
        ("FLOW-01", "rules/branches/main"),
    ],
)
def test_an_unanswered_request_is_manual(
    outcome, model_root, fake_github, rule, suffix
):
    answers = {
        **GOOD_ANSWERS,
        suffix: (403, "gh: Must have admin rights (HTTP 403)\nmore"),
    }
    status, detail = outcome(model_root, rule, github=fake_github(answers))
    assert status == "manual"
    assert detail.startswith("GitHub answered 403 to ")
    assert detail.endswith("Must have admin rights (HTTP 403)")


def test_gh_07_reads_only_404_as_alerts_off(outcome, model_root, fake_github):
    answers = {
        **GOOD_ANSWERS,
        "vulnerability-alerts": (403, "gh: Forbidden (HTTP 403)"),
    }
    assert outcome(model_root, "GH-07", github=fake_github(answers)) == (
        "manual",
        "GitHub answered 403 to vulnerability-alerts: gh: Forbidden (HTTP 403)",
    )


# what GitHub leaves out of its answer about a repository for an account without admin rights
ADMIN_FIELDS = {
    *("allow_merge_commit", "allow_squash_merge", "allow_rebase_merge"),
    *("delete_branch_on_merge", "allow_update_branch", "security_and_analysis"),
}
NO_ACTIONS = "gh: You must have repository read permissions (HTTP 403)"
NOT_THERE = (404, "gh: Not Found (HTTP 404)")
# what it answers about a public repository of somebody else, as read on 2027-01-02
VISITOR_ANSWERS: dict[str, tuple[int, object]] = {
    **GOOD_ANSWERS,
    "": (
        200,
        {
            **{k: v for k, v in GOOD_REPOSITORY.items() if k not in ADMIN_FIELDS},
            "permissions": {"admin": False, "push": False, "pull": True},
        },
    ),
    "vulnerability-alerts": NOT_THERE,
    "automated-security-fixes": NOT_THERE,
    "immutable-releases": NOT_THERE,
    "actions/policies": NOT_THERE,
    "actions/permissions": (403, NO_ACTIONS),
    "actions/permissions/workflow": (403, NO_ACTIONS),
    "actions/permissions/fork-pr-contributor-approval": (403, NO_ACTIONS),
    "code-scanning/default-setup": (403, "gh: You are not authorized (HTTP 403)"),
    "interaction-limits/pulls/creation-cap": (
        403,
        "gh: Must have admin rights to Repository. (HTTP 403)",
    ),
    "dependabot/alerts?state=open&per_page=100": (
        403,
        "gh: You are not authorized to perform this operation. (HTTP 403)",
    ),
    "code-scanning/alerts?state=open&per_page=100": (
        403,
        "gh: You are not authorized to read code scanning alerts. (HTTP 403)",
    ),
    "secret-scanning/alerts?state=open&per_page=100": NOT_THERE,
}
HIDDEN_FROM_A_VISITOR = [
    *("GH-03", "GH-06", "GH-07", "GH-09", "GH-10", "GH-11", "GH-12", "GH-13"),
    *("GH-21", "SEC-12"),
]


@pytest.mark.parametrize("rule", GITHUB_RULES)
def test_what_github_hides_from_a_visitor_is_manual(
    outcome, model_root, fake_github, rule
):
    github = fake_github(VISITOR_ANSWERS)
    status, detail = outcome(model_root, rule, profile="strict", github=github)
    expected = "manual" if rule in HIDDEN_FROM_A_VISITOR else "pass"
    assert status == expected, detail


@pytest.mark.parametrize("rule", sorted({*GITHUB_RULES, "GH-04", "GH-14", "SEC-07"}))
def test_a_repository_github_does_not_show_has_nothing_off(
    model_with, outcome, fake_github, rule
):
    """A name that is wrong, or a private repository: 404 to every question."""
    workflow = (
        "on: workflow_dispatch\njobs:\n  publish:\n    environment: npm\n"
        "    steps:\n      - run: npm publish\n"
    )
    root = model_with({".github/workflows/npm.yml": workflow})
    status, detail = outcome(root, rule, profile="strict", github=fake_github({}))
    # the files answer a part of these rules; the detail names the part that was not read
    from_files = {"FLOW-09", "GH-04"}
    assert status == ("pass" if rule in from_files else "manual"), detail
    assert "GitHub" in detail or rule == "FLOW-03"  # it reads the history of git then


def test_the_report_names_the_visitor(repo_of, model_root, fake_github):
    def line(answers: dict[str, tuple[int, object]]) -> str:
        repo = repo_of(model_root, github=fake_github(answers))
        return audit.markdown_report(repo, []).split("Profile ")[1].splitlines()[0]

    version = f"audit {audit.VERSION}."
    assert line(GOOD_ANSWERS) == f"**core**, GitHub `owner/demo`, {version}"
    assert line({}) == f"**core**, GitHub `owner/demo` not read, {version}"
    assert line(VISITOR_ANSWERS) == (
        "**core**, GitHub `owner/demo` as a visitor: it shows some settings to an admin "
        f"only, {version}"
    )


def test_gh_07_names_who_sees_the_setting(outcome, model_root, fake_github):
    assert outcome(model_root, "GH-07", github=fake_github(VISITOR_ANSWERS)) == (
        "manual",
        "GitHub shows the settings of Dependabot only to an admin of the repository",
    )


def test_gh_07_updates_that_are_not_read_are_not_off(outcome, model_root, fake_github):
    answers = {**GOOD_ANSWERS, "automated-security-fixes": (500, "gh: HTTP 500")}
    assert outcome(model_root, "GH-07", github=fake_github(answers)) == (
        "manual",
        "GitHub answered 500 to automated-security-fixes: gh: HTTP 500",
    )


def test_an_admin_gets_404_for_what_is_off(outcome, model_root, fake_github):
    repository = {**GOOD_REPOSITORY, "permissions": {"admin": True}}
    answers = {
        **GOOD_ANSWERS,
        "": (200, repository),
        "vulnerability-alerts": NOT_THERE,
    }
    assert outcome(model_root, "GH-07", github=fake_github(answers)) == (
        "fail",
        "Dependabot alerts are off",
    )


def test_gh_04_leaves_out_who_may_bypass_when_github_hides_it(
    outcome, model_root, fake_github, main_ruleset
):
    answers = ruleset_answers(main_ruleset)
    shown = {key: main_ruleset[key] for key in main_ruleset if key != "bypass_actors"}
    github = fake_github({**VISITOR_ANSWERS, **answers, "rulesets/7": (200, shown)})
    assert outcome(model_root, "GH-04", github=github) == ("pass", "")
    github = fake_github(
        {**GOOD_ANSWERS, **answers, "rulesets/7": (200, {**shown, "bypass_actors": []})}
    )
    assert outcome(model_root, "GH-04", github=github) == (
        "fail",
        ".github/rulesets/main.json differs from GitHub in bypass_actors: make rulesets",
    )


NO_MAIN_JSON = "no .github/rulesets/main.json"
GUARDED = [{"type": name} for name in ("deletion", "non_fast_forward", "pull_request")]


def branch_protection(**settings: object) -> dict[str, tuple[int, object]]:
    """GitHub with no ruleset for main and the older protection of a branch."""
    held = {
        "allow_deletions": {"enabled": False},
        "allow_force_pushes": {"enabled": False},
        "required_pull_request_reviews": {"required_approving_review_count": 0},
        **settings,
    }
    return {
        "rules/branches/main": (200, []),
        "branches/main": (200, {"protected": True, "protection": {"enabled": True}}),
        "branches/main/protection": (
            200,
            {name: value for name, value in held.items() if value is not None},
        ),
    }


OPEN_BRANCH = {"protected": True, "protection": {"enabled": False}}


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        pytest.param({"rules/branches/main": (200, GUARDED)}, "", id="rulesets"),
        pytest.param(branch_protection(), "", id="the older protection"),
        pytest.param(
            {
                **branch_protection(required_pull_request_reviews=None),
                "rules/branches/main": (200, GUARDED[2:]),
            },
            "",
            id="both together",
        ),
        pytest.param(
            {
                "rules/branches/main": (200, GUARDED[:1]),
                "branches/main": (200, OPEN_BRANCH),
            },
            "a force push, a change without a pull request",
            id="a ruleset with one rule",
        ),
        pytest.param(
            {"rules/branches/main": (200, []), "branches/main": (200, OPEN_BRANCH)},
            "a deletion, a force push, a change without a pull request",
            id="nothing",
        ),
        pytest.param(
            branch_protection(required_pull_request_reviews=None),
            "a change without a pull request",
            id="pushes are allowed",
        ),
        pytest.param(
            branch_protection(
                allow_deletions={"enabled": True}, allow_force_pushes={"enabled": True}
            ),
            "a deletion, a force push",
            id="deletions and force pushes are allowed",
        ),
    ],
)
def test_gh_04_without_its_file_reads_how_github_protects_the_branch(
    model_with, outcome, fake_github, answers, expected
):
    root = model_with({".github/rulesets/main.json": None})
    github = fake_github({**GOOD_ANSWERS, **answers})
    assert outcome(root, "GH-04", github=github) == (
        ("fail", f"GitHub does not stop on main: {expected}")
        if expected
        else ("pass", f"GitHub protects main; {NO_MAIN_JSON}")
    )
    # strict keeps the rules of the branch in the repository
    strict = outcome(root, "GH-04", github=github, profile="strict")
    assert strict == ("fail", NO_MAIN_JSON)


def test_gh_04_leaves_to_a_person_what_github_does_not_show(
    model_with, outcome, fake_github
):
    root = model_with({".github/rulesets/main.json": None})
    hidden = {**branch_protection(), "branches/main/protection": NOT_THERE}
    github = fake_github({**VISITOR_ANSWERS, **hidden})
    assert outcome(root, "GH-04", github=github) == (
        "manual",
        "main is protected; GitHub shows how only to an admin of the repository",
    )
    status, detail = outcome(root, "GH-04", github=fake_github({}))
    assert status == "manual"
    assert detail.startswith("GitHub answered 404 to rules/branches/main")


def test_gh_04_without_its_file_and_without_github(model_with, outcome):
    root = model_with({".github/rulesets/main.json": None})
    # on no server nothing protects the branch
    assert outcome(root, "GH-04") == ("fail", NO_MAIN_JSON)
    address = "https://github.com/owner/demo.git"
    subprocess.run(["git", "remote", "add", "origin", address], cwd=root, check=True)
    assert outcome(root, "GH-04") == (
        "manual",
        f"{NO_MAIN_JSON}; whether GitHub protects the branch: --github",
    )
    assert outcome(root, "GH-04", profile="strict") == ("fail", NO_MAIN_JSON)


def test_gh_04_judges_a_file_that_exists_also_on_a_guarded_branch(
    model_with, outcome, fake_github
):
    name = ".github/rulesets/main.json"
    root = model_with({name: ('"enforcement": "active"', '"enforcement": "disabled"')})
    github = fake_github({**GOOD_ANSWERS, "rules/branches/main": (200, GUARDED)})
    for status, detail in (
        outcome(root, "GH-04"),
        outcome(root, "GH-04", github=github),
    ):
        assert status == "fail"
        assert detail.startswith("main.json is not active")


def checks(*, strict: bool, count: int = 1) -> dict[str, object]:
    """A rule of GitHub that requires status checks."""
    return {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": strict,
            "required_status_checks": [{"context": "CI"}] * count,
        },
    }


def older_checks(*, strict: bool) -> dict[str, tuple[int, object]]:
    """Checks that the older protection of the branch requires."""
    shown = {"enforcement_level": "non_admins", "contexts": ["CI"]}
    return {
        **branch_protection(required_status_checks={"strict": strict}),
        "branches/main": (
            200,
            {"protection": {"enabled": True, "required_status_checks": shown}},
        ),
    }


NOT_CURRENT = "GitHub does not require an up-to-date main"
NO_CHECK = "GitHub requires no status check on main"


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        pytest.param([checks(strict=True)], "", id="a ruleset"),
        pytest.param(
            [checks(strict=True), checks(strict=False)], "", id="two rulesets"
        ),
        pytest.param(
            [checks(strict=False), {"type": "merge_queue"}], "", id="a merge queue"
        ),
        pytest.param([checks(strict=False)], NOT_CURRENT, id="an old branch may merge"),
        pytest.param([checks(strict=True, count=0)], NO_CHECK, id="a rule of no check"),
        pytest.param([{"type": "merge_queue"}], NO_CHECK, id="a queue of no check"),
        pytest.param([], NO_CHECK, id="nothing"),
        pytest.param(older_checks(strict=True), "", id="the older protection"),
        pytest.param(
            older_checks(strict=False), NOT_CURRENT, id="the older one, not up to date"
        ),
    ],
)
def test_flow_09_without_its_file_reads_which_checks_github_requires(
    model_with, outcome, fake_github, answers, expected
):
    root = model_with({".github/rulesets/main.json": None})
    if isinstance(answers, list):
        answers = {
            "rules/branches/main": (200, answers),
            "branches/main": (200, OPEN_BRANCH),
        }
    github = fake_github({**GOOD_ANSWERS, **answers})
    status, detail = outcome(root, "FLOW-09", github=github)
    assert (status, detail) == ("fail" if expected else "pass", expected)
    strict = outcome(root, "FLOW-09", github=github, profile="strict")
    assert strict == ("fail", NO_MAIN_JSON)


def test_flow_09_leaves_to_a_person_what_github_does_not_show(
    model_with, outcome, fake_github
):
    root = model_with({".github/rulesets/main.json": None})
    hidden = {**older_checks(strict=True), "branches/main/protection": NOT_THERE}
    github = fake_github({**VISITOR_ANSWERS, **hidden})
    assert outcome(root, "FLOW-09", github=github) == (
        "manual",
        "main is protected; GitHub shows how only to an admin of the repository",
    )


TAGS_FILE = ".github/rulesets/release-tags.json"
NO_TAGS_JSON = f"no {TAGS_FILE}"
RELEASES = {".github/workflows/release.yml": "on:\n  push:\n    tags: [v*]\njobs: {}\n"}


def tag_ruleset(
    *kinds: str, include: str = "~ALL", exclude: tuple[str, ...] = (), **keys: str
) -> dict[str, tuple[int, object]]:
    """GitHub with one ruleset, for tags if nothing else is said."""
    head = {"id": 7, "name": "tags", "target": "tag", "enforcement": "active", **keys}
    names = {"include": [include], "exclude": list(exclude)}
    return {
        "rulesets?per_page=100": (200, [head]),
        "rulesets/7": (
            200,
            {
                **head,
                "conditions": {"ref_name": names},
                "rules": [{"type": kind} for kind in kinds],
            },
        ),
    }


LOCKED = ("deletion", "update")
NOT_STOPPED = "GitHub does not stop on a release tag:"


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        pytest.param(tag_ruleset(*LOCKED), "", id="every tag"),
        pytest.param(tag_ruleset(*LOCKED, include="refs/tags/v*"), "", id="v tags"),
        pytest.param(
            {
                **tag_ruleset(*LOCKED, include="refs/tags/8.*"),
                "releases/latest": (200, {"tag_name": "8.1.7"}),
            },
            "",
            id="the tags this project makes",
        ),
        pytest.param(
            {
                **tag_ruleset(*LOCKED, include="refs/tags/nightly-*"),
                "releases/latest": (200, {"tag_name": "8.1.7"}),
            },
            "a deletion, a move",
            id="other tags",
        ),
        pytest.param(
            tag_ruleset(*LOCKED, exclude=("refs/tags/v*", "refs/tags/[0-9]*")),
            "a deletion, a move",
            id="release tags are left out",
        ),
        pytest.param(
            tag_ruleset(*LOCKED, enforcement="evaluate"),
            "a deletion, a move",
            id="a ruleset that only reports",
        ),
        pytest.param(
            tag_ruleset(*LOCKED, target="branch"),
            "a deletion, a move",
            id="a ruleset of branches",
        ),
        pytest.param(
            tag_ruleset("deletion", "non_fast_forward"),
            "a move",
            id="a tag can still move forward",
        ),
        pytest.param(
            {"rulesets?per_page=100": (200, [])}, "a deletion, a move", id="nothing"
        ),
    ],
)
@pytest.mark.parametrize("rule", ["GH-05", "FLOW-12"])
def test_the_rules_of_tags_without_their_file_read_the_rulesets_of_github(
    model_with, outcome, fake_github, rule, answers, expected
):
    root = model_with({TAGS_FILE: None, **RELEASES})
    github = fake_github({**GOOD_ANSWERS, **answers})
    assert outcome(root, rule, github=github) == (
        ("fail", f"{NOT_STOPPED} {expected}")
        if expected
        else ("pass", f"GitHub protects the release tags; {NO_TAGS_JSON}")
    )
    strict = outcome(root, rule, github=github, profile="strict")
    assert strict == ("fail", NO_TAGS_JSON)


def test_the_newest_tag_says_which_tags_are_releases(
    model_with, outcome, fake_github, git
):
    """Where GitHub has no release, git knows the form of a release tag."""
    root = model_with({TAGS_FILE: None, **RELEASES})
    git(root, "commit", "--quiet", "--allow-empty", "-m", "feat: x")
    for tag in ("nightly", "9.0.0", "10.0.0"):
        git(root, "tag", tag)
    for include, status in (("refs/tags/1?.*", "pass"), ("refs/tags/v*", "fail")):
        answers = {**GOOD_ANSWERS, **tag_ruleset(*LOCKED, include=include)}
        assert outcome(root, "GH-05", github=fake_github(answers))[0] == status


@pytest.mark.parametrize("rule", ["GH-05", "FLOW-12"])
def test_the_rules_of_tags_take_immutable_releases(
    model_with, outcome, fake_github, rule
):
    root = model_with({TAGS_FILE: None, **RELEASES})
    latest = {"tag_name": "v1.0.0", "immutable": True}
    github = fake_github({**GOOD_ANSWERS, "releases/latest": (200, latest)})
    assert outcome(root, rule, github=github) == (
        "pass",
        f"releases are immutable, so GitHub locks their tags; {NO_TAGS_JSON}",
    )
    # a repository that GitHub does not show
    status, detail = outcome(root, rule, github=fake_github({}))
    assert status == "manual"
    assert detail.startswith("GitHub answered 404 to rulesets")


@pytest.mark.parametrize(
    ("rule", "missing", "question"),
    [
        ("FLOW-09", NO_MAIN_JSON, "requires the checks"),
        ("FLOW-12", NO_TAGS_JSON, "protects the release tags"),
        ("GH-05", NO_TAGS_JSON, "protects the release tags"),
    ],
)
def test_the_rules_beside_gh_04_without_their_file_and_without_github(
    model_with, outcome, rule, missing, question
):
    root = model_with({missing.removeprefix("no "): None, **RELEASES})
    assert outcome(root, rule) == ("fail", missing)
    address = "https://github.com/owner/demo.git"
    subprocess.run(["git", "remote", "add", "origin", address], cwd=root, check=True)
    assert outcome(root, rule) == (
        "manual",
        f"{missing}; whether GitHub {question}: --github",
    )
    assert outcome(root, rule, profile="strict") == ("fail", missing)


def test_flow_09_says_what_github_does_not_show(outcome, model_root, fake_github):
    assert outcome(model_root, "FLOW-09", github=fake_github(VISITOR_ANSWERS)) == (
        "pass",
        "GitHub does not show delete_branch_on_merge to this account",
    )


def test_sec_12_names_the_alerts_it_could_not_read(outcome, model_root, fake_github):
    readable = {
        "dependabot/alerts?state=open&per_page=100": (200, []),
        "code-scanning/alerts?state=open&per_page=100": (404, "gh: no analysis found"),
    }
    github = fake_github({**VISITOR_ANSWERS, **readable})
    assert outcome(model_root, "SEC-12", github=github) == (
        "manual",
        (
            "GitHub shows the alerts of secret scanning only to an admin of the repository; "
            "read: Dependabot"
        ),
    )
    old = [{"number": 3, "created_at": OLD}]
    readable["dependabot/alerts?state=open&per_page=100"] = (200, old)
    github = fake_github({**VISITOR_ANSWERS, **readable})
    assert outcome(model_root, "SEC-12", github=github)[0] == "fail"


def test_gh_02_features_on_are_manual(outcome, model_root, fake_github):
    answers = {**GOOD_ANSWERS, "": (200, {**GOOD_REPOSITORY, "has_wiki": True})}
    assert outcome(model_root, "GH-02", github=fake_github(answers)) == (
        "manual",
        "on: wiki; keep only what the project uses",
    )


def test_gh_06_without_security_and_analysis(outcome, model_root, fake_github):
    repository = {
        key: value
        for key, value in GOOD_REPOSITORY.items()
        if key != "security_and_analysis"
    }
    status, _ = outcome(
        model_root, "GH-06", github=fake_github({**GOOD_ANSWERS, "": (200, repository)})
    )
    assert status == "manual"


def test_gh_09_private_repository_without_code_security(
    outcome, model_root, fake_github
):
    answers = {
        **GOOD_ANSWERS,
        "": (200, {**GOOD_REPOSITORY, "private": True}),
        "code-scanning/default-setup": (403, "forbidden"),
    }
    assert outcome(model_root, "GH-09", github=fake_github(answers)) == (
        "skip",
        "a private repository without GitHub Code Security",
    )


@pytest.mark.parametrize(
    "rule",
    [
        *("DOC-05", "SEC-04", "SEC-08"),
        *("GH-08", "GH-12", "GH-15", "GH-16", "GH-20", "GH-21"),
    ],
)
def test_rules_of_public_repositories_skip_a_private_one(
    outcome, model_root, fake_github, rule
):
    answers = {**GOOD_ANSWERS, "": (200, {**GOOD_REPOSITORY, "private": True})}
    status, detail = outcome(model_root, rule, github=fake_github(answers))
    assert status == "skip"
    assert detail.startswith("a private repository")


def test_gh_14_immutable_releases(model_with, outcome, fake_github):
    root = model_with(
        {".github/workflows/release.yml": "on:\n  push:\n    tags: [v*]\njobs: {}\n"}
    )
    answers = {**GOOD_ANSWERS, "immutable-releases": (200, {"enabled": True})}
    assert outcome(root, "GH-14", github=fake_github(answers)) == (
        "pass",
        "immutable releases",
    )


def test_sec_07_the_environment_accepts_version_tags_only(
    model_with, outcome, fake_github
):
    workflow = "on: workflow_dispatch\njobs:\n  publish:\n    environment:\n      name: npm\n    steps:\n      - run: npm publish\n"
    root = model_with({".github/workflows/npm.yml": workflow})
    good = {
        "environments/npm/deployment-branch-policies": (
            200,
            {"branch_policies": [{"name": "v*", "type": "tag"}]},
        )
    }
    assert outcome(root, "SEC-07", github=fake_github(good)) == ("pass", "")
    # 404 where the repository can be read: the environment, or its policy, is not there
    assert outcome(root, "SEC-07", github=fake_github(GOOD_ANSWERS)) == (
        "fail",
        "the environment npm does not limit itself to tags v*",
    )


def test_the_branch_comes_from_github(repo_of, model_root, fake_github):
    answers = {"": (200, {**GOOD_REPOSITORY, "default_branch": "trunk"})}
    repo = repo_of(model_root, github=fake_github(answers))
    assert repo.branch == "trunk"
    assert repo.public is True


def test_github_requests_are_get_requests_of_the_repository(
    model_root, fake_github, outcome
):
    github = fake_github(GOOD_ANSWERS)
    outcome(model_root, "GH-10", github=github)
    assert github.calls == [
        ("api", "--method", "GET", "repos/owner/demo/actions/permissions/workflow")
    ]


# --------------------------------------------------------------------------- the gh command


class Completed:
    """What subprocess.run gives back."""

    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@pytest.mark.parametrize(
    ("result", "answer"),
    [
        (Completed(0, '{"a": 1}'), (200, {"a": 1})),
        (Completed(0, ""), (204, None)),
        (Completed(0, "not json"), (200, "not json")),
        (
            Completed(1, "", "gh: Not Found (HTTP 404)"),
            (404, "gh: Not Found (HTTP 404)"),
        ),
        (Completed(4, "", "gh auth login first"), (0, "gh auth login first")),
    ],
)
def test_github_run_reads_the_answer_of_gh(monkeypatch, tmp_path, result, answer):
    calls = []

    def run(args, **options):
        calls.append(args)
        return result

    monkeypatch.setattr(kanon_reader, "tool", lambda name: f"/bin/{name}")
    monkeypatch.setattr(subprocess, "run", run)
    github = kanon_reader.GitHub(name="owner/demo", root=tmp_path)
    assert github.get("license") == answer
    assert github.get("license") == answer  # from the cache
    assert calls == [["/bin/gh", "api", "--method", "GET", "repos/owner/demo/license"]]


def test_github_run_without_gh_or_in_time(monkeypatch, tmp_path):
    github = kanon_reader.GitHub(name="owner/demo", root=tmp_path)
    assert github.get() == (0, "gh is not installed")

    def run(args, **options):
        raise subprocess.TimeoutExpired(cmd=args, timeout=1)

    monkeypatch.setattr(kanon_reader, "tool", lambda name: f"/bin/{name}")
    monkeypatch.setattr(subprocess, "run", run)
    assert github.get() == (0, "gh did not answer in time")


@pytest.mark.parametrize(
    ("result", "name"),
    [
        (Completed(0, "owner/demo\n"), "owner/demo"),
        (Completed(0, "nothing\n"), None),
        (Completed(1, "", "not a repository"), None),
    ],
)
def test_detect_repository_asks_gh(monkeypatch, tmp_path, result, name):
    monkeypatch.setattr(kanon_reader, "tool", lambda name: f"/bin/{name}")
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_options: result)
    assert kanon_reader.detect_repository(tmp_path) == name


def test_detect_repository_without_gh(tmp_path):
    assert kanon_reader.detect_repository(tmp_path) is None


@pytest.mark.parametrize(
    ("rule", "answers", "reason"),
    [
        ("FLOW-14", {"issue list open": (200, [])}, "no open issue"),
        (
            "FLOW-15",
            {"issue list closed": (200, [{"number": 1, "stateReason": "COMPLETED"}])},
            "no issue closed as completed has a task list",
        ),
        ("FLOW-16", {"pr list open": (200, [])}, "no open pull request"),
        (
            "SEC-12",
            {
                "dependabot/alerts?state=open&per_page=100": (
                    403,
                    "gh: Dependabot alerts are disabled for this repository. (HTTP 403)",
                ),
                "code-scanning/alerts?state=open&per_page=100": (404, "no analysis"),
                "secret-scanning/alerts?state=open&per_page=100": (404, "disabled"),
            },
            "GitHub keeps no alert",
        ),
    ],
)
def test_github_rules_with_nothing_to_read_skip(
    outcome, model_root, fake_github, rule, answers, reason
):
    status, detail = outcome(
        model_root,
        rule,
        profile="strict",
        github=fake_github({**GOOD_ANSWERS, **answers}),
    )
    assert status == "skip"
    assert reason in detail


def test_gh_20_a_github_folder_is_enough(outcome, model_root, fake_github):
    answers = {
        **GOOD_ANSWERS,
        "repos/owner/.github/contents": (200, [{"name": ".github"}]),
    }
    status, detail = outcome(
        model_root, "GH-20", profile="strict", github=fake_github(answers)
    )
    assert (status, detail) == ("pass", ".github/")


def test_sec_12_reads_the_lists_github_keeps(outcome, model_root, fake_github):
    answers = {
        **GOOD_ANSWERS,
        "code-scanning/alerts?state=open&per_page=100": (404, "no analysis found"),
    }
    status, detail = outcome(model_root, "SEC-12", github=fake_github(answers))
    assert (status, detail) == ("pass", "read: Dependabot, secret scanning")


@pytest.mark.parametrize(
    ("value", "days"),
    [
        ("2020-01-01T00:00:00Z", 365),
        ("2020-01-01T00:00:00", 365),
        ("soon", None),
        (None, None),
    ],
)
def test_days_since_reads_the_times_of_github(value, days):
    age = audit.days_since(value)
    assert age is None if days is None else age > days
