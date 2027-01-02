"""The jobs that publish: by a step of their own, or through a command or a script they call."""

from __future__ import annotations

import json
import time

import pytest

import kanon_reader

RELEASE = ".github/workflows/release.yml"


def workflow(*steps: str, permissions: str = "", env: str = "") -> str:
    """One job, `publish`, of a workflow that a tag starts."""
    lines = ["on:", "  push:", "    tags: ['v*']", "jobs:", "  publish:"]
    lines += ["    environment: registry"]
    lines += ["    permissions:", f"      {permissions}"] if permissions else []
    lines += ["    env:", f"      {env}"] if env else []
    lines += ["    steps:", *(f"      - {step}" for step in steps)]
    return "\n".join(lines) + "\n"


def publishing(repo: kanon_reader.Repo) -> list[str]:
    return [job_id for _, job_id, _ in repo.publishes]


# --------------------------------------------------------------------------- the commands


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("pnpm publish", True),
        ("pnpm -r publish --access public", True),
        ("pnpm --filter ./packages/core publish", True),
        ("pnpm --recursive --access public publish", True),
        ("pnpm changeset publish", True),
        ("npx lerna publish from-package --yes", True),
        ("npm stage publish --provenance", True),
        ("yarn workspaces foreach -A npm publish", True),
        ("pnpm -r build", False),
        ("pnpm -r run build && echo done", False),
        ("pnpm install --frozen-lockfile", False),
        ("npm run prepublishOnly", False),
        ("changeset version", False),
        ("pnpm" + " -r" * 5000 + " build", False),
    ],
)
def test_what_uploads_to_a_registry(line, expected):
    assert bool(kanon_reader.PUBLISH_STEP.search(line)) is expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("publish", True),
        ("ci-publish", True),
        ("publish:npm", True),
        ("release:publish", True),
        ("publishCI", True),
        ("npm_publish", True),
        ("publish-packages", True),
        ("publish-docs", False),
        ("publish:jsr", False),
        ("prepublishOnly", False),
        ("republish", False),
        ("release", False),
        ("build", False),
    ],
)
def test_a_name_that_says_to_publish(name, expected):
    assert bool(kanon_reader.PUBLISH_NAME.fullmatch(name)) is expected


def test_a_comment_and_what_only_prints_run_nothing():
    text = (
        "# then run make publish by hand\necho make publish\nmake build \\\n  ARGS=1\n"
    )
    assert kanon_reader.command_text(text) == "make build ARGS=1"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("npm publish", True),
        ("npm publish --provenance --access public", True),
        ("npm publish --dry-run", False),
        ("npm publish --dry-run=true", False),
        ("npm publish --dry-run --provenance", False),
        ("npm stage publish --dry-run", False),
        ("pnpm publish --dry-run --no-git-checks", False),
        ("pnpm -r --dry-run publish", False),
        ("yarn npm publish --dry-run", False),
        ("uv publish --dry-run", False),
        ("npm publish --tag next ./dist --dry-run", False),
        ("npm publish --tag $TAG --dry-run", False),
        ("npm publish \\\n  --dry-run", False),
        ("run: 'npm publish --dry-run'", False),
        ("npm publish --dry-run; npm publish --dry-run", False),
        ("npm publish --dry-run=false", True),
        ("npm publish --dry-running", True),
        ("npm publish --tag=--dry-run", True),
        ("npm publish  # --dry-run", True),
        ("npm publish\n--dry-run", True),
        ("npm publish --dry-run && npm publish", True),
        ("npm publish --dry-run\nnpm publish", True),
        ("npm publish || echo --dry-run", True),
        ("npm publish ${{ inputs.rehearsal && '--dry-run' || '' }}", True),
        ("npm publish ${{ case(inputs.rehearsal, ' --dry-run ', '') }}", True),
        ("npm publish $(test -n \"$REHEARSAL\" && echo ' --dry-run ')", True),
        ("uses: pypa/gh-action-pypi-publish@release/v1", True),
        ("npm pack --dry-run", False),
    ],
)
def test_a_dry_run_uploads_nothing(text, expected):
    assert kanon_reader.uploads(text) is expected


def test_many_dry_runs_cost_no_time():
    text = "npm publish --dry-run " * 100_000
    start = time.perf_counter()
    assert kanon_reader.uploads(text) is False
    assert kanon_reader.uploads(text + "\nnpm publish") is True
    assert time.perf_counter() - start < 5


# --------------------------------------------------------------------------- what a job calls


@pytest.mark.parametrize(
    ("step", "files"),
    [
        ("run: make publish", {"Makefile": "publish:\n\tuv publish\n"}),
        (
            "run: make release",
            {
                "Makefile": "release: build publish\nbuild:\n\tuv build\npublish:\n\tuv publish\n"
            },
        ),
        (
            "run: make release",
            {
                "Makefile": "release:\n\t$(MAKE) upload\nupload:\n\ttwine upload dist/*\n"
            },
        ),
        (
            "run: npm run release",
            {
                "package.json": '{"scripts": {"release": "npm run build && changeset publish"}}'
            },
        ),
        (
            "uses: changesets/action@v1\n        with:\n          publish: pnpm release",
            {
                "package.json": '{"packageManager": "pnpm@11.2.0", "scripts": {"release": "pnpm -r publish"}}'
            },
        ),
        (
            "run: bash .github/scripts/upload.sh packages/core",
            {
                ".github/scripts/upload.sh": '#!/bin/bash\ncd "$1" && npm publish --provenance\n'
            },
        ),
        (
            "run: ./tools/ship.sh",
            {
                "tools/ship.sh": "#!/bin/sh\npython tools/upload.py\n",
                "tools/upload.py": "run('uv publish')\n",
            },
        ),
        (
            "run: just ship",
            {"justfile": "ship:\n    uv build\n    uv publish\n"},
        ),
    ],
    ids=[
        "a make target",
        "what a target needs first",
        "a target that calls make",
        "a script of package.json",
        "a command handed to an action",
        "a script file",
        "a script that runs a script",
        "a recipe of just",
    ],
)
def test_a_job_publishes_through_what_it_calls(
    make_repo, repo_of, outcome, step, files
):
    root = make_repo({RELEASE: workflow(step), **files})
    assert publishing(repo_of(root)) == ["publish"]
    assert outcome(root, "SEC-06") == (
        "fail",
        f"{RELEASE}: publish lacks id-token: write",
    )
    root = make_repo({RELEASE: workflow(step, permissions="id-token: write"), **files})
    assert outcome(root, "SEC-06") == ("pass", "")


@pytest.mark.parametrize(
    ("step", "files"),
    [
        (
            "run: make build",
            {"Makefile": "build:\n\tuv build\npublish:\n\tuv publish\n"},
        ),
        (
            "run: make build  # then make publish, by hand",
            {"Makefile": "build:\n\tuv build\npublish:\n\tuv publish\n"},
        ),
        (
            "run: echo make publish",
            {"Makefile": "publish:\n\tuv publish\n"},
        ),
        ("run: make a", {"Makefile": "a:\n\tmake b\nb:\n\tmake a\n"}),
        (
            "run: bash ../outside/upload.sh && sh /opt/upload.sh",
            {"upload.sh": "npm publish\n"},
        ),
        (
            "run: npm run publish-docs",
            {"package.json": '{"scripts": {"publish-docs": "node scripts/pages.mjs"}}'},
        ),
        (
            "run: tox -e py312",
            {
                "tox.ini": "[testenv]\ncommands = pytest\n\n[testenv:publish]\ncommands = twine upload dist/*\n"
            },
        ),
        (
            "run: nox -s tests",
            {
                "noxfile.py": "import nox\n\n@nox.session\ndef tests(session):\n    session.run('pytest')\n\n"
                "@nox.session\ndef publish(session):\n    session.run('twine', 'upload', 'dist/*')\n    session.run('uv publish')\n"
            },
        ),
    ],
    ids=[
        "another target",
        "a comment",
        "a line that prints",
        "targets in a circle",
        "a script outside the repository",
        "a script named for the documents",
        "another environment of tox",
        "another session of nox",
    ],
)
def test_a_job_that_calls_nothing_that_publishes(
    make_repo, repo_of, outcome, step, files
):
    root = make_repo({RELEASE: workflow(step, permissions="id-token: write"), **files})
    assert publishing(repo_of(root)) == []
    assert outcome(root, "SEC-06") == ("skip", "nothing is published to PyPI or npm")


def test_a_path_that_leaves_the_repository_is_not_read(make_repo, repo_of):
    root = make_repo({RELEASE: workflow("run: bash ../outside.sh && sh ./inside.sh")})
    (root.parent / "outside.sh").write_text("npm publish\n", encoding="utf-8")
    assert publishing(repo_of(root)) == []
    (root / "inside.sh").write_text("npm publish\n", encoding="utf-8")
    assert publishing(repo_of(root)) == ["publish"]


@pytest.mark.parametrize("together", [False, True], ids=["a step each", "one line"])
def test_a_few_script_files_are_followed_and_no_more(make_repo, repo_of, together):
    count = kanon_reader.MANY_SCRIPTS * 2
    files = {f"b/s{number}.sh": "true\n" for number in range(count)}
    steps = [f"run: sh b/s{number}.sh" for number in range(count)]
    if together:
        steps = ["run: " + " && ".join(f"sh b/s{number}.sh" for number in range(count))]
    repo = repo_of(make_repo({RELEASE: workflow(*steps), **files}))
    assert len(repo.called) == kanon_reader.MANY_SCRIPTS


# --------------------------------------------------------------------------- a dry run

REHEARSAL = """\
on: pull_request
jobs:
  pack:
    steps:
      - run: npm ci
      - run: {command}
"""
UPLOAD = """\
on: workflow_dispatch
jobs:
  upload:
    environment: npm
    permissions:
      id-token: write
    steps:
      - run: npm publish
"""


@pytest.mark.parametrize(
    ("command", "files"),
    [
        ("npm publish --dry-run", {}),
        ("pnpm publish --dry-run --no-git-checks", {}),
        ("make pack", {"Makefile": "pack:\n\tnpm publish --dry-run\n"}),
        (
            "npm run publish:check",
            {"package.json": '{"scripts": {"publish:check": "npm publish --dry-run"}}'},
        ),
        ("bash tools/pack.sh", {"tools/pack.sh": "uv build\nuv publish --dry-run\n"}),
    ],
    ids=["npm", "pnpm", "a make target", "a script of package.json", "a script file"],
)
def test_a_job_that_only_rehearses_publishes_nothing(
    make_repo, repo_of, outcome, command, files
):
    ci = ".github/workflows/ci.yml"
    root = make_repo({ci: REHEARSAL.format(command=command), **files})
    repo = repo_of(root)
    assert publishing(repo) == []
    assert repo.release_workflow is None
    for rule in ("SEC-06", "SEC-14"):
        assert outcome(root, rule) == ("skip", "nothing is published to PyPI or npm")
    assert outcome(root, "CI-12")[0] == "skip"


@pytest.mark.parametrize(
    "command",
    [
        "npm publish --dry-run=false",
        "npm publish --dry-run && npm publish",
        "npm publish ${{ inputs.rehearsal && '--dry-run' || '' }}",
        "npm publish  # --dry-run, once the name is free",
    ],
)
def test_a_job_that_rehearses_and_publishes_is_a_publishing_job(
    make_repo, repo_of, outcome, command
):
    ci = ".github/workflows/ci.yml"
    root = make_repo({ci: REHEARSAL.format(command=command)})
    repo = repo_of(root)
    assert publishing(repo) == ["pack"]
    assert repo.release_workflow == ci
    assert outcome(root, "SEC-06") == ("fail", f"{ci}: pack lacks id-token: write")


def test_a_step_that_rehearses_before_the_one_that_publishes(make_repo, repo_of):
    text = (
        REHEARSAL.format(command="npm publish --dry-run") + "      - run: npm publish\n"
    )
    repo = repo_of(make_repo({".github/workflows/ci.yml": text}))
    assert publishing(repo) == ["pack"]


def test_the_release_workflow_is_the_one_that_uploads(make_repo, repo_of, outcome):
    files = {
        ".github/workflows/ci.yml": REHEARSAL.format(command="npm publish --dry-run"),
        ".github/workflows/upload.yml": UPLOAD,
    }
    root = make_repo(files)
    repo = repo_of(root)
    assert repo.release_workflow == ".github/workflows/upload.yml"
    assert publishing(repo) == ["upload"]
    assert outcome(root, "SEC-06") == ("pass", "")


def test_a_release_workflow_that_only_rehearses_publishes_no_file(make_repo, outcome):
    text = "on:\n  push:\n    tags: ['v*']\njobs:\n  pack:\n    steps:\n      - run: {command}\n"
    root = make_repo({RELEASE: text.format(command="npm publish --dry-run")})
    for rule in ("SEC-05", "SEC-11"):
        assert outcome(root, rule) == ("skip", "the project publishes no file")
    root = make_repo({RELEASE: text.format(command="npm publish")})
    assert outcome(root, "SEC-11")[0] == "fail"


# --------------------------------------------------------------------------- by its name

BY_A_LIBRARY = {
    "package.json": '{"scripts": {"ci-publish": "tsx scripts/publishCI.ts"}}',
    "scripts/publishCI.ts": "import { publish } from 'release-scripts'\n\npublish({})\n",
}


def test_a_script_named_publish_counts_where_a_registry_is_in_reach(
    make_repo, repo_of, outcome
):
    step = 'run: npm i -g npm@^11.5.2 && npm run ci-publish "$TAG"'
    alone = make_repo({RELEASE: workflow(step), **BY_A_LIBRARY})
    assert publishing(repo_of(alone)) == []
    trusted = make_repo(
        {RELEASE: workflow(step, permissions="id-token: write"), **BY_A_LIBRARY}
    )
    assert publishing(repo_of(trusted)) == ["publish"]
    assert outcome(trusted, "SEC-06") == ("pass", "")
    stored = make_repo(
        {
            RELEASE: workflow(step, env="NODE_AUTH_TOKEN: ${{ secrets.NPM_TOKEN }}"),
            **BY_A_LIBRARY,
        }
    )
    assert outcome(stored, "SEC-06") == (
        "fail",
        f"{RELEASE}: publish lacks id-token: write; {RELEASE}: publish uses a stored token",
    )


def test_a_script_file_named_publish_counts_too(make_repo, repo_of):
    files = {
        RELEASE: workflow(
            "run: node scripts/publish.mjs", permissions="id-token: write"
        ),
        "scripts/publish.mjs": "import { release } from './lib.mjs'\nawait release()\n",
    }
    repo = repo_of(make_repo(files))
    assert publishing(repo) == ["publish"]
    sure, named = repo.publishers
    assert ([item.how for item in sure], [item.how for item in named]) == (
        [],
        ["scripts/publish.mjs"],
    )


# --------------------------------------------------------------------------- the rules


def test_sec_14_finds_the_staging_of_npm_in_a_script(make_repo, outcome):
    files = {
        RELEASE: workflow(
            "run: bash .github/scripts/stage.sh packages/core",
            permissions="id-token: write",
        ),
        ".github/scripts/stage.sh": '#!/bin/bash\ncd "$1" && npm stage publish\n',
    }
    assert outcome(make_repo(files), "SEC-14") == (
        "pass",
        "npm stage publish: a maintainer approves each version",
    )
    files[".github/scripts/stage.sh"] = '#!/bin/bash\ncd "$1" && npm publish\n'
    assert outcome(make_repo(files), "SEC-14")[0] == "manual"


def test_ci_12_asks_an_environment_of_a_job_that_publishes_by_a_script(
    make_repo, outcome
):
    text = workflow("run: make publish", permissions="id-token: write")
    files = {
        RELEASE: text.replace("    environment: registry\n", ""),
        "Makefile": "publish:\n\tuv publish\n",
    }
    assert outcome(make_repo(files), "CI-12") == (
        "fail",
        f"{RELEASE}: publish uploads without an environment",
    )
    files[RELEASE] = text
    assert outcome(make_repo(files), "CI-12") == ("pass", "")


# --------------------------------------------------------------------------- the limits


def test_only_the_start_of_a_long_script_is_read(make_repo, repo_of):
    late = "true\n" * (kanon_reader.LONGEST_SCRIPT // 5 + 10) + "npm publish\n"
    files = {
        RELEASE: workflow("run: bash early.sh && bash late.sh"),
        "early.sh": "npm publish\n" + "true\n" * 10_000,
        "late.sh": late,
    }
    repo = repo_of(make_repo(files))
    sure, _ = repo.publishers
    assert [item.how for item in sure] == ["early.sh"]
    assert all(len(item.body) <= kanon_reader.LONGEST_SCRIPT for item in repo.called)


def test_commands_that_call_each_other_without_end_cost_no_time(make_repo, repo_of):
    count = 400
    recipe = "\t" + "echo x; " * 300 + "\n"
    targets = "".join(
        f"t{number}:\n\tmake t{(number + 1) % count}\n{recipe}"
        for number in range(count)
    )
    scripts = {
        f"scripts/s{number}.sh": f"bash scripts/s{(number + 1) % 80}.sh\n"
        + "x\n" * 30_000
        for number in range(80)
    }
    jobs = "".join(
        f"  job{number}:\n    permissions:\n      id-token: write\n    steps:\n"
        f"      - run: make t{number} && bash scripts/s{number % 80}.sh\n"
        for number in range(300)
    )
    files = {
        RELEASE: f"on: push\njobs:\n{jobs}",
        "Makefile": targets + "publish:\n\tuv publish\n",
        "package.json": json.dumps(
            {
                "scripts": {
                    f"publish:{number}": f"npm run publish:{number + 1}"
                    for number in range(300)
                }
            }
        ),
        **scripts,
    }
    repo = repo_of(make_repo(files))
    start = time.perf_counter()
    assert publishing(repo) == []
    assert time.perf_counter() - start < 5
    assert sum(len(item.body) for item in repo.called) <= kanon_reader.MOST_CALLED
    assert sum("/" in item.how for item in repo.called) <= kanon_reader.MANY_SCRIPTS


HELD = """\
on:
  push:
    branches: [main]
jobs:
  work:
    permissions:
      {scope}: write
    steps:
      - {step}
"""
OTHER = ".github/workflows/other.yml"


@pytest.mark.parametrize(
    ("scope", "step", "expected"),
    [
        # the identity of a job: no publisher trusts this workflow
        ("id-token", "uses: anthropics/claude-code-action@v1", "pass"),
        ("id-token", "run: make test", "pass"),
        # in a workflow that publishes, the job of the tests could take it
        (
            "id-token",
            "run: make test\n  publish:\n    environment: npm\n    steps:\n      - run: npm publish",
            "fail",
        ),
        # a job that writes to the repository by its purpose
        ("contents", "run: git commit -am bump && git push", "pass"),
        ("contents", "uses: peter-evans/create-pull-request@v8", "pass"),
        ("contents", "uses: googleapis/release-please-action@v4", "pass"),
        ("contents", "run: gh pr create --fill", "pass"),
        (
            "contents",
            "run: |\n          set -e\n          gh release create v1 --draft",
            "pass",
        ),
        ("contents", "run: gh pr view 1", "fail"),
        ("contents", "run: make test", "fail"),
        ("attestations", "run: git push", "fail"),
        ("artifact-metadata", "run: git push", "fail"),
    ],
)
def test_ci_12_leaves_a_job_the_right_its_work_needs(
    make_repo, outcome, scope, step, expected
):
    release = workflow("run: npm publish", permissions="id-token: write")
    files = {RELEASE: release, OTHER: HELD.format(scope=scope, step=step)}
    found = outcome(make_repo(files), "CI-12")
    says = f"{OTHER}: work asks for {scope}: write"
    assert found == (expected, "" if expected == "pass" else says)


@pytest.mark.parametrize("scope", ["id-token", "contents"])
def test_ci_12_gives_no_right_to_a_whole_workflow(make_repo, outcome, scope):
    text = HELD.format(scope="issues", step="run: git push")
    files = {
        RELEASE: workflow("run: npm publish", permissions="id-token: write"),
        OTHER: f"permissions:\n  {scope}: write\n{text}",
    }
    assert outcome(make_repo(files), "CI-12") == (
        "fail",
        f"{OTHER}: the workflow asks for {scope}: write",
    )


@pytest.mark.parametrize(
    "action",
    [
        "rust-lang/crates-io-auth-action@v1",
        "rubygems/configure-rubygems-credentials@v2",
        "NuGet/login@v1",
        "ossf/scorecard-action@v2",
        "actions/deploy-pages@v4",
    ],
)
def test_ci_12_knows_the_actions_that_prove_an_identity(make_repo, outcome, action):
    step = f"uses: {action}\n  npm:\n    environment: npm\n    steps:\n      - run: npm publish"
    files = {
        RELEASE: workflow("run: npm publish", permissions="id-token: write"),
        OTHER: HELD.format(scope="id-token", step=step),
    }
    assert outcome(make_repo(files), "CI-12") == ("pass", "")
