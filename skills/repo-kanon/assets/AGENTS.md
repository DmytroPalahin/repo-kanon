<!-- repo-kanon template (rules LAY-12, FLOW-13). Replace every {{…}} placeholder. When Claude
Code is used, CLAUDE.md holds one line: @AGENTS.md -->

# Instructions for coding agents

{{PROJECT}}: {{DESCRIPTION}}

[CONTRIBUTING.md](CONTRIBUTING.md) is the manual of this repository; this file is the short version an
agent needs before it changes anything. Where the two differ, CONTRIBUTING.md wins: say so in the pull
request.

## Commands

| Command | What it does |
| --- | --- |
| `make setup` | the environment from the lock file, and the Git hooks |
| `make check` | what CI runs: the hooks on every file, the commit messages, the tests |
| `make test` | the tests only |
| `make` | every command, one line each |

Run `make check` before every push. A hook that rewrites files stops the commit: add them again and commit
again. Never skip a hook with `--no-verify`.

## The path of a change

1. An issue first (`gh issue create`): **Problem**, **Proposal**, **Done when**.
2. A branch from an up-to-date `main`, named `<type>/<what>`: `fix/empty-config`, `docs/release-steps`.
3. Small commits, one topic each, in the form of the next section.
4. A line in `CHANGELOG.md` under `## [Unreleased]`, in a commit of its own.
5. A pull request from the template, with `Closes #N`; then wait for the check `CI`.

## Commit messages

`<emoji> <type>(<scope>): <summary>`, in English, in the imperative, 100 characters at most:

```text
✨ feat(cli): add the export command
🐛 fix(config): read an empty file
📝 docs(contributing): describe the release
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
- add a dependency, or change a lock file other than through the package manager.

## Where things are

| Path | What it holds |
| --- | --- |
| `src/` | the code |
| `tests/` | the tests |
| `tools/` | the checks of the repository: commit messages, changelog, audit |
| `docs/ARCHITECTURE.md`, `docs/adr/` | how the project is built, and why |
| `.github/` | workflows, rulesets, issue forms, Dependabot |
