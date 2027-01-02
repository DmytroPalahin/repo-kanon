# The path of a change

How a change travels from an idea to a release: issues, branches, commits, pull requests, versions. Read this file when an audit reaches the history of the repository, when `CONTRIBUTING.md` or `AGENTS.md` is written, and before making any change in a repository that follows this standard.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## FLOW-01 · The default branch changes through pull requests only

- **Level:** should (must in strict) · **Profile:** core
- **Why:** The checks run on a pull request; a direct push skips all of them.
- **Check:** `gh api repos/$REPO/rules/branches/main --jq '.[].type'` lists `pull_request`, and `git log --first-parent --format=%s -20 origin/main` shows merges or squashed pull requests, not loose commits.
- **Fix:** Apply the ruleset of the default branch (`github-settings.md`). A commit made on the default branch by mistake moves to a branch with `git switch -c <branch>`.
- **Source:** [Rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)

## FLOW-02 · Every change starts with an issue

- **Level:** should · **Profile:** strict
- **Why:** The issue says why; the pull request says how. A year later the "why" is the part nobody remembers.
- **Check:** Each of the last ten merged pull requests closes an issue: `gh pr list --state merged --limit 10 --json number,closingIssuesReferences --jq '.[] | select(.closingIssuesReferences | length == 0) | .number'` prints nothing but the pull requests of Dependabot.
- **Fix:** Open the issue from its form first (`gh issue create`), then name it in the pull request with `Closes #N`.
- **Source:** a choice of this project; see also [Linking a pull request to an issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)

## FLOW-03 · A branch is named `<type>/<what>`

- **Level:** should · **Profile:** strict
- **Why:** The list of branches then reads like a list of work in progress.
- **Check:** The head branches of the last merged pull requests start with a type of the commit convention followed by `/` (`feat/`, `fix/`, `docs/`, `chore/`), in lower case with hyphens.
- **Fix:** Create the branch from an up-to-date default branch: `git switch -c fix/a-posting-without-a-place`.
- **Source:** a choice of this project; see also [Conventional Branch](https://conventionalbranch.org/)

## FLOW-04 · Commit messages follow Conventional Commits

- **Level:** should · **Profile:** core
- **Why:** A history that can be read by type is a history that can be searched, and a changelog that can be checked against it.
- **Check:** Each subject reads `<type>[(scope)][!]: <summary>` with a type among `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `style`, `ci`, `build`, `chore`, `revert`; it has 100 characters at most; the second line is empty. A `commit-msg` hook checks it, and the Lint job of CI checks the commits a pull request adds (`make commits`), since a hook is skipped by `--no-verify` and by the web editor. Messages git writes itself (`Merge …`, `Revert "…"`, `fixup! …`) pass.
- **Fix:** Add the validating tool of the stack reference, its hook and the `commits` target. Never rewrite published history to repair old messages.
- **Source:** [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)

## FLOW-05 · One emoji names the type of a commit

- **Level:** should · **Profile:** strict
- **Why:** The type is read at a glance in `git log --oneline` and in the list of commits on GitHub.
- **Check:** Each subject starts with the emoji of its type, then a space. A breaking change adds 💥 after it and `!` after the type.

  | Emoji | Type | Use it for |
  | :---: | --- | --- |
  | ✨ | `feat` | a new feature, module or setting |
  | 🐛 | `fix` | a bug fix |
  | ⚡ | `perf` | faster or lighter, same behaviour |
  | ♻️ | `refactor` | restructured code, same behaviour |
  | 📝 | `docs` | documentation only |
  | ✅ | `test` | tests only |
  | 🎨 | `style` | formatting, no change of logic |
  | 👷 | `ci`, `build` | pipelines, tooling, dependencies |
  | 🔧 | `chore` | configuration and housekeeping |
  | 🚀 | `chore(release)` | a release commit |
  | ⏪ | `revert` | a revert |

- **Fix:** The validating tool accepts the emoji and does not require it: a contributor who writes `fix: …` is not refused. The maintainer and the agent write it.
- **Source:** a choice of this project; see also [gitmoji](https://github.com/carloscuesta/gitmoji)

## FLOW-06 · Small commits, one topic each

- **Level:** should · **Profile:** strict
- **Why:** A commit that does one thing can be reverted, cherry-picked and understood.
- **Check:** A pull request reads as a list of steps: the code, its tests, the documents and the changelog line are separate commits, each with its own type.
- **Fix:** Stage by topic (`git add -p`). A history already pushed and reviewed is not rewritten.
- **Source:** [Workflows of Git](https://git-scm.com/docs/gitworkflows)

## FLOW-07 · Commits and release tags are signed

- **Level:** should · **Profile:** strict
- **Why:** Anyone can write a name and an email in a commit; a signature proves who holds the key.
- **Check:** `git log --format='%G? %h %s' -20 origin/main` shows `G` (or `E` for the commits GitHub signs itself) on every line, and `git tag -v vX.Y.Z` verifies the latest tag.
- **Fix:** Set `user.signingkey` and `commit.gpgsign true`, add the public key to GitHub, and require signatures in the ruleset. The email of the key, of git and of the account must be the same.
- **Source:** [Signatures of commits](https://docs.github.com/en/authentication/managing-commit-signature-verification/about-commit-signature-verification)

## FLOW-08 · A pull request closes its issue and carries its changelog line

- **Level:** should · **Profile:** core
- **Why:** The changelog is written when the change is fresh, by the person who knows what it does.
- **Check:** The pull request fills in its template, and its diff adds a line under `## [Unreleased]` of `CHANGELOG.md`. `make check` passed before the push.
- **Fix:** Add the line in a commit of its own (`docs(changelog): …`).
- **Source:** [Linking a pull request to an issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue), [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)

## FLOW-09 · A pull request merges when its checks are green on an up-to-date branch

- **Level:** should (must in strict) · **Profile:** core
- **Why:** The check then tested exactly what the merge gives.
- **Check:** GitHub requires a status check on the default branch, and a branch that is up to date: `gh api repos/$REPO/rules/branches/<branch>` names `required_status_checks` with `strict_required_status_checks_policy: true`, or the older branch protection does the same. A merge queue counts as up to date, because it tests what each merge gives. The strict profile asks for the same in `.github/rulesets/main.json`, and a file that exists is judged in every profile. Merged branches are deleted (`delete_branch_on_merge`).
- **Fix:** On GitHub, in the ruleset of the default branch (GH-04): "Require status checks to pass" with "Require branches to be up to date before merging". Then bring a branch up to date with `gh pr update-branch`, wait for CI, then `gh pr merge --merge --delete-branch` (or `--squash`).
- **Source:** [Rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)

## FLOW-10 · Versions follow Semantic Versioning, from one place

- **Level:** should · **Profile:** core · **Applies:** the project makes releases
- **Why:** A version written in three files disagrees with itself sooner or later.
- **Check:** The manifest of the package holds the version of the latest release; the newest section of `CHANGELOG.md` has the same one; the code reads it from the metadata of the package and never repeats it. A test compares the two files. A project that builds no package (a site, a profile, a set of tools) keeps `0.0.0` in its manifest: there the tag `vX.Y.Z` carries the version, and it matches the newest section. Without a changelog, the manifest is compared with the latest tag. In a monorepo every member of the workspace that is built to install holds its version, and is not behind a `CHANGELOG.md` in its own folder. When the root itself is no package, one version for all the members is compared with the changelog at the root, else with the latest tag.
- **Fix:** Remove the copies. `CONTRIBUTING.md` says what major, minor and patch mean for this project.
- **Source:** [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html)

## FLOW-11 · A release is a pull request, then a tag on its merge commit

- **Level:** should · **Profile:** core · **Applies:** the project makes releases
- **Why:** The release then passed the same checks as any change, and the tag names a commit of the default branch.
- **Check:** `make release-check VERSION=X.Y.Z` passes before the tag is made: the manifest is at that version, the changelog has its section, both are committed, and HEAD is on the default branch. The Release workflow runs it again before it builds.
- **Fix:** On a branch `chore/release-X.Y.Z`: rename `## [Unreleased]`, set the version, update the lock file, commit as `chore(release): X.Y.Z`, merge, then `git tag -s vX.Y.Z` on the merge commit and push the tag.
- **Source:** a choice of this project

## FLOW-12 · A release tag is never moved or deleted

- **Level:** should (must in strict) · **Profile:** core · **Applies:** the project makes releases
- **Why:** Someone already downloaded what the tag named. A tag that moves makes every earlier download unverifiable.
- **Check:** GitHub stops whoever moves or deletes a release tag: an active ruleset for these tags, or immutable releases (GH-05, `github-settings.md`).
- **Fix:** Protect the tags (GH-05). A release that went wrong is fixed by the next patch version.
- **Source:** [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html)

## FLOW-13 · An agent follows the same path, and asks before what cannot be undone

- **Level:** should (must in strict) · **Profile:** core
- **Why:** An agent that pushes to the default branch or tags a release on its own removes the one review a solo project has: its owner.
- **Check:** `AGENTS.md` says it: an agent opens the issue, works on a branch, opens the pull request and waits for CI. It merges only where the maintainer allowed it in that file. It never makes a release, moves a tag, changes a setting or a ruleset on GitHub, or bypasses a check without being asked in the conversation.
- **Fix:** Write these lines into `AGENTS.md` from `assets/AGENTS.md`.
- **Source:** a choice of this project; see also [AGENTS.md](https://agents.md/)

## FLOW-14 · Every open issue has a label

- **Level:** should · **Profile:** core · **Applies:** the repository has open issues
- **Why:** Labels sort the work, and an issue without one is an issue nobody has read yet. Triage is the habit of giving each new issue a type, an answer or a reason to close it within days.
- **Check:** `gh issue list --repo $REPO --state open --json number,labels` has no issue without a label.
- **Fix:** Read each one: label it, ask for what is missing, or close it with its reason (`gh issue close N --reason "not planned" --comment "…"`). `references/presentation.md` gives a weekly routine.
- **Source:** a choice of this project; see also [Managing labels](https://docs.github.com/en/issues/using-labels-and-milestones-to-track-work/managing-labels)

## FLOW-15 · An issue closes with every item of Done when ticked

- **Level:** nice · **Profile:** strict · **Applies:** the issues use task lists
- **Why:** The list says what done means. Ticked, it records that each item was checked; a box left empty after the merge is a promise nobody kept, or forgot to record.
- **Check:** `gh issue list --repo $REPO --state closed --json number,body,stateReason` has no issue closed as completed with a `- [ ]` left in its body (the last 100).
- **Fix:** Tick each item the merge did, with `gh issue edit N --body-file …`, or by hand. Open a new issue for an item that was not done, and link it.
- **Source:** a choice of this project

## FLOW-16 · No pull request waits more than a month

- **Level:** should · **Profile:** core · **Applies:** the repository has open pull requests
- **Why:** A pull request left open falls behind the default branch, and its author leaves for good. An update of Dependabot left open keeps a known hole open.
- **Check:** `gh pr list --repo $REPO --state open --json number,updatedAt` has none untouched for more than 30 days.
- **Fix:** Review it, then merge it or close it with a word on why. For Dependabot, merge it, or comment `@dependabot ignore this major version` with the reason.
- **Source:** a choice of this project
