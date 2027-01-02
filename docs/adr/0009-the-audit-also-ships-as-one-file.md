# ADR-0009: The audit also ships as one file that Python runs

**Status:** Accepted · **Date:** 2027-01-02

## Context

People want to see what the audit says about their repository before they install a skill. They had to clone
this repository, with its tests, its evals and its site, and call a script five folders deep, at whatever
commit `main` was. The script alone is not enough: it imports `kanon_reader.py`, and it reads the texts of
the rules to say why a rule matters and how to fix it.

What was weighed:

- **A package on PyPI**, for `uvx repo-kanon` or `pipx run`. The shortest command, but it needs a build
  backend, an account and a second place to publish, and a name to guard there.
- **A wheel, or `uvx --from git+https://…`.** No account, but a build backend, and uv on the machine of the
  reader.
- **One long `.py`** made by joining the two scripts and the texts. It runs as it is, but it is a third
  form of the same code, which nobody wrote and every test would have to cover.
- **A zip archive that Python runs** (the form of `zipapp`, in the standard library since 3.5).

## Decision

A release ships `repo-kanon.pyz`, a zip archive with the two scripts of the audit, the texts of the rules,
the license and a `__main__.py`. `python3 repo-kanon.pyz PATH` is the audit, with the same options and the
same report. `tools/one_file.py` makes it, and `make package` calls that.

1. **The scripts go in unchanged.** The audit knows that it is in an archive by one thing: the folder of the
   skill is a file. Then it reads the texts from there.
2. **It is made from the commit**, like `repo-kanon.zip`: a file that is not in Git is missing in CI too,
   not only in the release.
3. **One commit, one file.** The names are sorted, the dates are fixed and nothing is compressed, so the
   file is the same bytes on every machine: whoever does not trust the release builds it and compares.
4. **It is the audit, not the skill.** The templates and `SKILL.md` stay in `repo-kanon.zip`: without an
   agent nobody follows them.

## Consequences

- A look takes one download of half a megabyte and one command, and needs Python 3.9 and git, as before.
- Both files carry a provenance attestation, and both are locked with the release.
- The file holds the rules of its release. It does not look for a newer one: the audit reaches nothing but
  GitHub, and that only with `--github`.
- CI compares the report of the file with the one of the script on this repository, and the tests do so on
  small projects, with `-I`, through a link and in a terminal.
