# ADR-0008: What a must rule of the core profile asks for

**Status:** Accepted · **Date:** 2027-01-02

## Context

A **must** says that a stranger can do harm, or that nobody may use the project. On the 16 well-known
repositories of `tools/field.txt` the audit in `core` still failed 4.6 must rules on average after its own
faults were corrected. Three of the rules failed for something else: they asked how this project keeps its
own repository.

| Rule | What it asked | What the harm is |
| --- | --- | --- |
| GH-04 | the file `.github/rulesets/main.json`, in our form; none of the 16 has it | a default branch that can be deleted, rewritten or pushed to |
| SEC-03 | a cooldown of 7 days and a group in every entry of Dependabot | a release taken the hour it is published; Dependabot waits 3 days by itself |
| LAY-06 | no tracked file over 1 MB | a clone that gets heavy |

Most of these repositories are protected on GitHub. Somebody who reads "must" beside a thing that is no
danger stops believing the rest, and the rest is a workflow that hands out a write token.

## Decision

1. **In `starter` and `core` a must rule asks for the guard, in whatever form the project has it.** What
   GitHub does by itself counts, as long as nothing in the repository switches it off.
2. **`strict` asks for the form this project recommends:** the ruleset as a file, a week, groups, 1 MB. The
   templates and the setup follow it in every profile, because a new file costs nothing more in its best form.
3. **What only GitHub can tell is for a person while GitHub is not read.** GH-04 without its file is `manual`
   without `--github`, and `manual` for a visitor who may not see how a branch is protected. It is never a
   failure on a guess. A repository that is on no server has no guard, and fails.
4. **The detail still names what was let through**, where it is worth a look: a file over 1 MB, a branch that
   is protected without the file.

Not chosen:

- **To make the three rules `should`.** An unprotected branch and a release taken at once are real harm, and a
  baseline or `--fail-on must` has to hold them.
- **To drop the file of the ruleset from the rules.** A setting in a file can be reviewed and compared, which
  is why `strict` and the templates keep it.

## Consequences

- On the 16 repositories this takes the must rules that fail in `core` from 4.6 to 3.3 on average, and changes
  no result in `strict`. With
  `--github` GH-04 passes in 3 of them, fails in 3 whose branch is open in some way, and is for an admin to
  read in the other 10.
- Nothing that passed before fails now. An entry that sets `default-days: 7` and a shorter `semver-patch-days`
  passes as it did.
- A file `main.json` that exists is judged in every profile, also on a branch that GitHub protects: it is a
  promise, and `make rulesets` would send it.
- 1, 3 and 10 are numbers of this project or of GitHub, kept as constants in `audit.py`. When GitHub changes
  what Dependabot waits by itself, `DEFAULT_COOLDOWN` changes with it.
- Since 0.6.2 the `should` rules beside GH-04 follow points 1 and 3 as well: FLOW-09 (the required checks), GH-05 and
  FLOW-12 (the release tags). They judged files that none of the 16 repositories has, while GitHub requires checks in
  five of them and locks the release tags of four. One report said "look at GitHub" about a branch and "fail"
  about its checks.
