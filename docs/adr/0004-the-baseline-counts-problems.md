# ADR-0004: The baseline counts problems, and names only rules

**Status:** Accepted · **Date:** 2026-12-22

## Context

A project that adopts the audit late gets every old finding at once. If they fail CI, nobody puts the audit in
CI; if CI ignores failures, it guards nothing. A baseline accepts what is there today and stops what is new.

The question is what it remembers of a finding. The text of a finding names files, line numbers and commits,
which move with every change: a baseline of texts fails on work that broke nothing. A baseline of rule names
alone never fails again, even when a project with one action that is not pinned gets ten.

## Decision

`.kanon.toml` holds the baseline as a number per rule: how many problems the rule found when somebody ran
`--write-baseline`. A rule with that many problems or fewer is `known` and does not fail; with more, it fails.
The option writes this table and nothing else, and it is the only thing the audit ever writes.

## Consequences

- ✅ Moving code, or solving a part of a finding, never fails CI.
- ✅ The file says nothing about the weaknesses it accepts but their rule and number, and a review sees each
  number that grows.
- ⚠️ A problem solved and another made in the same rule cancel each other out.
- ⚠️ A new file can have more problems than no file: a first README may fail DOC-01, where its absence was one
  known problem. Writing the baseline again settles it.
