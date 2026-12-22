<!-- repo-kanon template (rule DOC-03). Replace every {{…}} placeholder, adapt the tables to
the project, and delete the parts it does not have. With the core profile and no emoji in
the history, drop the emoji column of the commit table. -->

# 🤝 Contributing

Thank you for taking the time. This file is the manual of the repository: how to set up a machine, which
command does what, and how a change travels from an issue to a release.

## 🧭 Ground rules

- Every change reaches `main` through a pull request whose checks passed; nobody pushes to `main`.
- Every change starts with an issue that says what is wrong and what can be checked once it is fixed.
- Nothing private in a commit: no token, no password, no personal data, in the code, the tests or their
  fixtures. A secret that was pushed once stays in the history: revoke it at its service first.
- The checks a contributor runs and the checks CI runs are the same commands: `make check` before a push.

## 🧰 Development setup

```bash
git clone https://github.com/{{REPO}}.git
cd {{REPO_NAME}}
make setup        # the environment from the lock file, and the Git hooks
make              # every command, with one line each
```

| Tool | Why | Install |
| --- | --- | --- |
| Git, GNU Make | the history and the commands | your system |
| uv | the Python and the packages of `uv.lock` | <https://docs.astral.sh/uv/> |
| gh | issues, pull requests, the settings of GitHub | <https://cli.github.com/> |
| lychee | `make links` only | <https://lychee.cli.rs/> |

### Pre-commit hooks

`make setup` installs three kinds of hooks: before a commit (the files of the commit), on its message
(the convention below), and before a push (the tests). `make lint` runs them all on every file, as CI does.

| Hooks | What they catch |
| --- | --- |
| `pre-commit-hooks` | a conflict marker, a file differing only by case, a broken link, a file over 1 MB, a private key, trailing spaces, CRLF |
| `gitleaks` | a token or a key in the commit, before it exists |
| `markdownlint-cli2` | the style of the documents |
| `check-jsonschema` | a misspelled key in a workflow, `dependabot.yml` or an issue form, and a job without `timeout-minutes` |
| `actionlint`, `zizmor`, `shellcheck` | an error or an injectable step in a workflow, a fragile shell script |
| ruff, ty, pytest | the format, the lint and the types of the code; the tests before a push |
| `commit-msg` | the form of the commit message |

A hook that rewrites a file (spaces, end of file, format) stops the commit: add the files again and commit
again. `git commit --no-verify` skips the hooks, never the checks of CI.

## 🔀 Issues and pull requests

```bash
gh issue create                                  # 1. the issue: Problem, Proposal, Done when
git switch -c fix/<what-it-fixes>                # 2. a branch from an up-to-date main: <type>/<what>
git commit -m "🐛 fix(cli): print the help"      # 3. small commits, one topic each
git push -u origin fix/<what-it-fixes>           # 4. the branch on GitHub
gh pr create                                     # 5. the pull request, from its template: CI starts
gh pr merge --merge --delete-branch              # 6. once CI is green: merge, delete the branch
git switch main && git pull                      # 7. main, with the merge
```

- An issue says what is wrong today (**Problem**), what is proposed (**Proposal**), and what can be checked
  once it is done (**Done when**). A security weakness goes to the private form of [SECURITY.md](SECURITY.md).
- Without write access, fork the repository first (`gh repo fork --clone`) and stop at step 5.
- The pull request names the issue it closes (`Closes #123`) and adds a line to `CHANGELOG.md` under
  `## [Unreleased]`. Its template has four parts: **What changes**, **Checks**, **What no check covers**
  and **Documentation**.

### Help from an AI

An AI may help with any part of a contribution. The person who opens the pull request answers for all of it:

- You have read every line, run it, and can explain it without the AI.
- The pull request says where an AI helped, in one sentence. Completion of single lines needs no word.
- You answer the review yourself. Comments that an agent posts on its own are closed.

## 🤖 Automation

| When | What runs | Configured in |
| --- | --- | --- |
| Before a commit and a push | the hooks above | [`.pre-commit-config.yaml`](.pre-commit-config.yaml) |
| On every pull request and on `main` | **Lint**, **Test**, **Build**, **Dependency review**, then **CI**: one result, required to merge | [`ci.yml`](.github/workflows/ci.yml) |
| On a version tag `vX.Y.Z` | the jobs of CI, then the release: built, attested, published | [`release.yml`](.github/workflows/release.yml) |
| On a change of a Markdown file, and every Monday | the links of the documents | [`links.yml`](.github/workflows/links.yml) |
| On the 1st and the 15th of the month | Dependabot: one pull request per group of updates | [`dependabot.yml`](.github/dependabot.yml) |

- Every action is pinned to a commit hash, with its version in a comment: a tag can be moved to other code,
  a commit cannot. GitHub refuses a run that calls an action by tag.
- Each workflow starts with `permissions: {}`, and each job asks for what it needs.

## 🔒 Branch and tag rules

Two rulesets, kept as files in [`.github/rulesets/`](.github/rulesets) and sent to GitHub with
`make rulesets` (`make rulesets-check` compares them):

| Ruleset | Protects | Rules |
| --- | --- | --- |
| `main` | the default branch | no deletion, no force push, signed commits, changes through a pull request merged with a merge commit or a squash, the check `CI` passed on an up-to-date branch |
| `release tags` | the tags `v*` | no deletion, no move, no update |

The owner can merge their own pull request without a review, but never push to `main` directly.

### Signed commits

```bash
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519.pub
git config --global commit.gpgsign true
git config --global tag.gpgsign true
```

Add the same public key to GitHub as a **signing key** (Settings → SSH and GPG keys). The email of git, of
the key and of the GitHub account must be the same, or GitHub shows the commit as unverified.

## 🔐 Security settings

Kept on GitHub only, applied by `make github-settings`:

| Setting | What it does |
| --- | --- |
| Secret scanning and push protection | an alert for each secret in the history; a push that carries one is refused |
| Dependabot alerts and security updates | a pull request as soon as a dependency has a known vulnerability |
| Private vulnerability reporting | the form [SECURITY.md](SECURITY.md) sends a reporter to |
| Code scanning (CodeQL default setup) | the code and the workflows are analysed on every pull request |
| Actions pinned to a full commit hash | a run that calls an action by tag is refused |
| Read-only token, no approval by workflows | a run can only read the repository unless a job asks for more |
| Approval for every outside contributor | the workflows of a pull request from outside wait for a maintainer |
| Three open pull requests for each outside contributor | the list stays short enough to be read |

`make actions-policy` makes GitHub refuse a run started by an event that no workflow uses. A workflow that
needs a new event adds it to `EVENTS` in the `Makefile`, and the owner runs the command.

`make immutable-releases` locks the files and the tag of every future release; it is kept apart because
it cannot be undone for the releases published meanwhile.

## 📦 Dependencies

| Kind | Pinned in | Updated by |
| --- | --- | --- |
| Packages of the project | the manifest (lowest versions) and the lock file (exact versions and hashes) | Dependabot, or `make update` |
| GitHub Actions | the workflows, by commit hash | Dependabot |
| Hooks | the `rev` of `.pre-commit-config.yaml` | Dependabot, or `make update` |

Dependabot proposes a version once it is a week old: a compromised release is usually withdrawn sooner.

## 📝 Commit messages

One emoji for the type, then the type with its scope in brackets, then a short summary in English, in the
imperative ([Conventional Commits](https://www.conventionalcommits.org)):

```text
🐛 fix(cli): print the help when no command is given
```

| Emoji | Type | Use it for |
| :---: | --- | --- |
| ✨ | `feat` | a new feature, command or setting |
| 🐛 | `fix` | a bug fix |
| ⚡ | `perf` | faster or lighter, same behaviour |
| ♻️ | `refactor` | restructured code, same behaviour |
| 📝 | `docs` | documentation only |
| ✅ | `test` | tests only |
| 🎨 | `style` | formatting, no change of logic |
| 👷 | `ci`, `build` | pipelines, tooling, dependencies |
| 🔧 | `chore` | configuration and housekeeping |
| 🚀 | `chore(release)` | a release commit |
| ⏪ | `revert` | a revert |

- One topic per commit. A breaking change adds 💥 after the emoji and `!` after the type.
- The hook checks the type, the form, a subject of 100 characters at most and an empty second line; the
  emoji and the scope are not required by it. Messages Git writes itself (`Merge …`, `Revert "…"`) pass.
- Published history is never rewritten to change a message.

## 📓 Changelog and releases

[`CHANGELOG.md`](CHANGELOG.md) follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/):

| Part | Changes when |
| --- | --- |
| major | something a user relies on breaks |
| minor | something new, nothing breaks |
| patch | a fix |

A release is a pull request, then a tag on its merge commit:

1. On a branch `chore/release-X.Y.Z`: rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD`, add an empty
   `## [Unreleased]`, update the links at the bottom, set the version in the manifest, update the lock
   file, and commit: `🚀 chore(release): X.Y.Z`.
2. Merge the pull request once CI is green.
3. Tag the merge commit:

   ```bash
   git switch main && git pull
   make release-check VERSION=X.Y.Z              # the version and its notes, committed, on main
   git tag -s vX.Y.Z -m "{{PROJECT}} X.Y.Z"
   git push origin vX.Y.Z
   ```

The *Release* workflow runs the checks of CI on the tag, then builds, attests and publishes. A release tag
is never moved: a release that went wrong is fixed by the next patch version.

## 🩹 Troubleshooting

| Symptom | Fix |
| --- | --- |
| A hook rewrote files and the commit stopped | `git add` the files again, then commit again |
| `uv sync` refuses: the lock file is out of date | `uv lock`, then commit `uv.lock` |
| A pull request waits for `CI` for ever | the workflow did not run: look at the **Actions** tab, or a path filter |
| A commit shows as unverified | the email of git, of the signing key and of GitHub differ |
