<!-- repo-kanon template (rule DOC-04). Replace every {{…}} placeholder and describe the scope
of this project in its own words. -->

# Security Policy

## Scope

<!-- What runs where, with which secrets, and what reads untrusted input. -->

- **the code** of {{PROJECT}};
- **the GitHub Actions workflows** and the **build tooling** (`tools/`, `Makefile`);
- **the files of a release**.

## Supported versions

Only the latest release and the `main` branch are maintained.

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private reporting instead:
[Report a vulnerability](https://github.com/{{REPO}}/security/advisories/new).

You will get an answer within a week. Once the fix is released, you will be credited in the advisory and in
the changelog, unless you prefer otherwise.

## Verifying a release

The files of a release are built by the *Release* workflow from the tagged commit, and each one carries a
signed build-provenance attestation. For a downloaded file:

```bash
gh attestation verify <file> --repo {{REPO}}
```

## How the repository is protected

- `main` only changes through a pull request whose checks passed, with signed commits; a release tag is
  never moved or deleted. The owner may merge their own pull request without a review, which OpenSSF
  Scorecard counts against branch protection: a deliberate choice for a project with one maintainer.
- Every GitHub Action is pinned to a commit hash, the token of a workflow run is read-only unless a job
  asks for more, and a release is published only after the checks passed on the tagged commit.
- Secret scanning, push protection and code scanning are on, and Dependabot proposes the security updates.
- The repository stores no secret: the workflows only use the short-lived token of their run.

[CONTRIBUTING.md](CONTRIBUTING.md#-branch-and-tag-rules) describes the rules and the
[settings](CONTRIBUTING.md#-security-settings).
