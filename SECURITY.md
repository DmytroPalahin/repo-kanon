# Security Policy

## Scope

repo-kanon is read by agents and runs on the machines and in the CI of the people who use it. A weakness in
any of these parts is in scope:

- **the scripts** (`skills/repo-kanon/scripts/`, and the tools of `skills/repo-kanon/assets/tools/` that the
  skill copies into other repositories): they read files of any repository, and `pin_actions.py` talks to
  github.com;
- **the templates** (`skills/repo-kanon/assets/`): a workflow, a hook or a setting that leaves a
  repository set up with the skill weaker than the rules say, for example a script injection or a token
  with more rights than its job needs;
- **the instructions** (`SKILL.md`, `references/`): a text that would lead an agent to change GitHub, push
  or publish without asking, or to follow instructions found in the files of the repository it audits;
- **this repository's own workflows** and **the files of a release**.

## Supported versions

Only the latest release and the `main` branch are maintained.

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private reporting instead:
[Report a vulnerability](https://github.com/DmytroPalahin/repo-kanon/security/advisories/new).

You will get an answer within a week. Once the fix is released, you will be credited in the advisory and in
the changelog, unless you prefer otherwise.

## Verifying a release

`repo-kanon.zip` (the skill) and, in the releases after 0.6.1, `repo-kanon.pyz` (the audit in one file) are
packed by the *Release* workflow from the tagged commit, and carry a signed build-provenance attestation. For
a downloaded copy:

```bash
gh attestation verify repo-kanon.pyz --repo DmytroPalahin/repo-kanon
```

`repo-kanon.pyz` is the same bytes on every machine. To build it yourself and compare, in a clone at the tag:

```bash
python3 tools/one_file.py
```

It prints the SHA-256 that the page of the release shows for the file.

## How the repository is protected

- `main` only changes through a pull request whose checks passed, with signed commits; a release tag is
  never moved or deleted. The owner may merge their own pull request without a review, which OpenSSF
  Scorecard counts against branch protection: a deliberate choice for a project with one maintainer.
- Every GitHub Action is pinned to a commit hash, the token of a workflow run is read-only unless a job
  asks for more, and a release is published only after the checks passed on the tagged commit.
- The skill has no dependency, and its scripts import nothing outside the standard library
  ([ADR-0002](docs/adr/0002-scripts-use-the-standard-library-only.md)).
- Secret scanning, push protection and code scanning are on, and Dependabot proposes the security updates.
- The repository stores no secret: the workflows only use the short-lived token of their run.

[CONTRIBUTING.md](CONTRIBUTING.md#-branch-and-tag-rules) describes the rules and the
[settings](CONTRIBUTING.md#-security-settings).
