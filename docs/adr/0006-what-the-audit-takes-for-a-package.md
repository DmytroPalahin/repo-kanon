# ADR-0006: What the audit takes for a package of a monorepo

**Status:** Accepted · **Date:** 2026-12-25

## Context

The audit read one manifest, the `package.json` or the `pyproject.toml` at the root. That is the whole
project in most repositories, and wrong in a monorepo:

- In a workspace the root is private and the packages people install are below it. On vite and on zod the
  audit said "not a package" and skipped the rules of a package: the versions tested, the built package,
  the version in one place.
- With `backend/pyproject.toml` beside `frontend/package.json` and nothing at the root, it found no code.

A manifest below the root is not always a package. Vite holds more than 300 files `package.json`: five
are packages, and the others are the fixtures of its tests, the projects of its playground and the
templates it ships. Counting them all would bury the five, and a rule judged on a fixture is a false
finding.

## Decision

A package is a manifest (`package.json`, `pyproject.toml`) that is one of:

1. **at the root**;
2. **a member of a workspace** that the root declares: `packages` of `pnpm-workspace.yaml`, `workspaces` of
   `package.json` for npm, yarn and bun, `members` of `[tool.uv.workspace]`. A glob that starts with `!`, and
   `exclude` of uv, take folders out. pnpm reads its own file, so that file wins over `workspaces`;
3. **a project of its own**: a manifest with a name, at most three folders below the root, outside every
   other package of its kind. For `package.json` a name is not enough, since a file with a name alone marks
   a folder: it also needs a version, dependencies or scripts.

The folders named for tests, fixtures, examples, templates, playgrounds, demos and benchmarks, the folders
of other people's code (`node_modules`, `vendor`, `third_party`) and those that start with a dot hold no
package, even where a workspace names them. A folder that itself has such a name is a package only when it
is built to install: `packages/templates` can be a library, `packages/examples` with `"private": true` is not.

`Repo.packages` in `kanon_reader.py` holds them, each with its path, kind, name, version, whether it is built
to install (not private, or with a build system) and the file that names it a member. The report shows them
before any rule reads them: `packages` in `--json`, and one line in Markdown when there is more than one.

The steps come one at a time, each with `make field` before and after: first the packages and no change of
a verdict, then the rules of a package judged for each package.

## Consequences

- A person sees which packages the audit found before trusting what it says of them, and an agent can
  compare the list with the repository.
- What a repository writes costs a bounded time: 50 globs of 200 characters for a workspace, members six
  folders deep, 1,000 manifests read, and the rest counted in the report as not read. The globs are matched
  name by name with `fnmatch`, never as one regular expression built from the text of a stranger.
- Not found yet: the packages of a workspace declared below the root, of Lerna, Rush or Nx without a
  workspace of the package manager, of Cargo and of Go; and a root with `setup.py` alone, which stays a
  Python project for the rules and is no package in the list.
- A project that keeps a real package in a folder named `examples` or `tests`, and private, does not see it
  in the list. The list of names is one constant, `NOT_A_PACKAGE`.
- Until the rules read the list, they still judge the manifest at the root. The skill's instructions and
  the changelog say so; the report does not.
