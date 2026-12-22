# Presentation and upkeep on GitHub

How a repository looks to the person who opens it, and how it is kept alive afterwards: the page of the repository, the `.github` folder, the defaults of an owner, labels, milestones, and a routine of upkeep. The rules of the other files check each piece (DOC-01, DOC-15 to DOC-17, GH-01, GH-02, GH-15 to GH-17, GH-19, GH-20, FLOW-14 to FLOW-16, SEC-12); this file puts them together, with what no rule can check. Read it when the front page of a repository is set up, when the `.github` folder is laid out, or when the user asks how to run a project on GitHub.

## Contents

- [The page of a repository](#the-page-of-a-repository)
- [The README](#the-readme)
- [The .github folder](#the-github-folder)
- [Defaults of an owner](#defaults-of-an-owner)
- [Labels, milestones and projects](#labels-milestones-and-projects)
- [Questions and Discussions](#questions-and-discussions)
- [Releases](#releases)
- [A routine of upkeep](#a-routine-of-upkeep)
- [What only a person can do](#what-only-a-person-can-do)

## The page of a repository

What a visitor sees, in the order they see it:

| Place | What goes there | Rule |
| --- | --- | --- |
| The name | lowercase words joined by hyphens, the same as the package when there is one | |
| About: description | one sentence: what it does, and for whom; no "a simple…", no emoji at the start | GH-01 |
| About: website | the documentation, the page of the package, or the marketplace; empty rather than the repository itself | GH-01 |
| About: topics | 3 to 20, lowercase: the language, the domain, the kind of tool, the names people search | GH-01 |
| About: the three boxes under the gear | Releases shown; Packages and Deployments hidden while they are empty | |
| Social preview | 1280×640, the name, one line, in the style of the project; kept in `docs/assets/` | GH-16 |
| Pinned issues | up to three: the roadmap, a list of good first issues, a known problem with its workaround | |
| README | see below | DOC-01, DOC-15 |

The community profile (`Insights → Community standards`) lists what is missing for a contributor (GH-15). A repository whose README, license, forms and policies are in place shows a full list there.

## The README

The order of DOC-01, with the top of DOC-15 before the first `##`:

1. **The title**, then **the badges**: first the state of the project, five at most (CI on the default branch, the latest release or the version of the package, the license, and OpenSSF Scorecard and the build provenance for a project that publishes). A second line, five at most, may say what the project is: the platform, the runtime, what it works with. Each badge links to what it claims, and the badges of a line share one style. Leave out a counter that is still near zero (stars, downloads): it says the opposite of what it is there for.
2. **One sentence** on what the project does, and for whom.
3. **The picture**: a logo or a banner, a screenshot, or a recording of a terminal for a command line ([asciinema](https://github.com/asciinema/asciinema), [VHS](https://github.com/charmbracelet/vhs)). Every image has alt text.
4. **Why** it exists and what it does differently, then a **quick start** that works when pasted into a fresh clone, **usage**, **configuration**, **the documents**, **contributing**, and **the license**.

Habits that make a README easy to read:

- Images live in `docs/assets/` and are linked by relative paths, so they show in forks and in clones.
- A logo that must read on a dark page too uses `<picture>` with a `source` for `(prefers-color-scheme: dark)`.
- A README longer than three screens gets a list of contents after the picture; GitHub also shows an outline from the headings.
- The first screen speaks to the first-time visitor: details for other platforms, flags and edge cases go further down or into `docs/`.
- Emoji in headings only when the project already uses them; the templates do, the user's own style decides.
- A translation lives in `README.<lang>.md` and links to the others in its first lines (DOC-14).

## The .github folder

GitHub reads each file from fixed places. Where it reads several, it takes the first it finds, in this order: `.github/`, the root, `docs/`.

| File | Where GitHub reads it | What it does |
| --- | --- | --- |
| `workflows/*.yml` | `.github/workflows/` | the workflows of Actions |
| `ISSUE_TEMPLATE/*.yml`, `ISSUE_TEMPLATE/config.yml` | `.github/ISSUE_TEMPLATE/` | the issue forms, the chooser and its links |
| `PULL_REQUEST_TEMPLATE.md` | `.github/`, the root, `docs/` | the body of a new pull request |
| `CODEOWNERS` | `.github/`, the root, `docs/` | the reviewers of each path |
| `dependabot.yml` | `.github/` | the updates of Dependabot |
| `FUNDING.yml` | `.github/` | the Sponsor button |
| `release.yml` | `.github/` | the categories of release notes that GitHub generates |
| `CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md`, `CODE_OF_CONDUCT.md`, `GOVERNANCE.md` | `.github/`, the root, `docs/` | the community files, linked from the issue and pull request pages |
| `README.md` | `.github/`, the root, `docs/` | the front page: keep it at the root |
| `LICENSE`, `CITATION.cff` | the root | the license GitHub detects; the "Cite this repository" button |
| `rulesets/*.json`, `actionlint.yaml` | not read by GitHub | kept beside the files they concern, by convention (GH-04) |

Choose one place for the community files and keep all of them there (DOC-17). The templates of this skill put the documents a person reads at the root, next to the README, and the files only GitHub reads in `.github/`:

```text
.github/
├── CODEOWNERS
├── ISSUE_TEMPLATE/        bug.yml, feature.yml, …, config.yml
├── PULL_REQUEST_TEMPLATE.md
├── actionlint.yaml
├── dependabot.yml
├── rulesets/              main.json, release-tags.json
└── workflows/             ci.yml, release.yml, links.yml, scorecard.yml
CHANGELOG.md  CODE_OF_CONDUCT.md  CONTRIBUTING.md  LICENSE  README.md  SECURITY.md  SUPPORT.md
docs/
├── ARCHITECTURE.md
├── adr/
└── assets/                social-preview.png, pictures of the README
```

## Defaults of an owner

The public repository `OWNER/.github` lends its files to every repository of the owner that has none of its own (GH-20):

- the community files (`CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md`, `CODE_OF_CONDUCT.md`, `GOVERNANCE.md`) and `FUNDING.yml`;
- the issue forms and their `config.yml`, and the pull request template.

It lends nothing else: not the workflows, not `CODEOWNERS`, not `dependabot.yml`, not the license. A repository's own file always wins, and the two are never merged. For an organisation, `profile/README.md` in that repository is the front page of the organisation, and `workflow-templates/` offers workflows to its repositories. For a person, the profile page is the README of the repository named like the account (`OWNER/OWNER`), with six repositories pinned under it.

Creating `OWNER/.github` is a change to the account, not to the repository: propose it, and create it only after the user agrees.

## Labels, milestones and projects

A small set of labels, each with a color and a description (GH-19), created by `make github-settings` so that every copy of the repository gets them (GH-17):

| Kind | Labels | Note |
| --- | --- | --- |
| Type | `bug`, `enhancement`, `documentation`, and the types of the forms (`tooling`, …) | one per issue; the forms apply it |
| Newcomers | `good first issue`, `help wanted` | the page `/contribute` of a repository lists the first; people search for both |
| Dependencies | `dependencies`, and one per ecosystem | Dependabot creates and applies them |
| Closing | `duplicate`, `invalid`, `wontfix` | with `gh issue close --reason "not planned"` |
| State, when needed | `needs info`, `blocked` | only when the issues are many |

Delete a label nobody applies. A **milestone** per release (`0.2.0`) collects its issues and pull requests, shows what is left before the release, and closes with it. A **project** board helps only once the open issues no longer fit on one page.

## Questions and Discussions

Questions sent as issues bury the bugs. `SUPPORT.md` (DOC-16) says where they go, and GitHub links it from the page of every new issue:

- a project with few questions: an issue form for questions, or the feature form, and the README first;
- a project with many: Discussions turned on, with the categories Q&A, Ideas and Show and tell, and `config.yml` of the forms linking to them. Turn it on only then: an empty forum looks abandoned (GH-02).

A weakness never goes to a question or an issue: `SECURITY.md` sends it to the private report (DOC-04, GH-08).

## Releases

A release is what most users see of the history (FLOW-10, FLOW-11, CI-11):

- its name is the tag, `vX.Y.Z`; its notes are the section of `CHANGELOG.md` for that version (`make notes VERSION=X.Y.Z`), not a list of commits;
- its assets are the files a user downloads, with their attestation and the command to verify it;
- "Latest" marks the newest stable version; a version with `-rc.1` is a pre-release;
- the milestone of the version closes with it, and its issues are all closed and ticked (FLOW-15).

## A routine of upkeep

A repository looks alive when its issues get an answer and its checks stay green. A quarter of an hour a week is enough for a small project:

| When | What | Rule |
| --- | --- | --- |
| Every week | label each new issue, answer it, or close it with its reason | FLOW-14 |
| Every week | review or answer each pull request; merge the green updates of Dependabot | FLOW-16 |
| Every week | handle the open alerts of Dependabot, code scanning and secret scanning | SEC-12 |
| Every week | CI on the default branch, and the scheduled runs (links, Scorecard), green | CI-01 |
| After each merge | tick the items of **Done when** in the issue it closed | FLOW-15 |
| At each release | the changelog, the pull request of the release, the tag, the notes, the milestone closed | FLOW-11 |
| Every quarter | close the issues that waited a month for an answer from their author, with a comment; prune the labels; try the quick start in a fresh clone; `make update`; `make rulesets-check`; the audit with `--github` | DOC-01, GH-04 |

The commands of the weekly round:

```bash
gh issue list --state open --search "no:label"
gh pr list --state open --search "updated:<$(date -v-30d +%F)"   # GNU date: date -d '30 days ago' +%F
gh api "repos/OWNER/REPO/dependabot/alerts?state=open" --jq '.[] | [.number, .security_advisory.severity, .created_at] | @tsv'
python3 scripts/audit.py --github --only FLOW-14,FLOW-15,FLOW-16,SEC-12,GH-19
```

When the project is no longer maintained, say so at the top of the README, close or transfer the open issues, then archive the repository (`gh repo archive OWNER/REPO`): it stays readable, and nobody waits for an answer.

## What only a person can do

GitHub has no API for these, so the agent tells the user where to click:

- upload the social preview: Settings → General → Social preview (GH-16);
- the three boxes of the About sidebar: the gear next to About;
- the six repositories pinned on a profile (a pinned issue needs no click: `gh issue pin N`);
- saved replies for the answers given every week: Settings of the account → Saved replies;
- the categories of Discussions, once they are on.
