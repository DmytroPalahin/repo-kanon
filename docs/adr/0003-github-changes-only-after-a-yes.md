# ADR-0003: The skill changes GitHub only after a yes, through files and commands it shows

**Status:** Accepted · **Date:** 2026-12-21

## Context

Half of what makes a repository safe lives on GitHub, not in its files: rulesets, secret scanning, merge
methods, the permissions of the token, the environments that publish. An agent with `gh` can change all of
it in seconds, and some of it is hard to undo: an immutable release, a tag that can never be used again, a
ruleset that locks the owner out of a push they needed.

The settings are also invisible: once changed in a web page, nobody can review them, compare them, or set
up the next repository the same way.

## Decision

The settings are written down in the repository: the rulesets as JSON in `.github/rulesets/`, the rest as
`gh` commands in the targets of the `Makefile` (`github-settings`, `rulesets`, `immutable-releases`), each
with a comment saying what it does. The audit reads GitHub with GET requests only. The skill applies the
settings only after the person said yes to that group in the conversation, a release always gets its own
yes, and the irreversible ones stay in targets of their own.

## Consequences

- ✅ Every setting can be reviewed in a pull request, compared with `make rulesets-check`, and applied
  again to the next repository.
- ✅ Nothing that cannot be undone happens because an agent took a request too broadly.
- ⚠️ A setup takes a few more turns of conversation, and some steps stay manual (the social preview, a
  trusted publisher on PyPI or npm): the report lists them.
