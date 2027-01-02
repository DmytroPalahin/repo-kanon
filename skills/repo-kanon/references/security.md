# Supply chain

What the repository depends on, how those dependencies are pinned and updated, and how the files it publishes can be verified. Read this file when an audit reaches `dependabot.yml`, the pins of the workflows, or the release and publishing jobs. The settings of GitHub that belong to security are in `github-settings.md`.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## SEC-01 · Every action is pinned to a full commit hash

- **Level:** must · **Profile:** starter · **Applies:** the repository has workflows
- **Why:** A tag can be moved by whoever controls the action's repository. A commit hash cannot be repointed without a SHA-1 collision. A lock file holds the same hash beside the workflow, and GitHub calls the hash in the workflow itself "no longer necessary" there.
- **Check:** Every `uses:` outside the repository ends with `@` and 40 hexadecimal characters, followed by the version as a comment (`# v7.0.1`), or `.github/workflows/actions.lock` holds the action for that workflow (SEC-02). A lock file covers the steps of workflows only: a reusable workflow of another repository, and an action called by an `action.yml` of this one, need the hash all the same (zizmor: `unpinned-uses`).
- **Fix:** Write the workflow with version tags (`@v7`), then run `python3 scripts/pin_actions.py` in the repository: it reads the tags of each action from github.com and writes `@<commit> # vX.Y.Z`, with the newest tag of the major asked for. Never copy a commit hash from a template or from memory. By hand: `gh api repos/OWNER/ACTION/commits/vX.Y.Z --jq .sha`, and check that the commit belongs to the action's repository, not to a fork. Dependabot keeps the pins current afterwards. The script leaves a locked action with its tag.
- **Source:** [Workflow dependency lockfiles](https://docs.github.com/en/actions/concepts/security/workflow-dependency-lockfiles), [zizmor on lock files](https://docs.zizmor.sh/usage/#workflow-lockfiles)

## SEC-02 · The workflows are locked with `gh actions-lock`

- **Level:** should · **Profile:** core · **Applies:** the repository has workflows
- **Why:** A lock file also pins the actions that your actions call, and records the numeric identity of each source repository, so a renamed or recreated repository cannot take the name over. GitHub ranks it above SHA pinning since lock files became generally available (28 October 2026).
- **Check:** `.github/workflows/actions.lock` exists and `gh actions-lock --verify-local` passes (offline: every dependency of every onboarded workflow is listed). In CI, `gh actions-lock --verify` also checks where each commit came from.
- **Fix:** `gh extension install github/gh-actions-lock`, then `gh actions-lock` at the root, review and commit the file; never edit it by hand. Dependabot updates the matching entry in the pull request that bumps an action. Limits: reusable workflows of other repositories and `./` local actions are not locked (use `$/`), and container images are not covered (CI-14).
- **With SEC-01:** a locked workflow needs no hash of its own. zizmor reads the lock file since 1.32.0. Scorecard does not yet ([issue 5533](https://github.com/ossf/scorecard/issues/5533)): its check Pinned-Dependencies takes points from a locked workflow without hashes.
- **Source:** [Workflow dependency lockfiles](https://docs.github.com/en/actions/concepts/security/workflow-dependency-lockfiles)

## SEC-03 · Dependabot updates every ecosystem, after a cooldown

- **Level:** must · **Profile:** starter
- **Why:** A dependency that is never updated collects known vulnerabilities; one updated the hour it is published installs a compromised release before anyone notices.
- **Check:** `.github/dependabot.yml` has one entry per ecosystem the repository uses (`github-actions`, `uv` or `npm`, `pre-commit`, `docker`, `docker-compose`), each with a schedule, and waits 3 days or more before it takes a release. Dependabot does that by itself, so the rule fails where an entry shortens it: `default-days` or a `semver-*-days` under 3, or `exclude: ["*"]`. With the strict profile each entry has `cooldown.default-days: 7` and a group for minor and patch updates. Every entry is judged, two of one ecosystem too. A project in a folder of its own that names a dependency has an entry of its ecosystem for that folder: `directory: /frontend`, or a path or a pattern of `directories`; the root is read by an entry that names `/`. The members of a workspace need none, nor does a `Dockerfile` or a compose file in a folder of tests, fixtures or examples. The keys `semver-major-days`, `semver-minor-days` and `semver-patch-days` appear only for ecosystems that support them (`uv`, `pip`, `npm`; not `github-actions`, `pre-commit` or `docker`). Renovate does the same work: its configuration sets `minimumReleaseAge` to 3 days or more, 7 with the strict profile, and a preset kept in another repository is read by a person.
- **Fix:** Keep the tool the project has: with Renovate, add `"minimumReleaseAge": "7 days"` (`config:best-practices` waits 3 days, for npm only). Without one, start from `assets/github/dependabot.yml`: it waits 7 days, as zizmor asks (`dependabot-cooldown`), and puts minor and patch updates into one pull request. Security updates ignore the cooldown. With the strict profile the commit prefix follows the commit convention (`👷 build(deps)`).
- **Source:** [Options of Dependabot](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference), [dependabot-cooldown of zizmor](https://docs.zizmor.sh/audits/#dependabot-cooldown)

## SEC-04 · A pull request that adds a known vulnerability fails

- **Level:** should · **Profile:** core · **Applies:** public repositories, or private ones with GitHub Advanced Security
- **Why:** Dependabot reports a vulnerability after it is merged; dependency review stops it in the pull request that brings it in.
- **Check:** A job of CI runs `actions/dependency-review-action` on `pull_request` with `fail-on-severity` set, and it is one of the jobs the `CI` job waits for.
- **Fix:** Add the job. A list of licences goes in `allow-licenses` (`deny-licenses` is deprecated, and the two cannot be combined).
- **Source:** [About dependency review](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependency-review)

## SEC-05 · Every published file carries its build provenance

- **Level:** should · **Profile:** core · **Applies:** the project publishes files; private repositories need GitHub Enterprise Cloud
- **Why:** A user can prove that a file was built by this workflow, from this commit, and was not replaced afterwards.
- **Check:** The release job runs `actions/attest` on every file it publishes, with `id-token: write`, `attestations: write` and `artifact-metadata: write`. `SECURITY.md` shows the command that verifies a file: `gh attestation verify <file> --repo OWNER/REPO`.
- **Fix:** Use `actions/attest`. `actions/attest-build-provenance` is now only a wrapper of it, kept for existing workflows.
- **Source:** [Artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations)

## SEC-06 · Packages are published without a stored token

- **Level:** must · **Profile:** starter · **Applies:** the project publishes to PyPI or npm
- **Why:** A registry token stored as a secret is valid until someone revokes it, wherever it leaks. Trusted publishing exchanges a short-lived OIDC token from one named workflow instead.
- **Check:** No secret named like a registry token exists (`gh secret list`), and the publishing job has `id-token: write` and reads no stored token or password; the `GITHUB_TOKEN` of the run is not one. A job publishes when it runs a publishing command (`npm publish`, `pnpm publish`, `changeset publish`, `lerna publish`, `uv publish`, `twine upload`, the action of PyPI), itself or through what it calls: a target of the Makefile, a script of `package.json`, a recipe of just or Task, a script file of the repository. A script can publish through a library and hold no such command: one named `publish` counts in a job with `id-token: write` or with a secret named for a registry. A command with `--dry-run` uploads nothing: a job that only rehearses is no publishing job. PyPI: `pypa/gh-action-pypi-publish`, which also uploads attestations by default. npm: `npm publish` with npm 11.5.1 or newer on Node 22.14.0 or newer.
- **Fix:** Register the trusted publisher on the registry (owner, repository, workflow file, environment), then delete the old token there and in GitHub. The registration is done on the registry's website: it goes on the list of manual steps.
- **Source:** [Trusted publishers of PyPI](https://docs.pypi.org/trusted-publishers/), [of npm](https://docs.npmjs.com/trusted-publishers)

## SEC-07 · The publishing environment accepts release tags only

- **Level:** should · **Profile:** core · **Applies:** a job publishes to a registry or deploys
- **Why:** The trusted publisher names the environment. If any branch can use it, any branch can publish.
- **Check:** `gh api repos/$REPO/environments/<name>` shows a deployment policy limited to tags `v*`.
- **Fix:** Create the environment with `gh api --method PUT repos/$REPO/environments/<name>`, then add the tag policy.
- **Source:** [Security model of trusted publishing](https://docs.pypi.org/trusted-publishers/security-model/), [Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)

## SEC-08 · Scorecard measures the repository

- **Level:** nice · **Profile:** core · **Applies:** public repositories
- **Why:** An outside, repeatable score shows the state of the repository at a glance, on its badge and on scorecard.dev. Its findings are grades, not weaknesses (the age of the repository, no second reviewer, no fuzzing): among the code scanning alerts they would stay open for ever and hide the real ones (SEC-12).
- **Check:** A workflow runs `ossf/scorecard-action` on a weekly schedule and on pushes to the default branch, with `publish_results: true`, does not upload its SARIF to code scanning, and the README shows the badge.
- **Fix:** Add the workflow from `assets/github/workflows/scorecard.yml`. Where a workflow uploads the SARIF, remove that step and the permission `security-events: write`; the alerts it made stay open, so dismiss each one as `won't fix` with its reason. Rulesets can be read with the default token. A bypass actor in the ruleset (the admin who merges their own pull requests) lowers the Branch-Protection check: that is a deliberate trade-off of a solo project, written in `SECURITY.md`.
- **Source:** [Action of Scorecard](https://github.com/ossf/scorecard-action)

## SEC-09 · Secrets reach only the step that needs them

- **Level:** must · **Profile:** starter · **Applies:** a workflow uses a secret
- **Why:** A secret set for the whole workflow is readable by every action of every job.
- **Check:** Secrets are passed through `env:` of the step that uses them, no reusable workflow is called with `secrets: inherit`, and no credential is written in a workflow file (zizmor: `secrets-inherit`, `overprovisioned-secrets`, `hardcoded-container-credentials`).
- **Fix:** Move each secret to its step; put the secrets of a deployment in its environment.
- **Source:** [Secure use of Actions](https://docs.github.com/en/actions/reference/security/secure-use), [secrets-inherit of zizmor](https://docs.zizmor.sh/audits/#secrets-inherit)

## SEC-10 · Hook revisions are frozen to commits

- **Level:** nice · **Profile:** strict
- **Why:** The `rev:` of a hook is a tag like the version of an action, and the hook runs on every developer machine.
- **Check:** Every `rev:` of `.pre-commit-config.yaml` is a 40-character hash with the tag in a comment (zizmor reads these too).
- **Fix:** `pre-commit autoupdate --freeze`; Dependabot (`pre-commit`) keeps them current.
- **Source:** [autoupdate of pre-commit](https://pre-commit.com/#pre-commit-autoupdate)

## SEC-11 · Each release has a list of what it contains

- **Level:** nice · **Profile:** strict · **Applies:** the project publishes files
- **Why:** When a vulnerability is announced in a library, a user can tell from the bill of materials whether this release contains it.
- **Check:** The release has an SPDX or CycloneDX file among its assets, attested with `actions/attest` in SBOM mode (`sbom-path`).
- **Fix:** Generate the SBOM from the lock file in the release job, before the release is published.
- **Source:** [Using artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)

## SEC-12 · No security alert stays open

- **Level:** should · **Profile:** core
- **Why:** An alert is a known way in, and a week is enough to update, fix or dismiss it with a reason. Old open alerts teach everyone to ignore the next one.
- **Check:** `gh api repos/$REPO/dependabot/alerts?state=open`, `gh api repos/$REPO/code-scanning/alerts?state=open` and `gh api repos/$REPO/secret-scanning/alerts?state=open` list no alert older than 7 days. A list that GitHub does not keep, because its feature is off, is the business of GH-06, GH-07 and GH-09.
- **Fix:** Merge the update Dependabot proposes, or update by hand; fix the code CodeQL points to; revoke a leaked secret first, then close its alert. Dismiss an alert only with its reason: a false positive, or code that never runs. The files of a test or an eval, an old project kept old on purpose, are such code: dismiss their alerts as `not_used`, with a comment that names the fixture, and close the pull requests Dependabot opens for them.
- **Source:** [About Dependabot alerts](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-alerts); the week is a choice of this project

## SEC-13 · A new release waits before it is installed

- **Level:** should · **Profile:** core · **Applies:** a lock file of uv, Poetry, npm, pnpm, Yarn 2 or later, or Bun
- **Why:** The cooldown of Dependabot (SEC-03) holds back its own pull requests only. A person who runs `npm install`, or an agent that adds a package, takes what was published a minute ago. A day or more gives others the time to find a harmful release, and the registry the time to remove it: pnpm and Yarn wait a day by default.
- **Check:** The package manager of each lock file waits a day or more. A setting in the repository counts, not one in the home folder of a person: CI does not have it. For the lock file of a project in a folder of its own, the setting is in that folder.

  | Package manager | Setting, for 3 days | Waits by itself |
  | --- | --- | --- |
  | uv 0.9.17 or later | `exclude-newer = "3 days"` in `[tool.uv]` of `pyproject.toml`, or in `uv.toml` | no |
  | Poetry 2.4 or later | `min-release-age = 3` in `[solver]` of `poetry.toml` | no |
  | npm | `min-release-age=3` in `.npmrc` (days) | no |
  | pnpm | `minimumReleaseAge: 4320` in `pnpm-workspace.yaml` (minutes) | a day, from 11.0 |
  | Yarn | `npmMinimalAgeGate: 3d` in `.yarnrc.yml` | a day, from 4.15 |
  | Bun | `minimumReleaseAge = 259200` in `[install]` of `bunfig.toml` (seconds) | no |

  The version of pnpm or Yarn is read from `packageManager` in `package.json`.
- **Fix:** Add the line of the table; three days is what Dependabot waits by default. With uv, run `uv lock` afterwards: the lock file notes the time to wait, not a date, so it stays valid. A security fix may be younger than that, and its pull request then fails: exempt the one package until it is old enough (`exclude-newer-package = { NAME = false }` in uv, `min-release-age-exclude` in npm and Poetry, `minimumReleaseAgeExclude` in pnpm, `minimumReleaseAgeExcludes` in Bun, `npmPreapprovedPackages` in Yarn).
- **Source:** [Dependency cooldowns in uv](https://docs.astral.sh/uv/concepts/resolution/#dependency-cooldowns), [npm config](https://docs.npmjs.com/cli/v12/using-npm/config#min-release-age), [Supply chain security of pnpm](https://pnpm.io/supply-chain-security), [Yarn configuration](https://yarnpkg.com/configuration/yarnrc), [bunfig.toml](https://bun.sh/docs/runtime/bunfig), [Poetry configuration](https://python-poetry.org/docs/configuration/)

## SEC-14 · A person confirms each publication

- **Level:** should · **Profile:** core · **Applies:** a job publishes to a registry; a public repository, or npm's staged publishing
- **Why:** With trusted publishing nobody steals a token, but whoever can push a tag, or run code in the release workflow, still publishes. A version on PyPI or npm cannot be taken back from those who installed it. One click of a person stands between the two.
- **Check:** Each publishing job runs in an environment, and `gh api repos/$REPO/environments/<name>` lists `required_reviewers` in `protection_rules`; or the job runs `npm stage publish`, itself or in a script it calls, which waits until a maintainer approves the version with a second factor. In a private repository reviewers need GitHub Enterprise.
- **Fix:** In Settings → Environments, add a required reviewer to the environment that publishes. Or publish with `npm stage publish`, and approve each version on npm. By hand, one call sets the reviewer and keeps the tag policy of SEC-07, for it replaces every protection of the environment:

  ```bash
  gh api --method PUT repos/$REPO/environments/<name> \
    -F "reviewers[][type]=User" -F "reviewers[][id]=$(gh api user --jq .id)" \
    -F "deployment_branch_policy[protected_branches]=false" \
    -F "deployment_branch_policy[custom_branch_policies]=true"
  ```

  A person alone may approve their own release: leave `prevent_self_review` off. With several maintainers turn it on. For npm, `npm stage publish` in CI and `npm stage approve <stage-id>` by a person need npm 11.15 or later.
- **Source:** [Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments#required-reviewers), [Trusted publishing for npm](https://docs.npmjs.com/trusted-publishers), [Staged publishing](https://docs.npmjs.com/staged-publishing)

## SEC-15 · The files that steer agents have an owner and hide nothing

- **Level:** should · **Profile:** core · **Applies:** the repository holds such files
- **Why:** `CLAUDE.md`, `AGENTS.md`, the rules of an editor and the hooks of `.claude/` are read as instructions, or run, on the machine of whoever opens the repository with an agent. A change of one line there does more than a change of one line of code, and characters that no editor shows can carry a sentence only the agent reads.
- **Check:** Each of `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md`, `.mcp.json`, `.vscode/mcp.json`, `.cursorrules`, `.windsurfrules`, `.clinerules`, `.github/copilot-instructions.md` and everything in `.claude/`, `.cursor/`, `.codex/`, `.gemini/`, `.agents/`, `.windsurf/`, `.github/instructions/`, `.github/agents/` and `.github/prompts/` has an owner in `CODEOWNERS`, where the last line that matches counts. None holds a zero-width space, a mark that turns the direction of the text, a tag character (`U+E0000` to `U+E007F`) or two variation selectors in a row.
- **Fix:** A line `* @owner` is enough. With several maintainers, give these files the owners who would review a workflow, and turn on `require_code_owner_review` in `main.json`: without it CODEOWNERS only asks for a review, and nobody has to wait for it. A hidden character is taken out, and the change that brought it is read again: `git log -S` finds it.
- **Source:** [About code owners](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners), [GitHub warns about hidden Unicode text](https://blog.github.com/changelog/2025-05-01-github-now-provides-a-warning-about-hidden-unicode-text/)
