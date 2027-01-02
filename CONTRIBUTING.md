# 🤝 Contributing

Thank you for taking the time. This file is the manual of the repository: how to set up a machine, how the
skill is built, which command does what, and how a change travels from an issue to a release.

## 🧭 Ground rules

- Every change reaches `main` through a pull request whose checks passed; nobody pushes to `main`.
- Every change starts with an issue that says what is wrong and what can be checked once it is fixed.
- Nothing private in a commit: no token, no password, no personal data, in the code, the tests, the
  templates or the projects of the evals. A secret that was pushed once stays in the history: revoke it at
  its service first.
- The ID of a rule (`CI-09`) never changes, and a rule that is dropped leaves its ID unused: people put
  them in `--skip`, in comments and in their own documents.
- The checks a contributor runs and the checks CI runs are the same commands: `make check` before a push.

## 🧰 Development setup

```bash
git clone https://github.com/DmytroPalahin/repo-kanon.git
cd repo-kanon
make setup        # the environment from the lock file, and the Git hooks
make              # every command, with one line each
```

| Tool | Why | Install |
| --- | --- | --- |
| Git, GNU Make | the history and the commands | your system |
| uv | the Python and the packages of `uv.lock` | <https://docs.astral.sh/uv/> |
| gh | issues, pull requests, the settings of GitHub | <https://cli.github.com/> |
| jq | `make release-check`, `make rulesets`, `make validate` | your package manager |
| Claude Code | `make validate` and the evals | <https://code.claude.com/> |
| lychee | `make links` only | <https://lychee.cli.rs/> |

### Pre-commit hooks

`make setup` installs three kinds of hooks: before a commit (the files of the commit), on its message
(the convention below), and before a push (the tests). `make lint` runs them all on every file, as CI does.

| Hooks | What they catch |
| --- | --- |
| `pre-commit-hooks` | a conflict marker, a file differing only by case, a broken link, a file over 1 MB, a private key, trailing spaces, CRLF, a commit on `main` |
| `gitleaks` | a token or a key in the commit, before it exists |
| `markdownlint-cli2` | the style of the documents, the skill and its references included |
| `check-jsonschema` | a misspelled key in a workflow, `dependabot.yml` or an issue form, and a job without `timeout-minutes` |
| `actionlint`, `zizmor`, `shellcheck` | an error or an injectable step in a workflow, a fragile shell script |
| ruff, ty, pytest | the format, the lint and the types of the scripts; the tests before a push |
| `commit-msg`, `changelog` | the form of the commit message and of `CHANGELOG.md` |

A hook that rewrites a file (spaces, end of file, format) stops the commit: add the files again and commit
again. `git commit --no-verify` skips the hooks, never the checks of CI.

## 🧩 How the skill is built

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) shows the parts. In short:

| Path | What it holds |
| --- | --- |
| `skills/repo-kanon/SKILL.md` | what the agent reads first: the modes, the profiles, the path from audit to report |
| `skills/repo-kanon/references/` | the catalogue: every rule with its **Why**, **Check**, **Fix** and **Source**, one file per section |
| `skills/repo-kanon/assets/` | the templates the skill copies into a repository |
| `skills/repo-kanon/scripts/` | `audit.py` with `kanon_reader.py`, and `pin_actions.py`: the standard library of Python 3.9 only |
| `tools/` | copies of `assets/tools/`, which this repository runs on itself; `field.py` and `rule_pages.py`, its own |
| `docs/site/` | the style and the search of the site of the rules |
| `evals/` | the cases of `claude plugin eval` |
| `tests/` | the tests of the scripts, of the skill's files and of the cases |

### A new rule, or a change to one

1. **The catalogue**: the rule in `references/<section>.md`, with its level, its profile, **Why**,
   **Check**, **Fix** and **Source**. The **Why** is for a person who has never heard of the problem. The
   **Source** is a page you opened that says so, or the words "a choice of this project".
   A must rule of `core` asks for the guard and not for our form of it
   ([ADR-0008](docs/adr/0008-what-a-must-rule-of-core-asks-for.md)); the form is for `strict`.
   `make site` builds its page in `dist/site/`. It knows paragraphs, tables, code in a fence of backticks,
   links, bold and italic with stars; it stops at a list, a quote, a heading, an image or a link by
   reference, and a test says so. An italic of underscores and a bare address stay as they are written.
2. **The audit**: its line in `RULES_TABLE` and its check in `scripts/audit.py`. A rule the script cannot
   judge returns `manual` with what to look at; one that does not apply returns `skip` with the reason.
   What the check has to read of a repository (a format, a command of git, an answer of GitHub) goes in
   `scripts/kanon_reader.py`, in the class `Repo` or next to it. The two files are one script
   ([ADR-0005](docs/adr/0005-the-audit-is-two-files.md)), and each stays under 262,144 bytes.
3. **The templates**: whatever `assets/` needs so that a repository set up by the skill passes the rule.
4. **The tests**: a repository that passes and one that fails, in `tests/`.
5. **The evals**, when the rule changes what an agent does: a grader in the case it concerns.

Keep `SKILL.md` under 500 lines: detail goes in a reference, which the agent reads when it needs it. The
scripts run on the `python3` of the person who uses the skill, from 3.9, with nothing installed
([ADR 0002](docs/adr/0002-scripts-use-the-standard-library-only.md)). `commit_msg.py` and `changelog.py` in `tools/` are
copies: change the file in `assets/tools/`, then copy it; a test compares them.

### The audit on real projects

A check that is right about the templates can still be wrong about a project that works in its own way. Two
things guard against that:

- **`tests/test_audit_projects.py`** holds six small projects, written for the test: Python with tox,
  TypeScript, Go, Rust, a monorepo and a site without releases. Each list of failures there is one that
  somebody has looked at. When a layout fools the audit, add it to one of them.
- **`make field`** audits the repositories of [`tools/field.txt`](tools/field.txt) at fixed commits, with the
  last release and with your copy, and counts the rules that changed their mind. Run it when you change a
  check, and before a release. It needs the network once, so CI does not run it.

```bash
make field
make field FIELD_ARGS='--rule DOC-06'            # what both versions say, to compare with the files
```

A failure that appears there is a question to the audit, not to the project: open the files before you
believe it, and name no project as a bad example.

### The evals

Each case of [`evals/`](evals) starts from a small project in `files/` (`place-files.sh` copies it and makes
the first commit), gives the agent a prompt (`prompt.md`), and grades the result (`graders/`, one statement
per file). They run an agent and cost tokens, so CI does not run them:

```bash
claude plugin eval . --scaffold --runs 1                        # every case, with and without the skill
claude plugin eval . --scaffold --runs 1 --case harden-ci-keep-tools
```

The results go to `evals/results/`, which Git ignores. A case is worth adding when an agent without the
skill gets something wrong that the skill gets right, or the other way round.

## 🔀 Issues and pull requests

```bash
gh issue create                                  # 1. the issue: Problem, Proposal, Done when
git switch -c fix/<what-it-fixes>                # 2. a branch from an up-to-date main: <type>/<what>
git commit -m "🐛 fix(audit): read an empty Makefile"  # 3. small commits, one topic each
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

What an agent may do in this repository, and what it asks first, is in [AGENTS.md](AGENTS.md).

## 🤖 Automation

| When | What runs | Configured in |
| --- | --- | --- |
| Before a commit and a push | the hooks above | [`.pre-commit-config.yaml`](.pre-commit-config.yaml) |
| On every pull request and on `main` | **Lint** (with the audit of this repository by its own skill), **Test** on Python 3.9 to 3.15 and on macOS, **Package**, **Dependency review**, then **CI**: one result, required to merge | [`ci.yml`](.github/workflows/ci.yml) |
| On a version tag `vX.Y.Z` | the jobs of CI, then the release: `repo-kanon.zip` and `repo-kanon.pyz`, attested and published | [`release.yml`](.github/workflows/release.yml) |
| On a change of a Markdown file, and every Monday | the links of the documents | [`links.yml`](.github/workflows/links.yml) |
| Every week, and on `main` | OpenSSF Scorecard | [`scorecard.yml`](.github/workflows/scorecard.yml) |
| On every pull request and on `main` | the audit of this repository by the last release of the action, as a user gets it; not required to merge | [`repo-kanon.yml`](.github/workflows/repo-kanon.yml) |
| On `main`, when a rule or the site changes | the site of the rules, on GitHub Pages | [`site.yml`](.github/workflows/site.yml) |
| On the 1st and the 15th of the month | Dependabot: one pull request per group of updates | [`dependabot.yml`](.github/dependabot.yml) |

- Every action is pinned to a commit hash, with its version in a comment: a tag can be moved to other code,
  a commit cannot. GitHub refuses a run that calls an action by tag.
- Each workflow starts with `permissions: {}`, and each job asks for what it needs.
- The machines of macOS sometimes die in the middle of a job, without a log. GitHub cancels the job at its time
  limit, and **Test (macOS, second machine)** runs the tests again, once. A test that failed is not repeated. The
  run itself then reads "cancelled" while its **CI** job is green: a merge and a release look at **CI**.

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

`make pages` turns on GitHub Pages for the workflow [`site.yml`](.github/workflows/site.yml) and sets the
address of the site as the homepage of the repository. The owner runs it once: after it, every change of
a rule on `main` publishes the site again.

## 📦 Dependencies

| Kind | Pinned in | Updated by |
| --- | --- | --- |
| The tools of development (pytest, ruff, ty, pre-commit) | `pyproject.toml` (lowest versions) and `uv.lock` (exact versions and hashes) | Dependabot, or `make update` |
| GitHub Actions | the workflows, by commit hash | Dependabot |
| Hooks | the `rev` of `.pre-commit-config.yaml` | Dependabot, or `make update` |
| Claude Code, for `make validate` in CI | `CLAUDE_CODE` in `ci.yml` | by hand |

The skill itself has no dependency. Dependabot proposes a version once it is a week old: a compromised
release is usually withdrawn sooner.

## 📝 Commit messages

One emoji for the type, then the type with its scope in brackets, then a short summary in English, in the
imperative ([Conventional Commits](https://www.conventionalcommits.org)). The scopes are the parts of the
repository: `skill`, `rules`, `audit`, `pin`, `templates`, `evals`, `docs`, `ci`.

```text
🐛 fix(audit): read a Makefile variable set with ?=
```

| Emoji | Type | Use it for |
| :---: | --- | --- |
| ✨ | `feat` | a new rule, check, template or mode |
| 🐛 | `fix` | a bug fix |
| ⚡ | `perf` | faster or lighter, same behaviour |
| ♻️ | `refactor` | restructured code, same behaviour |
| 📝 | `docs` | documentation only |
| ✅ | `test` | tests or evals only |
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
| major | a rule ID or an option of a script that people rely on changes or goes away |
| minor | a new rule, template, stack or mode of the skill |
| patch | a fix, a clearer text, or an improvement of what is there: a check, the report, a template |

The version is written in `.claude-plugin/plugin.json`, in `plugin.json`, in the `metadata.version` of
`SKILL.md` and in `VERSION` of `audit.py` (which prints it in its report); a test keeps the four equal. The
README and the template `repo-kanon.yml` call the action at that version (`DmytroPalahin/repo-kanon@vX.Y.Z`),
and a test keeps them with it. A release is a pull request, then a tag on its merge commit:

1. On a branch `chore/release-X.Y.Z`: rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD`, add an empty
   `## [Unreleased]`, update the links at the bottom, set the version in the four files and in the two calls
   of the action, and commit: `🚀 chore(release): X.Y.Z`.
2. Merge the pull request once CI is green.
3. Tag the merge commit:

   ```bash
   git switch main && git pull
   make release-check VERSION=X.Y.Z              # the version and its notes, committed, on main
   git tag -s vX.Y.Z -m "repo-kanon X.Y.Z"
   git push origin vX.Y.Z
   ```

The *Release* workflow runs the checks of CI on the tag, then packs, attests and publishes
`repo-kanon.zip`, the skill, and `repo-kanon.pyz`, the audit in one file. A release tag is never moved: a
release that went wrong is fixed by the next patch version.

## 🩹 Troubleshooting

| Symptom | Fix |
| --- | --- |
| A hook rewrote files and the commit stopped | `git add` the files again, then commit again |
| `uv sync` refuses: the lock file is out of date | `uv lock`, then commit `uv.lock` |
| A pull request waits for `CI` for ever | the workflow did not run: look at the **Actions** tab |
| A commit shows as unverified | the email of git, of the signing key and of GitHub differ |
| `make audit` fails on a file of the templates | the templates are excluded on purpose: run the audit on a repository the skill set up |
| `claude plugin validate --strict` warns that `CLAUDE.md` is not loaded | expected: that file is for the people who work here, not context the plugin ships; `make validate` lets that one warning through and fails on any other |
| `make audit` fails SEC-02 | `gh extension install github/gh-actions-lock`, then `gh actions-lock`, and commit `.github/workflows/actions.lock` |
