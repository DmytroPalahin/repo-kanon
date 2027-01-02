# CI/CD workflows

The workflows under `.github/workflows/`: what runs on a pull request, what runs on a tag, and how each one is kept from doing harm. Read this file when an audit reaches the workflows, or when one of them is written.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

Never copy a commit hash of an action from a template or from memory: resolve it when the workflow is written (`security.md`, SEC-01).

## CI-01 · CI runs on every pull request and every push to the default branch

- **Level:** must · **Profile:** starter
- **Why:** A required check that does not run leaves the pull request waiting for ever; a check that runs on some files only proves nothing about the others.
- **Check:** `.github/workflows/ci.yml` triggers on `pull_request` and on `push` to the default branch, whatever its name, without `paths` or `paths-ignore`. In `strict` it can also be started by hand (`workflow_dispatch`).
- **Fix:** Start from `assets/github/workflows/ci.yml`. Skip work inside a job, never the whole workflow.
- **Source:** [Troubleshooting required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)

## CI-02 · The token can do nothing unless a job asks

- **Level:** must · **Profile:** starter
- **Why:** Every step of every job holds the token. A compromised action can only do what the token allows.
- **Check:** Every workflow starts with `permissions: {}`, and each job lists the scopes it needs (`contents: read` for most). In `core`, a workflow whose token can only read passes too (`permissions: contents: read`), and so does one whose every job states its own permissions; `strict` asks for the line itself.
- **Fix:** Add the line at the top, then the smallest `permissions` block to each job. The repository default is set to read-only too (`github-settings.md`, GH-10).
- **Source:** [Secure use of Actions](https://docs.github.com/en/actions/reference/security/secure-use), [permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions)

## CI-03 · Every job has a time limit

- **Level:** should (must in strict) · **Profile:** starter
- **Why:** The default is 360 minutes. A job that hangs blocks the merge and burns the minutes of the account.
- **Check:** Every job has `timeout-minutes` (the `check-github-workflows-require-timeout` hook enforces it).
- **Fix:** Set it to about three times the usual duration of the job.
- **Source:** [timeout-minutes](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idtimeout-minutes)

## CI-04 · Checkout does not keep the token on disk

- **Level:** should (must in strict) · **Profile:** starter
- **Why:** By default `actions/checkout` stores the token for later git commands, where an artifact or a later step can pick it up.
- **Check:** Every `actions/checkout` step sets `persist-credentials: false`, unless a later step of the same job pushes and says so in a comment (zizmor: `artipacked`).
- **Fix:** Add the input.
- **Source:** [artipacked of zizmor](https://docs.zizmor.sh/audits/#artipacked)

## CI-05 · One last job gathers the result of all the others

- **Level:** should · **Profile:** core
- **Why:** The ruleset requires one check by name. Jobs can then be added, renamed or put in a matrix without touching the ruleset, and a skipped or cancelled job does not pass silently.
- **Check:** The last job of CI is named `CI`, needs every other job, runs with `if: always()`, and fails unless every result in `needs.*.result` is `success`. In `core` the job may have another name, and a CI of one job without a matrix needs none: that job is the check. In `strict` the ruleset requires the context `CI` from the GitHub Actions app (`integration_id: 15368`).
- **Fix:** Copy the job from `assets/github/workflows/ci.yml`. A test keeps its `needs` complete (`tests.md`, TST-09).
- **Source:** [Troubleshooting required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)

## CI-06 · A new push cancels the run it makes useless

- **Level:** should · **Profile:** core
- **Why:** Three pushes to a pull request should give one result, not three queued runs.
- **Check:** CI has `concurrency` with a group built from `github.workflow` and `github.ref`, cancelling in progress for pull requests only. In `core` any group counts that names the workflow or a text of its own and is the same for two pushes to one pull request (`github.head_ref`, `github.event.pull_request.number`), and so does `cancel-in-progress: true` when the group falls back to `|| github.sha` or `|| github.run_id`, which no two pushes share. The release workflow has its own group and never cancels; one workflow for both is fine while it cancels for pull requests only.
- **Fix:** When the release workflow calls CI as a reusable workflow, `github.workflow` inside CI is the name of the caller. Give the release job a group with another prefix (`publish-…`), or the two wait for each other.
- **Source:** [Concurrency of workflows](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)

## CI-07 · The lint job runs every hook on every file, and checks the commits

- **Level:** should (must in strict) · **Profile:** core
- **Why:** A hook can be skipped on a machine; it cannot be skipped in CI.
- **Check:** A job runs `pre-commit run --all-files --show-diff-on-failure` (or `make lint`), and on a pull request validates the messages of the commits it adds (`make commits`).
- **Fix:** Cache the environments of pre-commit by the hash of `.pre-commit-config.yaml`; fetch enough history for the commit check (`fetch-depth: 0`).
- **Source:** [pre-commit in CI](https://pre-commit.com/#usage-in-continuous-integration)

## CI-08 · Dependencies are installed from the lock file only

- **Level:** should (must in strict) · **Profile:** starter · **Applies:** the repository has a lock file
- **Why:** An install that may update the lock file tests versions nobody reviewed.
- **Check:** Every install in a workflow refuses an out-of-date lock file: `UV_LOCKED=1` or `uv sync --locked`, `npm ci`, `pnpm install --frozen-lockfile`. The lock file of a project in a folder of its own counts: with `backend/uv.lock`, the installs of uv are asked the same.
- **Fix:** Set the variable at the workflow level, or use the strict command.
- **Source:** [npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci), [UV_LOCKED](https://docs.astral.sh/uv/reference/environment/#uv_locked)

## CI-09 · No value from an event is pasted into a script

- **Level:** must · **Profile:** starter
- **Why:** A title, a branch name or a comment is written by whoever opens the pull request. Inside `run:`, `${{ … }}` is pasted before the shell reads it, so a title can become a command.
- **Check:** No `run:` block contains `${{ github.event.* }}`, `${{ github.head_ref }}` or `${{ inputs.* }}` (zizmor: `template-injection`).
- **Fix:** Pass the value through `env:` and use it as a quoted shell variable.
- **Source:** [Script injections](https://docs.github.com/en/actions/concepts/security/script-injections), [template-injection of zizmor](https://docs.zizmor.sh/audits/#template-injection)

## CI-10 · No privileged trigger runs code from a pull request

- **Level:** must · **Profile:** starter
- **Why:** `pull_request_target` and `workflow_run` hold the secrets and a write token. Checking out the code of a fork there and running it is the "pwn request" behind several supply-chain attacks.
- **Check:** No workflow that runs on `pull_request_target` or `workflow_run` fetches the code of a pull request (a checkout of its head, `gh pr checkout`) without a condition that keeps forks out. One that does not is read by a person: it treats the title, the branch and the artifacts as data and runs none of their content. `strict` accepts no `pull_request_target` at all. In both profiles no checkout sets `allow-unsafe-pr-checkout` (zizmor: `dangerous-triggers`). Since 2 December 2026 GitHub blocks `pull_request_target` by default in public repositories, and `actions/checkout` v7 refuses the code of a fork under these triggers.
- **Fix:** Use `pull_request`. A workflow that really needs the trigger (labelling, comments) checks out nothing from the pull request, and is allowed by an Actions policy scoped to that one file.
- **Source:** [Preventing pwn requests](https://securitylab.github.com/resources/github-actions-preventing-pwn-requests/)

## CI-11 · A release is built from a version tag, after CI passes, without a cache

- **Level:** should · **Profile:** core · **Applies:** the project makes releases
- **Why:** The files people download must come from reviewed code and from nothing a pull request could have left behind.
- **Check:** `release.yml` runs only on tags matching `v[0-9]+.[0-9]+.[0-9]+`. Its first job calls CI as a reusable workflow; the release job needs it, checks the tag (`make release-check`, or a step of its own that compares the tag with the version), builds once, uses no cache (zizmor: `cache-poisoning`; `setup-node` caches by itself when package.json names its package manager, so it needs `package-manager-cache: false`), attests the files (`actions/attest`, or `pypa/gh-action-pypi-publish`, which attests what it uploads) and creates the release.
- **Fix:** Start from `assets/github/workflows/release.yml`.
- **Source:** [cache-poisoning of zizmor](https://docs.zizmor.sh/audits/#cache-poisoning), [Reusing workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows)

## CI-12 · Write permissions exist only in the job that publishes

- **Level:** must · **Profile:** starter · **Applies:** the project makes releases or publishes a package
- **Why:** A test job with `contents: write` turns any compromised test dependency into a release.
- **Check:** Only the release job asks for `contents: write`, `id-token: write`, `attestations: write` or `artifact-metadata: write`. Another job may ask for what its own work needs: `contents: write` when it commits, opens a pull request or makes a release; `id-token: write` in a workflow that uploads no package, since a registry trusts one workflow by its name. Where a workflow uploads a package too, only the actions that prove an identity may have it: Scorecard (`security.md`, SEC-08), GitHub Pages (`actions/deploy-pages`), and the sign-in to crates.io, RubyGems or NuGet. A job that uploads to a registry runs in an `environment` (`security.md`, SEC-07).
- **Fix:** Move the permissions to the job, and split building from publishing when the build runs code of dependencies.
- **Source:** [Secure use of Actions](https://docs.github.com/en/actions/reference/security/secure-use), [permissions of a job](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idpermissions)

## CI-13 · Actions of the same repository are called with `$/`

- **Level:** nice · **Profile:** strict · **Applies:** a workflow calls an action or a workflow of its own repository
- **Why:** `$/` resolves to the repository at the running commit, needs no checkout, and keeps internal calls pinned when callers pin by commit. `./` runs whatever happens to be in the workspace.
- **Check:** Calls inside the repository use `$/path` (no `@ref`) rather than `./path` or `OWNER/REPO/…@ref`.
- **Fix:** Replace the reference. It needs runner 2.336.0 or newer and is not available on GitHub Enterprise Server. If the installed actionlint does not know the syntax yet, add a narrow exception to `.github/actionlint.yaml` with that reason.
- **Source:** [uses of a step](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstepsuses)

## CI-14 · Container images are pinned by digest

- **Level:** should · **Profile:** core · **Applies:** a workflow uses a container or a service
- **Why:** An image tag moves like a git tag, and no lock file of actions covers images.
- **Check:** Every `container:`, `services.*.image` and `docker://` reference ends with `@sha256:…` (zizmor: `unpinned-images`).
- **Fix:** Resolve the digest with `docker buildx imagetools inspect <image>:<tag>`, keep the tag in a comment, and let Dependabot (`docker` or `docker-compose`) update both.
- **Source:** [unpinned-images of zizmor](https://docs.zizmor.sh/audits/#unpinned-images), [Pinning the base image](https://docs.docker.com/build/building/best-practices/#pin-base-image-versions)

## CI-15 · A stranger cannot put an agent with rights to work

- **Level:** must · **Profile:** starter · **Applies:** a workflow runs an agent (Claude Code, Codex, Gemini CLI, OpenCode, Copilot CLI)
- **Why:** An agent reads the issue, the comment or the pull request that started it, and may take a sentence in it for an instruction. Whoever wrote that sentence then acts with everything the agent holds. In February 2026 a researcher showed that the title of one issue was enough to reach the publishing tokens of Cline: its triage agent answered to everyone and could run any command. Eight days later a version its authors had not made was on npm.
- **Check:** For each step that runs an agent, two questions. Can a stranger start it? Yes when the workflow answers to `issues`, `issue_comment`, `discussion`, `discussion_comment`, `pull_request_target`, `pull_request_review`, `pull_request_review_comment` or `workflow_run`, and nothing asks who is there. `anthropics/claude-code-action` and `openai/codex-action` ask by themselves, unless `allowed_non_write_users`, `allowed_bots` or `allow-users` holds a `*`; for the others a condition has to ask (`author_association`, `github.actor ==`, a label that only a maintainer sets). What does it hold? It fails with a write permission beyond issues, pull requests and discussions, with the default token of a workflow that states no permissions, with a secret other than the key of the model, with `cache-mode: write`, or with a tool that runs any command (`Bash` without a pattern, `--yolo`, `--dangerously-skip-permissions`). Words of the event pasted into the prompt (`github.event.issue.title`) make it worse and are named too.
- **Fix:** Close the door first: take the `*` out, or add `if: contains(fromJSON('["OWNER", "MEMBER", "COLLABORATOR"]'), github.event.comment.author_association)`. When strangers are the point, as in the triage of new issues, let the agent hold nothing: `permissions: {contents: read, issues: write}`, `github_token: ${{ secrets.GITHUB_TOKEN }}`, a list of tools such as `--allowedTools "Bash(gh issue view:*),Bash(gh issue edit:*)"`, the number of the issue in the prompt and never its text, and no job of a release in the same workflow. The audit reads one file at a time: an agent in a reusable workflow is judged by the person who reads the workflow that calls it.
- **Source:** [Security of claude-code-action](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md), [Secure use of GitHub Actions](https://docs.github.com/en/actions/reference/security/secure-use), [Clinejection](https://adnanthekhan.com/posts/clinejection/)
