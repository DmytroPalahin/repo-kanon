# repo-kanon

[![CI](https://github.com/DmytroPalahin/repo-kanon/actions/workflows/ci.yml/badge.svg)](https://github.com/DmytroPalahin/repo-kanon/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/DmytroPalahin/repo-kanon/badge)](https://scorecard.dev/viewer/?uri=github.com/DmytroPalahin/repo-kanon)
[![License: MIT](https://img.shields.io/github/license/DmytroPalahin/repo-kanon)](LICENSE)

![repo-kanon: a standard for GitHub repositories, as an agent skill](docs/assets/social-preview.png)

An agent skill that audits a GitHub repository against **117 explained rules** and sets it up to that
standard: CI/CD, supply-chain security, rulesets, pre-commit, documents, and the path of a change from an
issue to a release. It does the work, says what it does, and explains why each rule exists.

*κανών* (kanon), Greek: a measuring rod; a rule; a standard.

## ✨ What it does

Ask your agent to *"check my repository"* or *"set this repo up properly"*. The skill then:

1. **Looks** at what is there: the stack, package or application, releases, public or private, the
   conventions already in place. It never replaces a convention the project already has.
2. **Audits** with a script that needs nothing but Python 3.9: every rule passes, fails, needs a human
   (`manual`), or does not apply (`skip`, with the reason).
3. **Plans**: the files to add, the files to change and why, the GitHub settings to change, the rules left out.
4. **Applies** the files from its templates, adapted to the project, and pins every action to a commit it
   resolved itself.
5. **Changes GitHub settings** (rulesets, secret scanning, code scanning, merge methods) only after you say
   yes, one group at a time.
6. **Verifies** by running the checks it added, and **reports** what is left for you to do by hand.

```text
$ python3 skills/repo-kanon/scripts/audit.py --profile core --only ci,security

✗ fail 19 · ✓ pass 0 · ? manual 0 · - skip 3

## To fix, most important first

1. **CI-02** (must) The token can do nothing unless a job asks
1. **CI-03** (must) Every job has a time limit
1. **CI-09** (must) No value from an event is pasted into a script
1. **CI-10** (must) No privileged trigger runs code from a pull request
1. **SEC-01** (must) Every action is pinned to a full commit hash
1. **SEC-06** (must) Packages are published without a stored token
…
```

## 🧭 What it covers

| Section | Rules | For example |
| --- | ---: | --- |
| [Repository layout](skills/repo-kanon/references/structure.md) | 12 | `.gitignore`, `.gitattributes`, `.editorconfig`, one command per task in a `Makefile` |
| [Quality gates](skills/repo-kanon/references/quality.md) | 14 | pre-commit hooks for files, commit messages and pushes; linters, types, secrets |
| [Tests](skills/repo-kanon/references/tests.md) | 12 | every supported runtime in the matrix, coverage, the built package tested |
| [CI/CD workflows](skills/repo-kanon/references/ci.md) | 14 | read-only tokens, time limits, no script injection, no `pull_request_target` trap |
| [Supply chain](skills/repo-kanon/references/security.md) | 12 | actions pinned to commits, Dependabot with a cooldown, trusted publishing, open alerts |
| [Documents](skills/repo-kanon/references/docs.md) | 17 | a README that shows the project, CONTRIBUTING, SECURITY, SUPPORT, CHANGELOG |
| [The path of a change](skills/repo-kanon/references/workflow.md) | 16 | issue → branch → pull request, Conventional Commits, SemVer, triage |
| [Settings on GitHub](skills/repo-kanon/references/github-settings.md) | 20 | rulesets, secret scanning, private vulnerability reporting, labels |

Each rule has an ID that never changes (`CI-09`), a level (**must**, **should**, **nice**), and three parts:
**Why** it matters, how to **Check** it, and how to **Fix** it. A
[guide](skills/repo-kanon/references/presentation.md) puts together how the page of a repository looks and
how a project is kept: the `.github` folder, labels, releases, and a weekly routine of upkeep.

## 📦 Install

**Claude Code**, as a plugin:

```text
/plugin marketplace add DmytroPalahin/repo-kanon
/plugin install repo-kanon@repo-kanon
```

**Any agent that reads skills** (Claude Code, Cursor, Codex, Gemini CLI and others), with the
[skills](https://github.com/vercel-labs/skills) command line:

```bash
npx skills add DmytroPalahin/repo-kanon
```

**By hand**: download `repo-kanon.zip` from the
[latest release](https://github.com/DmytroPalahin/repo-kanon/releases/latest), check where it came from
with `gh attestation verify repo-kanon.zip --repo DmytroPalahin/repo-kanon`, and unpack it into your
agent's skills folder (`~/.claude/skills/` for Claude Code), or upload it where claude.ai manages skills.

The skill needs `git` and Python 3.9 or newer. To read and change the settings that live on GitHub, it
needs the [`gh`](https://cli.github.com/) command line, signed in.

## 🚀 Use

Talk to your agent as you would to a colleague, or call the skill by name:

| Ask | What happens |
| --- | --- |
| *"What is my repository missing?"* or `/repo-kanon audit` | the report and a plan; nothing changes |
| *"Set this repository up"* or `/repo-kanon setup` | audit, plan, then the files; GitHub settings after a yes |
| `/repo-kanon security` | one section: audit and fix the supply chain only |
| `/repo-kanon CI-09` | one rule: explain it, check it, fix it |
| `/repo-kanon setup strict` | the strict profile below |

As a Claude Code plugin, the command is `/repo-kanon:repo-kanon`.

### Profiles

| | `core` | `strict` |
| --- | --- | --- |
| For | every repository | a maintainer who wants all of it |
| Rules | 90 | all 117 |
| Adds | | emoji in commit messages, signed commits, an issue before every change, ADRs, tests of the configuration |

### What it never does without asking

- change a setting of GitHub, a ruleset, an environment, a secret or a label;
- commit, push, create a repository, or open or merge a pull request;
- create, move or delete a tag, or publish a release: a release always gets its own yes;
- delete a file you wrote, or replace a tool or a convention the project already uses;
- install a `gh` extension.

And it never weakens a check (no new lint ignore, no `--no-verify`), never rewrites published history, and
never commits a secret.

## 🔧 The scripts on their own

The two scripts of the skill need nothing but Python 3.9 and git, and run without an agent:

```bash
# the audit: Markdown, or --json for a program; --github also reads the settings (GET only)
python3 skills/repo-kanon/scripts/audit.py --profile strict --github
python3 skills/repo-kanon/scripts/audit.py --only CI-09 --fail-on must

# pin every action of the workflows to the commit of its tag, with the version in a comment
python3 skills/repo-kanon/scripts/pin_actions.py .github/workflows
python3 skills/repo-kanon/scripts/pin_actions.py --check .github/workflows
```

## 🧰 Stacks

| Stack | Templates | Status |
| --- | --- | --- |
| Python | uv, ruff, ty, pytest, trusted publishing to PyPI | tried on pilot repositories |
| TypeScript | pnpm, `tsc`, ESLint or Biome, Vitest, trusted publishing to npm | tried on one library |
| Anything else | the rules that do not depend on the language | the rest is skipped, with the reason |

## 🧪 How it is tested

[`evals/`](evals) holds the cases that `claude plugin eval` runs: a Python package set up from nothing,
insecure workflows hardened without touching the project's own tools, and a TypeScript library. Each case
starts from a small project in `files/`, and its graders say what a good result looks like.

```bash
claude plugin eval . --scaffold --runs 1
```

In the first round (December 2026, Claude Opus 5.5, one run per case), the agent with the skill met 46 of
46 criteria and the same agent without it 42 of 46. Most of the gap is in scope: with the skill, the
setups add the documents, rulesets, GitHub settings and checks that agents tend to leave out.

The repository follows its own rules: `make audit` runs the skill on itself in CI.

## 🤝 Contributing

Bug reports, new rules and new stacks are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to set up
the repository and how a rule travels from the catalogue to the audit, the templates and the evals;
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) shows how the parts fit together. Questions: see
[SUPPORT.md](SUPPORT.md). Security issues go to the private form of [SECURITY.md](SECURITY.md).

## 📄 License

[MIT](LICENSE) © 2026 Dmytro Palahin
