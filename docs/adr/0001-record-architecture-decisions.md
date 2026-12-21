# ADR-0001: Record architecture decisions

**Status:** Accepted · **Date:** 2026-12-21

## Context

The choices of a project (a dependency, a storage, a protocol, a way to structure the code) are made in
conversations, and a conversation is forgotten. The code later shows what was chosen; it never shows what
was refused, nor why.

## Decision

A decision that shapes the project gets a record in `docs/adr/`, written in the pull request that makes it:
a number, a title, a status and a date, then three parts. **Context** is what was true and what was on the
table. **Decision** is what is done. **Consequences** lists what is gained (✅) and what is paid (⚠️).

A record is not rewritten when the decision changes: a new record supersedes it, and the old one says so in
its status. The [index](README.md) lists them all.

## Consequences

- ✅ A reader finds why the project is built this way, and what was weighed against it.
- ✅ A decision is reviewed like code, in a pull request, before the code that follows it.
- ⚠️ A few minutes more for each decision, and a document to keep honest.
