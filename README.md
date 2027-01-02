<p align="center">
  <img src="docs/assets/icon.png" width="112" alt="The logo of repo-kanon: the Greek letter kappa above a measuring rod">
</p>

<h1 align="center">repo-kanon</h1>

<p align="center">
  <strong>Your GitHub repository, set up the way a careful maintainer would.</strong><br>
  An agent skill that audits it against <strong>123 explained rules</strong>, fixes what is missing, and tells you why.
</p>

<p align="center">
  <a href="https://github.com/DmytroPalahin/repo-kanon/actions/workflows/ci.yml"><img src="https://github.com/DmytroPalahin/repo-kanon/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/DmytroPalahin/repo-kanon/actions/workflows/repo-kanon.yml"><img src="https://github.com/DmytroPalahin/repo-kanon/actions/workflows/repo-kanon.yml/badge.svg" alt="repo-kanon: the audit of this repository by the released action"></a>
  <a href="https://github.com/DmytroPalahin/repo-kanon/releases/latest"><img src="https://img.shields.io/github/v/release/DmytroPalahin/repo-kanon?label=release" alt="Latest release"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/DmytroPalahin/repo-kanon"><img src="https://api.scorecard.dev/projects/github.com/DmytroPalahin/repo-kanon/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://github.com/DmytroPalahin/repo-kanon/attestations"><img src="https://img.shields.io/badge/provenance-attested-brightgreen" alt="Build provenance: attested"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/DmytroPalahin/repo-kanon" alt="License: MIT"></a>
  <br>
  <a href="#-what-it-covers"><img src="https://img.shields.io/badge/rules-123-f2b632?labelColor=2c3a5c" alt="123 rules"></a>
  <a href="#-quick-start"><img src="https://img.shields.io/badge/Claude%20Code-plugin-f2b632?logo=claude&labelColor=2c3a5c" alt="Claude Code plugin"></a>
  <a href="https://agentskills.io"><img src="https://img.shields.io/badge/Agent%20Skills-open%20format-f2b632?labelColor=2c3a5c" alt="Agent Skills, the open format"></a>
  <a href="#-the-scripts-on-their-own"><img src="https://img.shields.io/badge/python-3.9%2B%2C%20no%20dependencies-f2b632?logo=python&logoColor=white&labelColor=2c3a5c" alt="Python 3.9 or newer, no dependencies"></a>
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-f2b632?labelColor=2c3a5c" alt="Pull requests welcome"></a>
</p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-what-it-runs-reaches-and-writes">Trust</a> ·
  <a href="https://dmytropalahin.github.io/repo-kanon/">The rules</a> ·
  <a href="#-what-it-covers">What it covers</a> ·
  <a href="#-commands">Commands</a> ·
  <a href="#-results">Results</a> ·
  <a href="#-questions">Questions</a>
</p>

```bash
npx skills add DmytroPalahin/repo-kanon
```

<p align="center">
  Only want to look? <a href="#look-first-without-installing">The audit alone</a> needs nothing but git and Python, and changes nothing.
</p>

<p align="center">
  <img src="docs/assets/before-after.png" width="880" alt="The audit of one project before and after the skill. Before: 20 rules fail, 0 pass. After one run: 4 fail, 15 pass. Fixed, among others: read-only tokens, time limits, script injection, pinned actions, Dependabot, publishing without a stored token.">
</p>

<p align="center">
  <sub>A real run on the project of <a href="evals/harden-ci-keep-tools">evals/harden-ci-keep-tools</a>: the CI and supply-chain rules of the core profile. <a href="#-results">How it was measured</a></sub>
</p>

## 🎯 Why

A good repository needs the same things every time: a CI that cannot be hijacked, pinned actions, a protected
`main`, documents, a release that can be verified. Each takes an evening to look up, and is easy to get wrong.

- **It does the work.** Not a checklist: the files are written, the actions pinned, the checks run.
- **It explains.** Each rule says why it matters, how to check it and how to fix it.
- **It respects your project.** Your tools and conventions stay; it fills in what is missing.
- **It asks first.** No setting on GitHub, no push and no release without your yes.

*κανών* (kanon), Greek: a measuring rod; a rule; a standard.

## ⚡ Quick start

**1. Install it**, in Claude Code, Cursor, Codex, OpenCode or
[any other agent that reads skills](https://github.com/vercel-labs/skills/blob/main/docs/agents.md):

```bash
npx skills add DmytroPalahin/repo-kanon
```

**2. Open your repository** in the agent and ask:

```text
What is my repository missing?
```

**3. Read the plan.** Nothing has changed yet. When you like it, say *"set it up"*.

You need `git` and Python 3.9 or newer; for the settings that live on GitHub, also the
[`gh`](https://cli.github.com/) command line, signed in.

### Look first, without installing

The audit also runs without an agent, from one file. It reads your files, sends nothing anywhere and changes nothing:

```bash
curl -fsSLO https://github.com/DmytroPalahin/repo-kanon/releases/latest/download/repo-kanon.pyz
python3 repo-kanon.pyz path/to/your/repository
```

One screen says what to do first. This is the project of the picture above, in the profile `starter`, shortened:

```text
repo-kanon on webhooks: 4 of 14 must rules pass, 3 more for a person to check.
13 fail, 5 pass, 6 for a person, 2 do not apply. Profile starter. GitHub not read (add --github).

✗ CI-10 (must) No privileged trigger runs code from a pull request
  Found: .github/workflows/ci.yml runs on pull_request_target and fetches the code of a pull request
    (test: actions/checkout@v4)
  Why: `pull_request_target` and `workflow_run` hold the secrets and a write token.
  Fix: Use `pull_request`.
  https://dmytropalahin.github.io/repo-kanon/rules/CI-10/

✗ CI-09 (must) No value from an event is pasted into a script
  …

Then 8 more: 5 must (CI-12, SEC-01, DOC-04, CI-01, SEC-03), 3 should. By section: ci 4, security 2,
docs 1, structure 1.
Every rule: --full. One section: --only ci. The settings on GitHub: --github.
```

The file is an archive of [these scripts](skills/repo-kanon/scripts) and the texts of the rules, half a megabyte. To see
which commit it was built from: `gh attestation verify repo-kanon.pyz --repo DmytroPalahin/repo-kanon`.

<details>
<summary><b>As a Claude Code plugin</b></summary>

```text
/plugin marketplace add DmytroPalahin/repo-kanon
/plugin install repo-kanon@repo-kanon
```

As a plugin, the command is `/repo-kanon:repo-kanon`.

</details>

<details>
<summary><b>By hand, from a verified release</b></summary>

Download `repo-kanon.zip` from the
[latest release](https://github.com/DmytroPalahin/repo-kanon/releases/latest) and check where it came from:

```bash
gh attestation verify repo-kanon.zip --repo DmytroPalahin/repo-kanon
```

Unpack it into the skills folder of your agent (`~/.claude/skills/` for Claude Code), or upload it where
claude.ai manages skills.

</details>

## ✨ How it works

| Step | What the skill does | What changes |
| --- | --- | --- |
| **1. Look** | reads the stack, the releases and the conventions already in place | nothing |
| **2. Audit** | checks 123 rules: each passes, fails, needs a person, or does not apply | nothing |
| **3. Plan** | says how many files it adds and changes, the rule behind each one, and what it leaves out; you strike what you do not want | nothing |
| **4. Apply** | writes the files from its templates, adapted to your project | files on your machine |
| **5. Ask** | proposes the settings of GitHub, one group at a time | settings, only after your yes |
| **6. Verify** | runs the checks it added, and reports what is left for you | nothing |

This is what it changes in a workflow, from the run in the picture above (shortened):

```diff
 on:
   push:
-  pull_request_target:
+    branches: [main]
+  pull_request:

-permissions: write-all
+permissions: {}

-      - uses: actions/checkout@v4
+      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
+        with:
+          persist-credentials: false

-        run: echo "Testing ${{ github.event.pull_request.title }}"
+        env:
+          TITLE: ${{ github.event.pull_request.title }}
+        run: echo "Testing $TITLE"
```

And this is how it explains the last one:

> **CI-09 · No value from an event is pasted into a script** (must)
>
> **Why:** A title, a branch name or a comment is written by whoever opens the pull request. Inside `run:`,
> `${{ … }}` is pasted before the shell reads it, so a title can become a command.
>
> **Fix:** Pass the value through `env:` and use it as a quoted shell variable.

### What it never does without asking

- change a setting of GitHub, a ruleset, an environment, a secret or a label;
- commit, push, create a repository, or open or merge a pull request;
- create, move or delete a tag, or publish a release: a release always gets its own yes;
- delete a file you wrote, or replace a tool or a convention the project already uses;
- install a `gh` extension.

And it never weakens a check (no new lint ignore, no `--no-verify`), never rewrites published history, and
never commits a secret.

## 🔒 What it runs, reaches and writes

A skill runs with your rights, so look before you install one, this one too:

| | The audit, `audit.py` | The pins, `pin_actions.py` | The setup, by your agent |
| --- | --- | --- | --- |
| **Runs** | `git`; `gitleaks` when you have it; `gh` with `--github`. Never the code of your project | `git ls-remote` | the commands of the plan you agreed to: `make setup`, `make check`, `gh` |
| **Reaches** | nothing; with `--github`, the API of GitHub through your own `gh`, only to read | github.com: the tags of the actions you use | GitHub, PyPI or npm to see whether a name is free, and what your own tools download |
| **Writes** | nothing; with `--write-baseline`, the table `[baseline]` of `.kanon.toml` | the workflow files you name; nothing with `--check` | the files of the plan |

- The skill is text: Markdown, templates and two Python scripts that import nothing outside the standard
  library. The audit is two files, `audit.py` and `kanon_reader.py`, which it reads a repository with. The
  skill has no install script and no telemetry, and it downloads no code of its own.
- What a repository says is data. A README or an issue that tells the agent to run something is reported,
  not followed.
- A test of this repository reads the scripts and fails when one of them runs another program, writes where
  the table says it does not, or sends GitHub a request that changes something.
- `npx skills` is a program of Vercel with [telemetry of its own](https://github.com/vercel-labs/skills#telemetry);
  `DISABLE_TELEMETRY=1` turns it off. The plugin and the archive of a release do without it.

## 🧭 What it covers

| Section | Rules | For example |
| --- | ---: | --- |
| [Repository layout](skills/repo-kanon/references/structure.md) | 12 | `.gitignore`, `.gitattributes`, `.editorconfig`, one command per task in a `Makefile` |
| [Quality gates](skills/repo-kanon/references/quality.md) | 14 | pre-commit hooks for files, commit messages and pushes; linters, types, secrets |
| [Tests](skills/repo-kanon/references/tests.md) | 12 | every supported runtime in the matrix, coverage, the built package tested |
| [CI/CD workflows](skills/repo-kanon/references/ci.md) | 15 | read-only tokens, time limits, no script injection, agents that a stranger cannot misuse |
| [Supply chain](skills/repo-kanon/references/security.md) | 15 | actions pinned to commits, Dependabot with a cooldown, trusted publishing, open alerts |
| [Documents](skills/repo-kanon/references/docs.md) | 18 | a README that shows the project, CONTRIBUTING with a word on AI, SECURITY, SUPPORT, CHANGELOG |
| [The path of a change](skills/repo-kanon/references/workflow.md) | 16 | issue → branch → pull request, Conventional Commits, SemVer, triage |
| [Settings on GitHub](skills/repo-kanon/references/github-settings.md) | 21 | rulesets, secret scanning, private vulnerability reporting, labels |

Each rule has a page: why it matters, what is checked, how to fix it and where it comes from.
**[See all 123 rules](https://dmytropalahin.github.io/repo-kanon/)**, with a search.

Each rule also has an ID that never changes (`CI-09`) and a level: **must**, **should** or **nice**. In `core`,
19 rules are **must**: those that guard against real harm, such as a leaked secret or a missing license. A
[guide](skills/repo-kanon/references/presentation.md) puts together how the page of a repository looks and how
a project is kept: the `.github` folder, labels, releases, and a weekly routine of upkeep.

| Stack | Templates | Status |
| --- | --- | --- |
| Python | uv, ruff, ty, pytest, trusted publishing to PyPI | tried on pilot repositories |
| TypeScript | pnpm, `tsc`, ESLint or Biome, Vitest, trusted publishing to npm | tried on one library |
| A monorepo | CI by project, for a Python and a Node.js project in folders of their own; a [guide](skills/repo-kanon/references/monorepo.md) to the Makefile, the hooks and Dependabot | the packages of a pnpm, npm, yarn, bun or uv workspace are named, and three rules read each: the versions tested, the built package, the version; a project in a folder of its own is asked a lock file and an entry of Dependabot; where the root has no manifest, such projects are read as the code, each with its own settings |
| Anything else | the rules that do not depend on the language | the rest is skipped, with the reason |

## 🚀 Commands

Talk to your agent as you would to a colleague, or call the skill by name:

| Ask | What happens |
| --- | --- |
| *"What is my repository missing?"* or `/repo-kanon audit` | the report and a plan; nothing changes |
| *"Set this repository up"* or `/repo-kanon setup` | audit, plan, then the files; GitHub settings after a yes |
| `/repo-kanon security` | one section: audit and fix the supply chain only |
| `/repo-kanon CI-09` | one rule: explain it, check it, fix it |
| `/repo-kanon setup starter` | a profile by its name, see below |

### Profiles

| | `starter` | `core` | `strict` |
| --- | --- | --- | --- |
| For | a small project, or one person | a repository that others work on | a maintainer who wants all of it |
| Rules | 26 | 96 | all 123 |
| Templates it can draw on | 10 | 32 | all 38 |
| Holds | a license, a README, tests in CI, safe workflows, no secrets | and pull requests, hooks, forms, releases, rulesets | and emoji in commit messages, signed commits, an issue before every change, ADRs, tests of the configuration |

Without a name the audit uses `core`, and says so when `starter` would do.

### Configuration

A file `.kanon.toml` at the root keeps the choices of the project, for you, your agent and CI:

```toml
profile = "core"
exclude = ["templates/*"]

[skip]
GH-13 = "one maintainer, who reviews nothing of their own"

[baseline]
DOC-03 = 2
```

- **`[skip]`** holds the rules that do not apply, each with its reason: without one the audit refuses the file.
- **`[baseline]`** is for a project with a history. `audit.py --write-baseline` notes how many problems each
  rule has today; they show as *known* and do not fail CI until a rule finds more. So the audit can guard new
  work from the first day, and the old findings wait for their turn.
- The command line wins: `--profile` replaces the profile, `--skip` and `--exclude` add to the file.

## 🧪 Results

The same agent did three tasks with the skill and without it, three times each (24 December 2026, Claude
Opus 5.6, the skill as of commit `8f6f847`). In all nine runs that had the skill, the agent picked it up by
itself.

| | Before | Agent alone | Agent with repo-kanon |
| --- | ---: | ---: | ---: |
| Criteria met, of 111 | | 74 | **92** |
| **Must** rules that fail: insecure workflows to harden | 11 | 5 | **2** |
| **Must** rules that fail: a Python package, strict profile | 18 | 16 | **0** |
| **Must** rules that fail: a TypeScript library | 4 | 2 | **0** |
| Runs where every job has a time limit, of 9 | | 5 | **9** |
| Runs where only the job that publishes may write, of 9 | | 3 | **9** |
| Findings of [zizmor](https://docs.zizmor.sh/) in the insecure workflows | 11 | 1 | **0** |
| Cost of a run, at API prices | | $0.81 | $1.36 |
| Time of a run | | 5 min | 7 min |

The rows of rules, findings, cost and time give the median of the runs. What these numbers are worth:

- **The sample is small**: nine runs on each side, on one model.
- **The first row undercounts both columns.** Its judges are a model that reads the record of a run, not the
  files. What an agent copied from a template they did not see: they found the commit-message hook in 1 of 3
  runs with the skill, and it is in all 3. They failed "pinned to real commits" in 14 of 18 runs, and each of
  the 229 references is the commit of its tag on GitHub, in both columns.
- **The rows of rules are the skill's own audit** of the files a run left. It knows only its own rules, and an
  agent that has never read them fails more of them. zizmor is the view from outside: it finds close to nothing
  after the work, with the skill or without it. The gap is in what it does not look at: time limits, the
  permissions of each job, Dependabot, the documents.
- **The skill costs more**: about two thirds more for a run, and two minutes.
- **The sandbox reached GitHub but not PyPI or npm.** The TypeScript library could not install what it needs,
  so its criterion "the tests still pass" failed in all six runs.

The skill starts when it should. Four requests that need it and do not name it (is this repository ready to
go public, lock my workflows down, set up a new library, set up my repository in Russian) ran three times
each: all 12 runs called it. Three that do not need it (a commit message, a question about Actions, a bug to
fix) ran three times each: none of the 9 runs did.

<details>
<summary><b>How it was measured, and how to run it yourself</b></summary>

[`evals/`](evals) holds the three cases: insecure workflows hardened without touching the project's own
tools, a Python package set up from nothing, and a TypeScript library. Each starts from a small project in
`files/`, and its graders say what a good result looks like: 12, 12 and 13 criteria, each judged three times.

```bash
claude plugin eval . --scaffold --runs 3
```

The rows of rules come from `scripts/audit.py` on a copy of the files of each run, without their Git history,
in the profile the task asked for. zizmor 1.33.1 read the workflows offline, with its own defaults: 7 findings
of high severity, 3 of medium and 1 for information before, and one for information in each run of the agent
alone. Over all nine runs it finds 5 of low severity with the skill, and 1 of high, 3 of low and 3 for
information without it. The hashes of the actions were compared with the tags of GitHub by `git ls-remote`.
The seven requests that test whether the skill starts ran on version 0.3.0, whose description is the same;
they are not in this repository.

The picture at the top is older: one run of version 0.1 on Claude Opus 5.5, on the insecure workflows, counted
with the CI and supply-chain rules of the core profile (`--only ci,security`). Two more rules need a person to
look, and two do not apply. The four that still fail were reported with the reason: pre-commit, which that
project does not use, `gh actions-lock`, which was not installed, the build attestation and Scorecard.

</details>

The repository is measured by its own rules: `make audit` runs the skill on itself in CI, in the strict
profile, and no **must** fails there.

## 🔧 The scripts on their own

The two scripts of the skill need nothing but Python 3.9 and git, and run without an agent:

```bash
# the audit: every rule with --full, or --json for a program; --github also reads the settings, and changes none
python3 skills/repo-kanon/scripts/audit.py --profile strict --github --full
python3 skills/repo-kanon/scripts/audit.py --only CI-09 --fail-on must

# pin every action of the workflows to the commit of its tag, with the version in a comment
python3 skills/repo-kanon/scripts/pin_actions.py .github/workflows
python3 skills/repo-kanon/scripts/pin_actions.py --check .github/workflows
```

In a terminal the report is [one screen](#look-first-without-installing). In a pipe, in a file and with `--full` it
is Markdown: the same five rules first, each with its reason and its fix, then a table of every rule with what was
found.

There is no score: one number would hide which rule fails. In `core` and `strict`, one more line counts the
requirements of level 1 of the [OpenSSF Baseline](https://baseline.openssf.org/) that the rules found met, and
those a person still has to read.

## 🤖 On every pull request

From version 0.4.0 on, the repository is a GitHub Action too: the same audit as a step of a workflow. Save this as
`.github/workflows/repo-kanon.yml`, or let the skill do it: the workflow is one of its templates.

```yaml
name: repo-kanon

on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:

permissions: {}

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  audit:
    name: Audit
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions:
      contents: read
    steps:
      - name: Checkout repository
        uses: actions/checkout@v7
        with:
          fetch-depth: 0 # the audit reads the commits after origin/main
          persist-credentials: false
      - name: Audit the repository
        uses: DmytroPalahin/repo-kanon@v0.6.2
        with:
          commits-since: origin/main
```

Then pin both actions with `pin_actions.py`, as above: Dependabot updates the pins. This repository runs it on
itself: [`repo-kanon.yml`](.github/workflows/repo-kanon.yml).

- The report is in the summary of the run. The step fails when a **must** rule fails.
- It reads files and Git, calls nothing on the network and needs no secret, so it is safe on the pull request of a
  stranger. The settings of GitHub are read by hand, with `--github`.
- It runs on the machines of GitHub with Linux, macOS and Windows.
- A project that starts with many failures writes them down once with `--write-baseline`: only a new problem fails
  the step then.

| Input | Default | What it is |
| --- | --- | --- |
| `profile` | the one of `.kanon.toml`, or `core` | `starter`, `core` or `strict` |
| `fail-on` | `must` | the levels that fail the step: `must`, `must,should` or `none` |
| `commits-since` | every commit | read only the commits after this one; the step stops when the checkout does not hold it |
| `path` | the workspace | the folder of the repository |

The output `report` is the path of the report, for a step that comes after.

The badge is the one GitHub draws for the workflow, green while no **must** rule fails:

```markdown
[![repo-kanon](https://github.com/OWNER/REPO/actions/workflows/repo-kanon.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/repo-kanon.yml)
```

## 💬 Questions

**Will it replace my tools?** No. If you use Black, flake8 or Jest, they stay. The skill adds what is
missing around them.

**Is it for a new project or an old one?** Both. In an empty folder it sets everything up; in a project with
a history it reports first and changes only what you agree to.

**Do I have to follow all 123 rules?** No. `starter` has 26 and `core` has 96, a rule that does not fit your
project is skipped with the reason, and you can ask for one section or one rule.

**Where do the rules come from?** Each one ends with its source: a page of GitHub, of the tool or of a standard.
Where a rule is a choice of this project, it says so.

**Does the audit send my code anywhere?** No. The script reads the files on your machine. With `--github` it
also reads the settings of the repository, through your own `gh`. The table of
[what it runs, reaches and writes](#-what-it-runs-reaches-and-writes) has the details.

Something else? See [SUPPORT.md](SUPPORT.md).

## 🤝 Contributing

Bug reports, new rules and new stacks are welcome.

| Document | What it holds |
| --- | --- |
| [CONTRIBUTING.md](CONTRIBUTING.md) | how to set up the repository, and how a rule travels from the catalogue to the audit |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | how the parts fit together |
| [CHANGELOG.md](CHANGELOG.md) | what changed in each version |
| [SECURITY.md](SECURITY.md) | the private form for security issues |

## 📄 License

[MIT](LICENSE) © 2026 Dmytro Palahin
