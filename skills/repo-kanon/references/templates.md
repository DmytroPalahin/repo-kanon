# Templates and the rules they serve

Each template of `assets/`, where it goes, and the rules that ask for it. Read this file when you plan which files to add, and again when you copy them.

A file has to earn its place: somebody reads it, keeps it true and moves it along with every change. So a template is proposed only when a rule of its line fails in the profile of the repository, and never next to a tool or a document that already does the job. When every rule of a line passes or does not apply, leave the template where it is.

## The table

| Template | Goes to | Rules |
| --- | --- | --- |
| `assets/gitignore` | `.gitignore` | LAY-02 |
| `assets/gitattributes` | `.gitattributes` | LAY-03 |
| `assets/editorconfig` | `.editorconfig` | LAY-04 |
| `assets/AGENTS.md` | `AGENTS.md`; a `CLAUDE.md` with the line `@AGENTS.md` when the project has one, or people use Claude Code before 2.1.277 | LAY-12, FLOW-13 |
| `assets/Makefile` | `Makefile`; in `core` only when the project has no runner of its own (npm scripts, just, tox, nox) | QA-01, QA-02, QA-03, TST-01, GH-18 |
| `assets/pre-commit-config.yaml` | `.pre-commit-config.yaml`; in `core` not next to husky, lefthook or simple-git-hooks: add the missing checks to theirs | QA-05, QA-06, QA-07, QA-08, QA-09, QA-10, QA-12, QA-13 |
| `assets/markdownlint-cli2.yaml` | `.markdownlint-cli2.yaml` | QA-11 |
| `assets/lychee.toml` | `.lychee.toml` | DOC-12 |
| `assets/python/pyproject.toml` | `pyproject.toml`, merged into the one that exists | LAY-05, QA-12, SEC-13, TST-02 |
| `assets/github/workflows/ci.yml` | `.github/workflows/ci.yml` | CI-01, CI-05, CI-07, TST-03, SEC-04, TST-08, TST-09, TST-10, TST-11 |
| `assets/github/workflows/ci-projects.yml` | `.github/workflows/ci.yml`, in place of `ci.yml`, where the projects are in folders of their own (`backend/`, `frontend/`) | CI-01, CI-05, CI-07, CI-08, SEC-04, TST-08, TST-09, TST-10, TST-11 |
| `assets/github/workflows/release.yml` | `.github/workflows/release.yml` | CI-11, CI-12, SEC-05, SEC-06, SEC-07, SEC-14 |
| `assets/github/workflows/links.yml` | `.github/workflows/links.yml` | DOC-12 |
| `assets/github/workflows/scorecard.yml` | `.github/workflows/scorecard.yml` | SEC-08 |
| `assets/github/workflows/repo-kanon.yml` | `.github/workflows/repo-kanon.yml`, when the audit runs in CI as the action and not as a script of `tools/` | TST-08, TST-09, TST-10, TST-11 |
| `assets/github/actionlint.yaml` | `.github/actionlint.yaml`, when actionlint refuses a new runner or a new syntax | QA-09 |
| `assets/github/dependabot.yml` | `.github/dependabot.yml`, not next to Renovate | SEC-03 |
| `assets/github/rulesets/main.json` | `.github/rulesets/main.json` | GH-04, FLOW-01, FLOW-09, TST-08 |
| `assets/github/rulesets/release-tags.json` | `.github/rulesets/release-tags.json`, when the project tags releases | GH-05, FLOW-12 |
| `assets/github/ISSUE_TEMPLATE/bug.yml` | `.github/ISSUE_TEMPLATE/bug.yml` | DOC-07, DOC-08 |
| `assets/github/ISSUE_TEMPLATE/feature.yml` | `.github/ISSUE_TEMPLATE/feature.yml` | DOC-07, DOC-08 |
| `assets/github/ISSUE_TEMPLATE/tooling.yml` | `.github/ISSUE_TEMPLATE/tooling.yml`, when the maintainers open issues for their own changes | DOC-08, FLOW-02 |
| `assets/github/ISSUE_TEMPLATE/config.yml` | `.github/ISSUE_TEMPLATE/config.yml` | DOC-07 |
| `assets/github/PULL_REQUEST_TEMPLATE.md` | `.github/PULL_REQUEST_TEMPLATE.md` | DOC-09, DOC-10, DOC-18, FLOW-08 |
| `assets/github/CODEOWNERS` | `.github/CODEOWNERS` | DOC-11, SEC-15 |
| `assets/docs/README.md` | `README.md` | DOC-01, DOC-15 |
| `assets/docs/CONTRIBUTING.md` | `CONTRIBUTING.md` | DOC-03, DOC-18, FLOW-11 |
| `assets/docs/SECURITY.md` | `SECURITY.md` | DOC-04 |
| `assets/docs/CODE_OF_CONDUCT.md` | `CODE_OF_CONDUCT.md` | DOC-05 |
| `assets/docs/CHANGELOG.md` | `CHANGELOG.md` | DOC-06 |
| `assets/docs/SUPPORT.md` | `SUPPORT.md` | DOC-16 |
| `assets/docs/ARCHITECTURE.md` | `docs/ARCHITECTURE.md` | LAY-08 |
| `assets/docs/adr/README.md` | `docs/adr/README.md` | LAY-09 |
| `assets/docs/adr/0001-record-architecture-decisions.md` | `docs/adr/0001-record-architecture-decisions.md` | LAY-09 |
| `assets/tools/commit_msg.py` | `tools/commit_msg.py`, unchanged | FLOW-04, FLOW-05, TST-12 |
| `assets/tools/changelog.py` | `tools/changelog.py`, unchanged | FLOW-10, FLOW-11, TST-12 |
| `scripts/audit.py` | `tools/kanon_audit.py`, unchanged, and with it `scripts/kanon_reader.py` as `tools/kanon_reader.py`, unchanged and under that name: the two halves of one release | TST-08, TST-09, TST-10, TST-11 |
| `assets/kanon.toml` | `.kanon.toml`, with each rule the user declined under `[skip]` | TST-08, TST-09, TST-10, TST-11 |

## Templates that go together

- **The audit in CI.** There are two ways, and a repository takes one. The script: `scripts/audit.py` copied to `tools/kanon_audit.py` and `scripts/kanon_reader.py` to `tools/kanon_reader.py`, always the two together, which `make audit` runs in the Lint job and on the machine of each person, without the network; it costs two files of almost 7,000 lines in `tools/`. The action: `repo-kanon.yml`, one workflow and no script; the audit then runs on GitHub only, and Dependabot proposes its new versions. In `strict` a rule asks for one of them (TST-08 to TST-11): the templates come with the script, so for the action remove the target `audit` from the `Makefile` and its step from `ci.yml`. In `starter` and `core` no rule asks for it: offer it, the action first, and say what each way costs. Without it, remove the target and the step as well.
- **The settings of the audit.** `.kanon.toml` is worth its place without the script too, as soon as the profile is not `core` or a rule is left out: the next audit starts from it.
- **The tools of the commits.** `commit_msg.py` and `changelog.py` serve the hooks, the `Makefile` and the workflows of the templates. When the project has commitlint, release-please, changesets or semantic-release, keep that tool, and take its calls out of the templates instead.
- **A monorepo.** A repository takes one workflow of CI: `ci-projects.yml` where each project has a folder and a lock file of its own, `ci.yml` for one project at the root and for a workspace. `references/monorepo.md` gives the lines of the `Makefile`, of the hooks and of `dependabot.yml` that change with it.
- **A workflow that exists is changed, not replaced.** `ci.yml` is for a project without CI. In one that has it, add the missing lines (`permissions`, `timeout-minutes`, `persist-credentials`) to its own workflows.
