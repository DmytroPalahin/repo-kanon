# The rules and the OSPS Baseline

The [Open Source Project Security Baseline](https://baseline.openssf.org/versions/2026-08-28.html) of the OpenSSF lists what a secure project does, in three levels. Level 1 is for every project, whatever its size: 24 requirements. The report has one line on it:

> OSPS Baseline 2026.08.28, level 1: of 24 requirements, 8 met by rules that pass, 2 behind a rule that fails, 14 for a person to read. This is no proof of compliance.

- **Met by rules that pass:** each rule of the row passes. A rule that does not apply to the project is left out of the count.
- **Behind a rule that fails:** a rule asks for the same thing, and often for more. Read its detail: the project may meet the requirement in another way.
- **For a person to read:** no rule answers it, or the rule could not see it. Most rows that name a `GH` rule need `--github`.

The numbers are those of the version named, and the names lack the prefix `OSPS-`. In `--json`, `osps_baseline` lists the requirements of each kind. The line appears when every rule of the table has run, so not in the profile `starter` nor with `--only`.

## Level 1

| Requirement | What it asks, in short | Rules | What a person reads |
| --- | --- | --- | --- |
| AC-01.01 | a second factor to change anything sensitive | | GitHub asks it of people who contribute code; in an organisation, that it is required of every member |
| AC-02.01 | a new collaborator starts with the least rights | | the base permission of the organisation |
| AC-03.01 | nobody commits straight to the default branch | GH-04 | |
| AC-03.02 | deleting the default branch is not an accident | GH-04 | |
| BR-01.01 | CI treats a title or a branch name as untrusted | CI-09 | other ways in, such as a file of an artifact |
| BR-01.03 | the code of a stranger never meets the credentials of CI | CI-10, CI-15 | |
| BR-03.01 | the addresses the project gives use HTTPS | | the links of the README and of the site |
| BR-03.02 | the downloads come over an authenticated channel | | the same, for the packages; GitHub Releases, PyPI and npm do |
| BR-07.01 | a secret cannot be committed by accident | GH-06 | |
| DO-01.01 | after a first release, a guide for the users | | that the README or the documentation covers the basic use |
| DO-02.01 | after a first release, a guide for reporting defects | | that a document says how; the forms of DOC-07 help |
| GV-02.01 | a public place to discuss changes and problems | | that the issues or the discussions are open |
| GV-03.01 | the way to contribute is written down | DOC-03 | |
| LE-02.01 | the licence of the source is free or open source | | that the licence DOC-02 finds is on the list of the OSI or the FSF |
| LE-02.02 | so is the licence of what is released | | the same, for the packages and their bundled files |
| LE-03.01 | the licence is in a file of the repository | DOC-02 | |
| LE-03.02 | the licence comes with each release | DOC-02 | that a package published elsewhere holds the file |
| QA-01.01 | the source is public, at an address that stays | | that the repository is public |
| QA-01.02 | the record of who changed what is public | | the history on GitHub, once the repository is public |
| QA-02.01 | the direct dependencies are listed | LAY-05 | |
| QA-04.01 | the other repositories of the project are listed | | the README, when there are several |
| QA-05.01 | no generated program is tracked | | the list of `git ls-files`; LAY-06 finds only the large ones |
| QA-05.02 | no binary file that nobody can review is tracked | | the same |
| VM-02.01 | the documents name a contact for security | DOC-04 | |
