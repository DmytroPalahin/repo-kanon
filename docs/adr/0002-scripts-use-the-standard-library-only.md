# ADR-0002: The scripts use the standard library of Python 3.9 only

**Status:** Accepted · **Date:** 2026-12-21

## Context

The skill runs its scripts (`audit.py`, `pin_actions.py`) and copies two more (`commit_msg.py`,
`changelog.py`) into the repositories it sets up. They run on the machine of the person who uses the skill,
inside whatever agent they use, and in the CI of every repository set up with it. Nothing is installed
first: the agent calls `python3`, and on macOS that is the Python 3.9 of the Command Line Tools.

The audit reads YAML, TOML, JSON, Markdown and Makefiles. Libraries for each exist (PyYAML, a Markdown
parser), and would make the code shorter and some checks more exact.

## Decision

The scripts import nothing outside the standard library, and run on Python 3.9 and every newer version.
They carry small parsers of their own for the subset of each format the rules need, and read TOML with
`tomllib` where it exists (3.11) and with patterns before. Annotations use `from __future__ import
annotations`, and the code nothing newer than 3.9 offers.

## Consequences

- ✅ `python3 audit.py` works on a fresh machine, in any agent, with no `pip install` and no network: a
  skill that has to install a dependency first fails for most of the people who try it.
- ✅ The copied tools add no dependency to the repositories that receive them.
- ✅ Nothing in the supply chain of the skill can be compromised but the skill itself.
- ⚠️ The parsers read a subset of each format. A file they misread gives a wrong result: the skill tells
  the agent to trust the file over the script, and the report lists the files it could not read.
- ⚠️ The tests run on every Python from 3.9 to the newest, and ruff targets 3.9, so that no newer syntax
  slips in.
