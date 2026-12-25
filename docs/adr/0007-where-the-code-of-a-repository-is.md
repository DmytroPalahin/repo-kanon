# ADR-0007: Where the audit finds the code of a repository

**Status:** Accepted · **Date:** 2026-12-25

## Context

The audit took what a repository is written in from the manifest at its root: `pyproject.toml`, `setup.py`
or `requirements.txt` for Python, `package.json` for Node.js. With `backend/pyproject.toml` beside
`frontend/package.json` and nothing at the root, it found no code. Six rules were skipped with "no code: no
manifest", one of them a `must` of the `starter` profile (a command that runs the tests), and the rules
that did run read the settings of the tools at the root, where there are none.

[ADR-0006](0006-what-the-audit-takes-for-a-package.md) names such folders projects of their own, and LAY-05
and SEC-03 read their dependencies. What stayed open is when such a project is the code of the repository.
It is not always: a project in Go keeps the site of its documentation in `website/`, with a `package.json`.
Read as a Node.js project, that repository would fail the rules of a linter and of a test suite for its
site, and say nothing true of its code.

## Decision

1. **A manifest at the root speaks for the whole repository**, as before. A project below it is not read as
   code.
2. **Where the root holds no manifest, the projects in folders of their own stand for it.** `Repo.homes` in
   `kanon_reader.py` gives, for Python and for Node.js, the folders that hold the code: the root, or those
   projects. Each is read as the root would be:
   - the file that names the runtime, in its folder or at the root, since the tools look upward;
   - the settings of Ruff in its folder, else at the root: Ruff reads the nearest configuration;
   - the settings of pytest and of coverage.py in its own manifest and folder;
   - what `.gitignore` names, at the root or in a `.gitignore` of its own;
   - the scripts of its `package.json`, as commands run from its folder (`cd frontend && pnpm run test`),
     so that a step of CI is followed into them.

   A problem starts with the folder: `backend: no .python-version`.
3. **Two kinds of project do not stand for the root.** With the manifest of a stack the audit does not read
   at the root (`go.mod`, `Cargo.toml`, `pom.xml` and the like), the code is at the root, and the audit says
   "no code" as before. And a folder named for a site (`docs`, `documentation`, `website`, `site`, `www`)
   is not what a repository is written in.
4. **A lock file is read wherever a project of its own keeps one**, also beside a manifest at the root, as
   LAY-05 and SEC-03 do: it is marked as generated (LAY-03), CI installs from it alone (CI-08), and its
   package manager waits before it takes a release, by the settings of that folder (SEC-13).

Not chosen:

- **Every project of its own as code, also beside a manifest at the root.** A library with a site in
  `docs/package.json` would be asked for ESLint and for tests of that site. A repository whose root
  `package.json` only holds tools, with the code in folders, would gain: its code would be read. The first
  case is the common one.
- **A setting of `.kanon.toml` that names the folders of the code.** It is exact, but a first audit has no
  such file, and that audit has to be right. It can still come for what the two lists of names miss.

## Consequences

- The same project gets the same result at the root and one folder down: a test moves the model project of
  the tests into `backend/` and compares every rule, in `core` and in `strict`.
- A repository with a manifest at the root gets the result it got. None of the 16 repositories of
  `tools/field.txt` keeps its code below a root without a manifest: tests alone cover this.
- The names of the sites and the manifests of the other stacks are two constants, `BESIDE_THE_CODE` and
  `OTHER_STACK`. A project whose code is in a folder named `site/` is not read as code: `--json` still lists
  its package, and the report does not say that no rule read it.
- Not read yet in such a repository: a package that a project builds to install (TST-03, TST-06 and FLOW-10
  judge the root and the members of a workspace), a `Makefile`, tox, nox or just in the folder of a project
  (`make -C backend test`), a manager of Git hooks installed from the `package.json` of a project, and the
  members of a pnpm workspace that has no `package.json` at the root.
- The scripts of 20 projects at most are commands, and only those of a folder whose path is a plain name:
  the report tells people to run them.
