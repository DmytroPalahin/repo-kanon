# ADR-0005: The audit is two files: the rules, and what reads a repository

**Status:** Accepted · **Date:** 2026-12-25

## Context

The audit was one file, `audit.py`, and that was worth something: a project copies one file, a person who
wants to know what the skill runs reads one file, and the action runs it from its own checkout.

It grew with the rules to 262,004 bytes. Claude's plugin directory holds back a plugin with a file above
262,144 bytes, and a test keeps every file of the skill under that. With 140 bytes left, no check could be
added: support for monorepos and two known gaps of the audit waited for room.

Other ways to make room were weighed:

- **Shorter text in the same file**: fewer comments and docstrings. It buys a few thousand bytes once, and
  makes the file harder to read for the person who checks what it does.
- **The catalogue in a data file.** The script would read it at run time: still two files, and the second one
  out of reach of the linter and the type checker.
- **A package**, a folder with several modules. A project would carry a folder in `tools/`, and the action,
  `make audit` and every document would name a folder instead of a script.
- **One file built for the release from several sources.** What ships would not be what was reviewed, and it
  would be above the limit all the same.

## Decision

Two files, next to each other in `scripts/`:

- `kanon_reader.py` is how a repository is read: the readers of YAML, TOML, Markdown, a Makefile, the
  workflows and the changelog, what `git` and `gh api` answer, the class `Repo`, and the constants and helpers
  these use. It writes nothing, and knows nothing of the rules: it never imports `audit.py`.
- `audit.py` is the catalogue, the checks, `.kanon.toml` with its baseline, the report and the command line.
  It is the script to run, and it imports the other by name.

`audit.py` adds its own folder to the end of Python's path, after the standard library. Without that the
action could not run it: `-I` leaves the folder of a script out of the path, so that nothing is imported from
the repository under audit. That repository is still never in the path. `audit.py` also tells Python to keep
no compiled copy of the second file, so the audit goes on writing its baseline and nothing else. When the
second file is missing, or lacks a name the first one asks for, the audit stops with one line that says so.

A project that runs the audit as a script copies both: `tools/kanon_audit.py`, which may have any name, and
`tools/kanon_reader.py`, which keeps its name because the first imports it.

## Consequences

- ✅ Room again: about 184,000 and 81,000 bytes, so 78,000 for checks and 181,000 for readers.
- ✅ The action, `make audit` and `python3 audit.py` are called as before.
- ✅ A reader can be read and tested without the rules, and the type checker follows the import.
- ⚠️ A copy is two files of the same release. Two files of different releases that import without an error
  are not told apart.
- ⚠️ The folder of the script is in the path whatever the options of Python. It holds the files of the skill,
  or the `tools/` of the project that copied them, which Python puts first in the path anyway when the script
  is run without `-I`.
- ⚠️ When one of the two files nears the limit again, a part of it moves to a third file the same way: the
  checks of a stack, or the report.
