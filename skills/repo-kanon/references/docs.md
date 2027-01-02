# Documents and community files

The Markdown files at the root, the forms and templates of `.github/`, and what makes them trustworthy. Read this file when an audit reaches the documents, or when one of them is written.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## DOC-01 · The README says what the project is and how to start

- **Level:** must · **Profile:** starter
- **Why:** A visitor decides in ten seconds; the README is the only page most of them read.
- **Check:** `README.md` has, in this order: the name and one sentence on what the project does, why it exists, a quick start that works when pasted, how to configure it, where the other documents are, and the license. In `core` a title and a start are enough: a section, or a block of code to copy. Every badge links to what it claims. A repository that is read rather than run (a cheat sheet, a profile) needs no quick start, and no configuration part when it reads no setting.
- **Fix:** Write it from `assets/docs/README.md`. Run the quick start in a fresh clone before committing it.
- **Source:** [About READMEs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes)

## DOC-02 · A license file GitHub recognises

- **Level:** must · **Profile:** starter
- **Why:** Without a license nobody may use the code, whatever the README says.
- **Check:** `gh api repos/$REPO/license --jq .license.spdx_id` prints an SPDX identifier, not `NOASSERTION`. The name of the file may be written in any case, and be `LICENCE`, `COPYING` or `UNLICENSE`.
- **Fix:** Add the unmodified text of the license as `LICENSE`, and name the same identifier in the manifest of the package.
- **Source:** [Licensing a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

## DOC-03 · CONTRIBUTING is the manual of the repository

- **Level:** should (must in strict) · **Profile:** core
- **Why:** Every rule the checks enforce needs a place where a person learns it before the check fails.
- **Check:** `CONTRIBUTING.md`, in `.github/`, at the root or in `docs/`, covers: the setup of a development machine, the commands of the `Makefile`, the hooks, the path of a change (issue, branch, pull request), the commit convention, the branch and tag rules, the security settings, the dependencies and how they are updated, the changelog and how a release is made, and troubleshooting.
- **Fix:** Write it from `assets/docs/CONTRIBUTING.md`; keep every command in a code block that can be pasted.
- **Source:** [Guidelines for contributors](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/setting-guidelines-for-repository-contributors)

## DOC-04 · SECURITY.md says how to report a weakness, and what protects the repository

- **Level:** must · **Profile:** starter
- **Why:** A researcher who finds no private channel opens a public issue, or says nothing.
- **Check:** `SECURITY.md`, of this repository or lent by the repository `.github` of its owner, has: the scope, the supported versions, a link to private reporting (`https://github.com/$REPO/security/advisories/new`), the delay of the first answer, how to verify a release, and how the repository is protected. In `core` the private way to report is enough: a link, an address, a person to write to by e-mail, or a program such as HackerOne.
- **Fix:** Write it from `assets/docs/SECURITY.md`, and turn on private vulnerability reporting (`github-settings.md`).
- **Source:** [Adding a security policy](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/add-security-policy), [OSPS Baseline, VM-02.01](https://baseline.openssf.org/versions/2026-08-28.html#osps-vm-0201)

## DOC-05 · A code of conduct

- **Level:** should · **Profile:** core · **Applies:** public repositories
- **Why:** It is part of the community profile of GitHub, and it says whom to write to when a discussion goes wrong.
- **Check:** `CODE_OF_CONDUCT.md` exists and names a contact. The one of the repository `.github` of the owner counts: GitHub shows it for every repository without its own.
- **Fix:** Add the Contributor Covenant with the contact of the maintainer.
- **Source:** [Adding a code of conduct](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/adding-a-code-of-conduct-to-your-project)

## DOC-06 · A changelog says what each release changes

- **Level:** should (must in strict) · **Profile:** starter
- **Why:** Whoever updates wants to know what breaks. One form lets a tool cut the notes of a release from the file: a heading out of format gives an empty release.
- **Check:** `CHANGELOG.md` has `## [Unreleased]` first, then one `## [X.Y.Z] - YYYY-MM-DD` per release from the newest to the oldest, entries under `Added`, `Changed`, `Fixed`, `Removed`, `Deprecated` or `Security`, and the compare links at the bottom. `make changelog` validates it, in a hook and in CI. In `core`, a changelog in a form of its own is fine when its headings name the versions, unless it says that it follows Keep a Changelog, and so are the notes of the releases on GitHub (`--github`). A changelog with another name (`CHANGES.md`, `HISTORY.md`, `RELEASE-NOTES.md`) is read as well; when each package of a monorepo keeps its own, a person reads them. A project that is not a package and has released nothing needs none yet.
- **Fix:** Start from `assets/docs/CHANGELOG.md` and add the validating tool of the stack reference. Keep the name and the past entries of a changelog that exists: only new sections take the new form. Do not add a file next to notes that GitHub Releases already holds.
- **Source:** [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)

## DOC-07 · An issue starts from a form

- **Level:** should · **Profile:** core
- **Why:** A form asks for what a blank page forgets, and sends a security report to the private channel.
- **Check:** `.github/ISSUE_TEMPLATE/` has one YAML form per kind of change and a `config.yml` with `blank_issues_enabled: false` and a contact link for security reports.
- **Fix:** Copy the forms from `assets/github/ISSUE_TEMPLATE/` and keep the kinds the project has.
- **Source:** [Configuring issue templates](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/configuring-issue-templates-for-your-repository)

## DOC-08 · Every issue says Problem, Proposal, Done when

- **Level:** should · **Profile:** strict
- **Why:** "Done when" turns a wish into something a pull request can close.
- **Check:** Each form has three text areas with these labels; of the three, only Problem is required. A form may add fields of its own (a version, a kind of source) and require them.
- **Fix:** Use the forms of `assets/github/ISSUE_TEMPLATE/` unchanged in their structure.
- **Source:** a choice of this project

## DOC-09 · A pull request starts from a template

- **Level:** should · **Profile:** core
- **Why:** The author answers the questions a reviewer would ask.
- **Check:** `.github/PULL_REQUEST_TEMPLATE.md` exists, has a `Closes #` line and a checklist that names `make check` and the changelog.
- **Fix:** Copy `assets/github/PULL_REQUEST_TEMPLATE.md`.
- **Source:** [Creating a pull request template](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/creating-a-pull-request-template-for-your-repository)

## DOC-10 · The template has four parts

- **Level:** should · **Profile:** strict
- **Why:** "What no check covers" is where a change of a release workflow or of a setting is admitted before it surprises someone.
- **Check:** The headings are `What changes`, `Checks`, `What no check covers`, `Documentation`.
- **Fix:** Use the template unchanged in its structure; adapt the checklist to the project.
- **Source:** a choice of this project

## DOC-11 · CODEOWNERS names an owner for every path

- **Level:** should · **Profile:** core
- **Why:** A review is requested from the right person without anyone thinking of it; `.github/` in particular must not change unseen.
- **Check:** `.github/CODEOWNERS` has a `*` rule, and with several maintainers a rule for `/.github/`. `gh api repos/$REPO/codeowners/errors --jq '.errors | length'` prints 0.
- **Fix:** Add the file; use teams rather than people in an organisation.
- **Source:** [About code owners](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners)

## DOC-12 · Every link of the documents opens

- **Level:** should · **Profile:** core
- **Why:** A dead link in the quick start ends the visit.
- **Check:** `.lychee.toml` exists and `make links` passes; the Links workflow runs it on pull requests that change a Markdown file and once a week.
- **Fix:** Start from `assets/lychee.toml`; list an address that cannot be checked in `exclude`, with the reason in a comment.
- **Source:** [lychee](https://github.com/lycheeverse/lychee)

## DOC-13 · A heading has no invisible character

- **Level:** nice · **Profile:** strict
- **Why:** An emoji that carries U+FE0F (⚙️, 🏷️) puts that character into the anchor GitHub builds, and links to the heading break.
- **Check:** `git grep -nP '^#+ .*\x{FE0F}' -- '*.md'` prints nothing.
- **Fix:** Use an emoji that is complete without the selector (🔧, 🔖), or none.
- **Source:** a choice of this project; see also [Section links](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#section-links)

## DOC-14 · Translations of the README stay in step

- **Level:** nice · **Profile:** strict · **Applies:** the README exists in several languages
- **Why:** A translated README that describes last year's commands is worse than none.
- **Check:** Every `README.<lang>.md` has the same headings in the same order as `README.md`, and each one links to the others in its first lines.
- **Fix:** Change the translations in the pull request that changes the original.
- **Source:** a choice of this project

## DOC-15 · The README shows the project before it explains it

- **Level:** nice · **Profile:** core
- **Why:** A visitor looks before they read. A picture and the badges of its state say in a second what the project is and whether it is alive; a wall of text first sends most of them away.
- **Check:** Before the first `##` heading, `README.md` has an image with alt text (a logo, a banner, a screenshot or a recording of a terminal), and, when the repository has a CI workflow, its badge (`actions/workflows/<file>/badge.svg` of a workflow that exists, the same from shields.io, or the older address with the name of the workflow).
- **Fix:** Follow `assets/docs/README.md`: the title, the badges (CI, the latest release, the license), one sentence on what the project does, then the picture. Save images under `docs/assets/`; record a terminal session with [asciinema](https://github.com/asciinema/asciinema) or [VHS](https://github.com/charmbracelet/vhs) when the project is a command line. `references/presentation.md` shows the whole front page.
- **Source:** a choice of this project

## DOC-16 · SUPPORT.md says where to ask for help

- **Level:** nice · **Profile:** core
- **Why:** Without it, questions arrive as issues and bury the bugs, or never arrive. GitHub links the file from the page of every new issue.
- **Check:** `SUPPORT.md` exists in `.github/`, at the root or in `docs/`, and says where a question goes (Discussions, a chat, a forum, a form for questions) and what is not supported.
- **Fix:** Write it from `assets/docs/SUPPORT.md`.
- **Source:** [Adding support resources](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/adding-support-resources-to-your-project)

## DOC-17 · Each community file exists once

- **Level:** should · **Profile:** core
- **Why:** GitHub reads `.github/` first, then the root, then `docs/`, and shows only the first copy it finds. A second copy is never shown, and drifts from the one that is.
- **Check:** `CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md`, `CODE_OF_CONDUCT.md`, `GOVERNANCE.md`, `CODEOWNERS` and the pull request template each exist in one of `.github/`, the root and `docs/` at most, in any case of letters.
- **Fix:** Keep the copy the other documents link to, move it where the project keeps its community files, and delete the others.
- **Source:** [Default community health files](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)

## DOC-18 · A contributor knows what an AI may do here

- **Level:** should · **Profile:** core
- **Why:** Much of what arrives today was written with an AI, and every project wants something else: some refuse it, most accept it from a person who answers for it. A contributor who finds no rule guesses, and the maintainer reviews code that nobody has read.
- **Check:** `CONTRIBUTING.md`, or a file of its own (`AI_POLICY.md`, in `.github/`, at the root or in `docs/`), says what an AI may do in a contribution, and the template of a pull request asks about it.
- **Fix:** Ask the owner which policy they want before writing one. The common one, and the one of the templates: help of an AI is welcome; the person who opens the pull request has read and tested every line, can explain it, says where an AI helped, and answers the review in their own words. Copy the section **Help from an AI** of `assets/docs/CONTRIBUTING.md` and the line of `assets/github/PULL_REQUEST_TEMPLATE.md`. What an agent may do in the repository is another question, and `AGENTS.md` answers it (FLOW-13).
- **Source:** [AI policies in the most-starred repositories](https://arxiv.org/abs/2609.07542)
