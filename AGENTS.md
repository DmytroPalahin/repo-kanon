# Instructions for coding agents

repo-kanon is an agent skill that audits a GitHub repository against 123 explained rules and sets it up to
that standard. This repository holds the skill (`skills/repo-kanon/`), its tests and its evals.

[CONTRIBUTING.md](CONTRIBUTING.md) is the manual of this repository; this file is the short version an
agent needs before it changes anything. Where the two differ, CONTRIBUTING.md wins: say so in the pull
request.

## Commands

| Command | What it does |
| --- | --- |
| `make setup` | the environment from the lock file, and the Git hooks |
| `make check` | what CI runs: the hooks on every file, the commit messages, the tests |
| `make test` | the tests only |
| `make audit` | the skill's own audit of this repository, in the strict profile |
| `make package` | what a release ships, in `dist/`: the skill (`repo-kanon.zip`) and the audit in one file (`repo-kanon.pyz`) |
| `make site` | the site of the rules, a page for each, in `dist/site/` |
| `make field` | the audit against the one of the last release, on 16 real repositories |
| `make validate` | the manifests of the plugin and of the marketplace, checked by Claude Code |
| `make` | every command, one line each |

Run `make check` before every push. A hook that rewrites files stops the commit: add them again and commit
again. Never skip a hook with `--no-verify`.

## Rules of this repository

- **Rule IDs never change.** A rule lives in four places that change together: its text in
  `skills/repo-kanon/references/<section>.md`, its line in `RULES_TABLE` and its check in
  `skills/repo-kanon/scripts/audit.py`, the templates of `assets/`, and a passing and a failing test.
- **The scripts use the standard library only** and run on Python 3.9: no new import from outside it, no
  syntax newer than 3.9 (ruff targets 3.9, the tests run on 3.9 to 3.15).
- **The audit is two files**: `audit.py` holds the rules and the report, `kanon_reader.py` how a repository
  is read (formats, git, GitHub, the class `Repo`). The second never imports the first, and each stays under
  262,144 bytes.
- **`SKILL.md` stays under 500 lines**, and its frontmatter `description` under 1,024 characters.
- **`tools/commit_msg.py` and `tools/changelog.py` are copies** of `skills/repo-kanon/assets/tools/`: change the
  asset, then copy it. `tools/field.py` and `tools/rule_pages.py` are this repository's own.
- **The version** is in `.claude-plugin/plugin.json`, `plugin.json`, the `metadata.version` of `SKILL.md` and `VERSION`
  in `audit.py`: change the four together, and with them the two calls of the action (`DmytroPalahin/repo-kanon@vX.Y.Z`)
  in `README.md` and in the template `repo-kanon.yml`.
- **`evals/*/files/` are projects with faults on purpose**: the hooks and the audit leave them out; do not
  "fix" them.
- No `# noqa` and no new ignore in the configuration of ruff or ty: fix the code.

## The path of a change

1. An issue first (`gh issue create`): **Problem**, **Proposal**, **Done when**.
2. A branch from an up-to-date `main`, named `<type>/<what>`: `fix/audit-empty-makefile`, `docs/release-steps`.
3. Small commits, one topic each, in the form of the next section.
4. A line in `CHANGELOG.md` under `## [Unreleased]`, in a commit of its own.
5. A pull request from the template, with `Closes #N`; then wait for the check `CI`.

## Commit messages

`<emoji> <type>(<scope>): <summary>`, in English, in the imperative, 100 characters at most. The scopes
are `skill`, `rules`, `audit`, `pin`, `templates`, `evals`, `docs`, `ci`:

```text
✨ feat(rules): add a rule for the cooldown of Dependabot
🐛 fix(audit): read a Makefile variable set with ?=
📝 docs(contributing): describe the evals
👷 ci(workflows): pin the actions
```

Types and emoji: ✨ feat, 🐛 fix, ⚡ perf, ♻️ refactor, 📝 docs, ✅ test, 🎨 style, 👷 ci and build,
🔧 chore, 🚀 chore(release), ⏪ revert. A breaking change adds 💥 after the emoji and `!` after the type.
Never rewrite published history.

## Ask first

An agent does none of these unless the person it works for asked for it in the conversation:

- merge a pull request, push to `main`, or push with `--force`;
- create, move or delete a tag, or publish a release;
- change a setting of GitHub, a ruleset, a secret or an environment (`make github-settings`,
  `make rulesets`, `gh api --method …`);
- bypass or switch off a check, a hook or a rule of the linters (`--no-verify`, a new ignore, `# noqa`);
- add a dependency, or change a lock file other than through the package manager;
- run the evals (`claude plugin eval`): they run agents and cost tokens.

## Where things are

| Path | What it holds |
| --- | --- |
| `skills/repo-kanon/` | the skill: `SKILL.md`, `references/`, `assets/`, `scripts/` |
| `action.yml` | the audit as a GitHub Action, for the CI of other repositories |
| `evals/` | the cases of `claude plugin eval` |
| `tests/` | the tests of the scripts, of the skill's files and of the cases |
| `tools/` | the checks of the repository: commit messages, changelog, the audit on real repositories, the site of the rules |
| `.claude-plugin/` | the manifests of the plugin and of the marketplace |
| `docs/ARCHITECTURE.md`, `docs/adr/` | how the project is built, and why |
| `.github/` | workflows, rulesets, issue forms, Dependabot |
