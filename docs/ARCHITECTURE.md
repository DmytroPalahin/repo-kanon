# 🧱 Architecture

repo-kanon is an [Agent Skill](https://agentskills.io): a folder of Markdown, templates and two Python
scripts that an agent (Claude Code, or any agent that reads skills) loads when someone asks it to audit or
set up a GitHub repository. The agent does the work; the skill gives it a standard to hold the repository
to, the reasons behind each rule, files to start from, and a script that measures the gap.

## 🎯 Goals and non-goals

### Goals

- A standard a person can read: each rule says **Why**, how to **Check** it, how to **Fix** it and its **Source**.
- The same standard checked by a script, so that an audit gives the same answer twice.
- Templates that pass the rules they come with, adapted to each project rather than pasted.
- Nothing on GitHub changes without a yes ([ADR-0003](adr/0003-github-changes-only-after-a-yes.md)).
- Runs anywhere `python3` and `git` do, with nothing to install
  ([ADR-0002](adr/0002-scripts-use-the-standard-library-only.md)).

### Non-goals

- A generator of new projects: the skill works on a repository that exists, with its own conventions.
- A CI service or a GitHub App: the checks it adds run in the repository's own CI.
- Every language: the rules that do not depend on one apply everywhere, and the templates cover Python and
  TypeScript.

## 🔄 How it works

```mermaid
flowchart LR
  person([Person]) -->|"audit, setup, a section, a rule"| agent[Agent]
  agent -->|reads first| skill[SKILL.md]
  skill -->|a section when needed| refs[references/: the rules]
  agent -->|runs| audit[scripts/audit.py]
  audit -->|"reads files and git, writes only its baseline"| repo[(The repository)]
  audit -.->|only reads, with --github| github[(GitHub)]
  audit -->|"pass, fail, known, manual, skip"| agent
  agent -->|copies and adapts| assets[assets/: templates]
  assets --> repo
  agent -->|runs| pin[scripts/pin_actions.py]
  pin -->|"tags → commits"| repo
  agent -->|"gh, after a yes"| github
```

1. **SKILL.md** is what the agent reads when the skill triggers: the modes, the profiles, and the path from
   looking at the repository to the report. It stays short; the detail is in the references.
2. **references/** is the catalogue: one file per section (layout, quality gates, tests, CI, supply chain,
   documents, the path of a change, settings on GitHub), and one per stack (Python, TypeScript). The agent
   opens the section of a rule that failed.
3. **scripts/audit.py** turns the catalogue into a result for each rule. `RULES_TABLE` lists every rule with
   its level and profile; each has a check that reads files, git, and with `--github` the API. The checks
   ask the class `Repo` of **scripts/kanon_reader.py**, the other half of the script, which knows the
   formats, git and `gh api`: [ADR-0005](adr/0005-the-audit-is-two-files.md) says why they are two files.
4. **assets/** holds the templates: dotfiles, `Makefile`, hooks, workflows, rulesets, issue forms, documents,
   and two tools (`commit_msg.py`, `changelog.py`) that a repository runs on itself.
5. **scripts/pin_actions.py** resolves each `uses: owner/action@tag` on github.com and writes the commit,
   so that no hash is ever typed from memory.

A rule lives in four places that change together: its text in `references/`, its line and check in
`audit.py`, the templates that make a repository pass it, and the tests (and the evals when it changes what
an agent does). [CONTRIBUTING.md](../CONTRIBUTING.md#a-new-rule-or-a-change-to-one) lists the steps.

## 📁 Repository layout

```text
.
├── .claude-plugin/             the manifests that make the repository a Claude Code plugin and marketplace
├── plugin.json                 the same plugin in the common format, for Copilot, Codex and Cursor
├── skills/repo-kanon/          the skill, as a release ships it
│   ├── SKILL.md                what the agent reads first
│   ├── references/             the rules, one file per section and per stack
│   ├── assets/                 the templates
│   └── scripts/                audit.py with kanon_reader.py, pin_actions.py
├── evals/                      the cases of `claude plugin eval`: a project, a prompt, graders
├── tests/                      the tests of the scripts, of the skill's files and of the cases
├── action.yml                  the audit as a GitHub Action, for the CI of other repositories
├── tools/                      copies of assets/tools/, the audit on real repositories, the site of the rules
├── docs/                       this file, the decision records, the images, the style of the site
└── .github/                    workflows, rulesets, forms, Dependabot
```

## 🚦 Quality gates

| Gate | Runs | Stops |
| --- | --- | --- |
| Hooks | before a commit and a push | a badly formed file, a secret, a lint or type error, a failing test |
| CI | on every pull request and on `main` | a merge, until every job passed |
| Release | on a version tag | a publication, until CI passed on the tagged commit |

The repository is held to its own standard: the **Lint** job runs `make audit`, the skill's audit in the
strict profile, with the templates and the projects of the evals left out. Its settings are in
[`.kanon.toml`](../.kanon.toml), which any repository may have ([ADR-0004](adr/0004-the-baseline-counts-problems.md)).

## 🚀 CI/CD

| Workflow | Trigger | May write |
| --- | --- | --- |
| [`ci.yml`](../.github/workflows/ci.yml) | every pull request, `main`, called by the release | nothing |
| [`release.yml`](../.github/workflows/release.yml) | a tag `vX.Y.Z` | the release and its attestation, in one job |
| [`links.yml`](../.github/workflows/links.yml) | a change of a Markdown file, every Monday | nothing |
| [`scorecard.yml`](../.github/workflows/scorecard.yml) | `main`, every week | its score, for the badge of the README |
| [`repo-kanon.yml`](../.github/workflows/repo-kanon.yml) | every pull request, `main` | nothing |
| [`site.yml`](../.github/workflows/site.yml) | `main`, when a rule or the site changes | the site of the rules, on GitHub Pages |

CI runs the hooks, the commit messages and the audit (**Lint**), the tests on Python 3.9 to 3.15 and on the
Python 3.9 of macOS (**Test**), packs the skill and checks the archive and the manifests (**Package**), and
reviews the dependencies of a pull request. A machine of macOS that dies is replaced once, by a second job. A
release asks the **CI** job for its answer, not the run for its result, which stays "cancelled" after a
machine died.

## 🔖 Versioning and releases

The version is written in `.claude-plugin/plugin.json`, in `plugin.json`, in the `metadata.version` of `SKILL.md` and in
`VERSION` of `audit.py`, which a test keeps equal, and in the tag of each release. `pyproject.toml` stays at `0.0.0`: it describes the tools
of development, not something that is published.

| Part | Changes when |
| --- | --- |
| major | a rule ID or an option of a script that people rely on changes or goes away |
| minor | a new rule, template, stack or mode of the skill |
| patch | a fix, a clearer text, or an improvement of what is there: a check, the report, a template |

A release is two files made from the tagged commit, each with a provenance attestation: `repo-kanon.zip`, the
skill folder, and `repo-kanon.pyz`, the audit alone, which Python runs as it is
([ADR-0009](adr/0009-the-audit-also-ships-as-one-file.md)). Claude Code and `npx skills` install from the
repository itself.

## 🧭 Design decisions

The decisions that shaped the project are recorded in [docs/adr/](adr/README.md).
