# Tests

The tests of the code, and the tests of the repository itself: its workflows, its rulesets, its documents. Read this file when an audit reaches the test suite, or when the configuration tests are added.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## TST-01 · One command runs the whole test suite

- **Level:** must · **Profile:** starter · **Applies:** the repository holds code
- **Why:** A suite that needs three steps to start is not run.
- **Check:** `make test` exists, runs the tests of `tests/` and exits with 0. In `core`, the command of the runner the project has counts as well: a script of `package.json`, a recipe of `just` or Task, tox, nox, `scripts/test`. Where the root has no manifest, the projects in folders of their own are the code, and a script of the `package.json` of one counts, run from its folder.
- **Fix:** Add the target; the stack reference gives the configuration of the test runner.
- **Source:** [Scripts to rule them all](https://github.com/github/scripts-to-rule-them-all)

## TST-02 · Coverage is measured and shown

- **Level:** should · **Profile:** core · **Applies:** the repository holds code
- **Why:** The number is not the goal: the list of lines no test reaches is.
- **Check:** `make coverage` reports branch coverage with the missing lines, and the Test job of CI writes the table into the summary of the run. In `core`, any command that measures it counts, and so do Codecov, Coveralls or a threshold that fails CI; the branches may be turned on in `.coveragerc`, `setup.cfg` or `tox.ini`. Where the root has no manifest, they are asked of each Python project in a folder of its own, in its folder.
- **Fix:** Turn on branch coverage in the configuration of the test runner. No threshold is required; a project that sets one fails CI below it.
- **Source:** [Branch coverage](https://coverage.readthedocs.io/en/latest/branch.html)

## TST-03 · The tests run on every version the project supports

- **Level:** should · **Profile:** core · **Applies:** a package (one that others install) that declares a range of runtime versions; an application or a tooling project runs on the one version of `.python-version` or `.nvmrc`
- **Why:** A package that says it supports three versions and is tested on one supports one.
- **Check:** The matrix of the Test job lists every minor version the manifest allows (`requires-python`, `engines.node`), with `fail-fast: false`. It may be in any workflow, and list its versions under a key or in the entries of `include`. In `core`, a `tox` that CI runs for every environment of its `env_list` counts too. In a monorepo the matrix is compared with every member of the workspace that is built to install. A range of Node is read as npm writes it: `^20.19.0 || >=22.12.0` allows 20.19 at the oldest, and a matrix that names the line `20` tests it; of Python the matrix names the minor version itself.
- **Fix:** Write the matrix, and add a test that compares it with the manifest.
- **Source:** [Building and testing Python](https://docs.github.com/en/actions/tutorials/build-and-test-code/python)

## TST-04 · A fixed bug has the test that reproduces it

- **Level:** should · **Profile:** core
- **Why:** A bug without a test comes back with the next refactoring.
- **Check:** The template of a pull request has a line for it, and a pull request labelled as a fix changes a file under `tests/`.
- **Fix:** Add the line to `.github/PULL_REQUEST_TEMPLATE.md`; write the failing test first, then the fix.
- **Source:** [Criteria of the OpenSSF badge, silver](https://www.bestpractices.dev/en/criteria/1)

## TST-05 · The tests need no network and no secret

- **Level:** should · **Profile:** core
- **Why:** A test that calls a real service fails when the service is slow, and cannot run on a pull request from a fork.
- **Check:** The suite passes with the network off. A real dependency (a database) runs as a service container pinned by digest; an external API is replaced by recorded or invented answers.
- **Fix:** Put the outside world behind an interface the tests can replace. Keep recorded answers free of personal data.
- **Source:** [Using secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)

## TST-06 · The built package is tested, not only the source tree

- **Level:** should · **Profile:** core · **Applies:** the project builds a package, at the root or in a workspace
- **Why:** The tests import the code from the folder; a file the package leaves out breaks an installed copy only.
- **Check:** The Build job of CI builds the package, installs it alone in a fresh environment and runs its command or imports it. In `core`, `tox` counts: it builds the package and installs it before the tests, unless an environment that tests is told to use the source tree. So does a job that builds the source archive, unpacks it and installs what was in it.
- **Fix:** Add the step to the Build job (`uvx --from dist/*.whl <command> --version`, `npm pack` then install the tarball).
- **Source:** [src layout and flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)

## TST-07 · Warnings are errors

- **Level:** nice · **Profile:** strict
- **Why:** A deprecation warning is next year's failure, announced today.
- **Check:** The test runner turns warnings into errors and refuses unknown markers and options. Where the root has no manifest, the `pyproject.toml` of each Python project in a folder of its own is read.
- **Fix:** See the stack reference; silence a third-party warning by name, one at a time.
- **Source:** [Warnings in pytest](https://docs.pytest.org/en/stable/how-to/capture-warnings.html)

## TST-08 · The rulesets and the workflow they rely on agree

- **Level:** should · **Profile:** strict
- **Why:** A required check that no job reports any more leaves every pull request waiting for ever, and nothing says why.
- **Check:** CI reads `.github/rulesets/*.json` and `.github/workflows/ci.yml` on every pull request: every required status check is the `name` of a job, the workflow runs on every pull request without a path filter, each ruleset is `active`, and the ruleset of release tags forbids `deletion`, `update` and `non_fast_forward`.
- **Fix:** Run the audit on every pull request. Either call the action `DmytroPalahin/repo-kanon` in a workflow (`assets/github/workflows/repo-kanon.yml` does), or copy `scripts/audit.py` of repo-kanon to `tools/kanon_audit.py`, `scripts/kanon_reader.py` to `tools/kanon_reader.py` and `assets/kanon.toml` to `.kanon.toml`, and run `make audit` in the Lint job of CI (`assets/github/workflows/ci.yml` does): the script checks this, and is tested in repo-kanon. A project that prefers its own test of the same promise keeps it instead.
- **Source:** [Troubleshooting required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)

## TST-09 · The workflows keep promises that no run checks

- **Level:** should · **Profile:** strict
- **Why:** The release workflow runs twice a year, on a tag that cannot be moved: its mistakes are found too late.
- **Check:** CI reads the workflows on every pull request and fails unless: every action is pinned to a 40-character commit hash, every workflow starts with `permissions: {}`, every job has `timeout-minutes`, the last job of CI needs every other job, the release runs on a version tag only, waits for the jobs of CI, checks the tag before it builds, uses no cache, and attests every file it publishes.
- **Fix:** Run the audit on every pull request. Either call the action `DmytroPalahin/repo-kanon` in a workflow (`assets/github/workflows/repo-kanon.yml` does), or copy `scripts/audit.py` of repo-kanon to `tools/kanon_audit.py`, `scripts/kanon_reader.py` to `tools/kanon_reader.py` and `assets/kanon.toml` to `.kanon.toml`, and run `make audit` in the Lint job of CI (`assets/github/workflows/ci.yml` does): the script checks this, and is tested in repo-kanon. A project that prefers its own test of the same promise keeps it instead.
- **Source:** a choice of this project, for the rules CI-02, CI-03, CI-05 and SEC-01

## TST-10 · The hooks and the templates keep their shape

- **Level:** should · **Profile:** strict
- **Why:** A hook that no longer starts fails nothing; a form that loses a section still opens.
- **Check:** CI reads `.pre-commit-config.yaml` (the three hook types are installed, the commit message is checked at `commit-msg`, the tests run at `pre-push`), the issue forms (each has Problem, Proposal, Done when; only Problem is required) and the template of a pull request (its four parts).
- **Fix:** Run the audit on every pull request. Either call the action `DmytroPalahin/repo-kanon` in a workflow (`assets/github/workflows/repo-kanon.yml` does), or copy `scripts/audit.py` of repo-kanon to `tools/kanon_audit.py`, `scripts/kanon_reader.py` to `tools/kanon_reader.py` and `assets/kanon.toml` to `.kanon.toml`, and run `make audit` in the Lint job of CI (`assets/github/workflows/ci.yml` does): the script checks this, and is tested in repo-kanon. A project that prefers its own test of the same promise keeps it instead.
- **Source:** a choice of this project

## TST-11 · Links between the documents are checked without the network

- **Level:** should · **Profile:** strict
- **Why:** A renamed file or heading breaks a link at once; the weekly link check finds it days later.
- **Check:** CI follows every relative link of the Markdown files to its file, and every `#anchor` to a heading, with the anchors computed as GitHub writes them.
- **Fix:** Run the audit on every pull request. Either call the action `DmytroPalahin/repo-kanon` in a workflow (`assets/github/workflows/repo-kanon.yml` does), or copy `scripts/audit.py` of repo-kanon to `tools/kanon_audit.py`, `scripts/kanon_reader.py` to `tools/kanon_reader.py` and `assets/kanon.toml` to `.kanon.toml`, and run `make audit` in the Lint job of CI (`assets/github/workflows/ci.yml` does): the script checks this, and is tested in repo-kanon. A project that prefers its own test of the same promise keeps it instead. External addresses stay with lychee (DOC-12). Templates whose links name files of another repository are left out with `--exclude`.
- **Source:** a choice of this project; see also [Section links](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#section-links)

## TST-12 · The changelog and the commit validator have tests

- **Level:** should · **Profile:** strict
- **Why:** These two tools decide whether a release can be made: a bug in them blocks or, worse, lets through.
- **Check:** Tests cover the tool that validates `CHANGELOG.md` and extracts the notes of a version, the tool that validates commit messages, and `make release-check` run in a temporary repository. Copies of `assets/tools/` that still say "Copied from repo-kanon" are tested there.
- **Fix:** Copy `assets/tools/changelog.py` and `assets/tools/commit_msg.py` unchanged, or test the project's own tools.
- **Source:** a choice of this project
