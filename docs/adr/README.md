# 🧭 Decision records

A decision that shapes the project, and what was weighed against it. Each record has a number, a title, a
status and a date, then three parts: **Context**, **Decision** and **Consequences**.

| Record | Status |
| --- | --- |
| [ADR-0001: Record architecture decisions](0001-record-architecture-decisions.md) | Accepted |
| [ADR-0002: The scripts use the standard library of Python 3.9 only](0002-scripts-use-the-standard-library-only.md) | Accepted |
| [ADR-0003: The skill changes GitHub only after a yes, through files and commands it shows](0003-github-changes-only-after-a-yes.md) | Accepted |
| [ADR-0004: The baseline counts problems, and names only rules](0004-the-baseline-counts-problems.md) | Accepted |
| [ADR-0005: The audit is two files: the rules, and what reads a repository](0005-the-audit-is-two-files.md) | Accepted |
| [ADR-0006: What the audit takes for a package of a monorepo](0006-what-the-audit-takes-for-a-package.md) | Accepted |
| [ADR-0007: Where the audit finds the code of a repository](0007-where-the-code-of-a-repository-is.md) | Accepted |
| [ADR-0008: What a must rule of the core profile asks for](0008-what-a-must-rule-of-core-asks-for.md) | Accepted |
| [ADR-0009: The audit also ships as one file that Python runs](0009-the-audit-also-ships-as-one-file.md) | Accepted |

## 📝 Add a record

1. Copy the latest record to `NNNN-title-in-lower-case.md`, with the next number.
2. Write it in the pull request that makes the decision, and add its line to the table above.
3. A record is never rewritten when the decision changes: a new one supersedes it, and the old one says so
   in its status (`Superseded by ADR-NNNN`).
