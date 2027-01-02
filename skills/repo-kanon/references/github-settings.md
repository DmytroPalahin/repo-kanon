# Settings on GitHub

What lives on GitHub rather than in the files: the settings of the repository, its security features, its rulesets and the permissions of Actions. Read this file when an audit reaches GitHub, or before any setting is changed.

Every check here only reads, with `gh api`. Every fix changes the repository for everyone who uses it: show the user the list of changes first, apply them only after they agree, then read each value back. `$REPO` is `OWNER/NAME`.

GitHub shows most of these settings to an admin of the repository only. For everybody else it leaves the field out, or answers 404, the same as an admin gets for a setting that is off. So the audit gives `manual` there and never "off": an admin has to read these settings.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## GH-01 · Description, topics and homepage are set

- **Level:** should · **Profile:** starter
- **Why:** They are what search on GitHub and the preview of a shared link show.
- **Check:** `gh repo view $REPO --json description,repositoryTopics,homepageUrl` shows a description of one sentence, between 3 and 20 topics, and the address of the documentation when there is one.
- **Fix:** `gh repo edit $REPO --description "…" --homepage "…"`, and `gh api --method PUT repos/$REPO/topics -f "names[]=…"` for the topics.
- **Source:** [Topics of a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/classifying-your-repository-with-topics)

## GH-02 · Features nobody uses are off

- **Level:** nice · **Profile:** core
- **Why:** An empty wiki or project board looks abandoned, and wiki pages change without review.
- **Check:** `gh repo view $REPO --json hasWikiEnabled,hasProjectsEnabled,hasDiscussionsEnabled` is `true` only for what the project uses.
- **Fix:** `gh repo edit $REPO --enable-wiki=false --enable-projects=false`.
- **Source:** [Disabling wikis](https://docs.github.com/en/communities/documenting-your-project-with-wikis/disabling-wikis)

## GH-03 · The merge methods give the history the project wants

- **Level:** should · **Profile:** core
- **Why:** GitHub cannot sign the commits it rewrites in a rebase merge, so with required signatures that button only fails. Branches left after a merge pile up.
- **Check:** `gh api repos/$REPO --jq '{allow_merge_commit, allow_squash_merge, allow_rebase_merge, delete_branch_on_merge, allow_update_branch}'` gives `true, true, false, true, true`.
- **Fix:** `gh api --method PATCH repos/$REPO -F allow_merge_commit=true -F allow_squash_merge=true -F allow_rebase_merge=false -F delete_branch_on_merge=true -F allow_update_branch=true`.
- **Source:** [Signatures of commits](https://docs.github.com/en/authentication/managing-commit-signature-verification/about-commit-signature-verification)

## GH-04 · The default branch is protected

- **Level:** must · **Profile:** core
- **Why:** On a branch without protection one wrong command rewrites the history everybody has, or deletes it, and a change lands that nobody and no check has seen. A ruleset kept as JSON in the repository is also reviewed like code and can be compared with what GitHub applies; a setting clicked in the interface has no history.
- **Check:** GitHub refuses a deletion, a force push and a change without a pull request: `gh api repos/$REPO/rules/branches/<branch> --jq '.[].type'` names `deletion`, `non_fast_forward` and `pull_request`, or the older branch protection does the same (`gh api repos/$REPO/branches/<branch>/protection`, for an admin). That is enough for the profile core. The strict profile asks for the file, and a file that exists is judged in every profile: `.github/rulesets/main.json` targets `~DEFAULT_BRANCH`, is `active`, and has the rules `deletion`, `non_fast_forward`, `pull_request` (with the merge methods of GH-03) and `required_status_checks` (context `CI`, `integration_id: 15368`, `strict_required_status_checks_policy: true`). With the strict profile it adds `required_signatures`. The only bypass is the admin role (`actor_id: 5`, `RepositoryRole`) in `pull_request` mode, so the owner can merge their own pull request but can never push directly. `make rulesets-check` shows no difference.
- **Fix:** On GitHub, Settings → Rules → Rulesets: a branch ruleset for the default branch with "Restrict deletions", "Block force pushes" and "Require a pull request before merging". Better, and asked in strict, as a file: copy `assets/github/rulesets/main.json`, then `make rulesets`: it finds the ruleset by name and updates it (`PUT repos/$REPO/rulesets/<id>`) or creates it (`POST repos/$REPO/rulesets`). A solo project needs no approving review; with several maintainers, require one and the review of code owners.
- **Source:** [About rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets); keeping them as files is a choice of this project

## GH-05 · A ruleset protects the release tags

- **Level:** should (must in strict) · **Profile:** core · **Applies:** the project makes releases
- **Why:** See FLOW-12: a moved tag makes every earlier download unverifiable.
- **Check:** GitHub refuses to move and to delete a release tag: an active ruleset for tags (`gh api repos/$REPO/rulesets`) includes the tags of the releases and has the rules `deletion` and `update`, or the latest release is immutable, which locks its tag. That is enough for the profile core. The strict profile asks for the file, and a file that exists is judged in every profile: `.github/rulesets/release-tags.json` targets tags `refs/tags/v*`, is `active`, has no bypass, and has the rules `deletion`, `non_fast_forward` and `update`. Creating a tag stays allowed.
- **Fix:** On GitHub, Settings → Rules → Rulesets: a tag ruleset for `v*` with "Restrict updates" and "Restrict deletions". Better, and asked in strict, as a file: copy `assets/github/rulesets/release-tags.json`, then `make rulesets`.
- **Source:** [Rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)

## GH-06 · Secret scanning and push protection are on

- **Level:** must · **Profile:** starter
- **Why:** Push protection refuses a push that contains a known kind of secret, before it is public.
- **Check:** `gh api repos/$REPO --jq .security_and_analysis` shows `secret_scanning` and `secret_scanning_push_protection` as `enabled`.
- **Fix:** `gh api --method PATCH repos/$REPO -f "security_and_analysis[secret_scanning][status]=enabled" -f "security_and_analysis[secret_scanning_push_protection][status]=enabled"`.
- **Open:** whether non-provider patterns and validity checks can be turned on for a public repository on a free plan. To check before they become a rule.
- **Source:** [About push protection](https://docs.github.com/en/code-security/concepts/secret-security/push-protection)

## GH-07 · Dependabot alerts and security updates are on

- **Level:** must · **Profile:** starter
- **Why:** Version updates follow a schedule; a security update is opened as soon as an advisory names a dependency.
- **Check:** `gh api repos/$REPO/vulnerability-alerts` answers 204 (404 means off, but only to an admin), and `gh api repos/$REPO/automated-security-fixes --jq .enabled` is `true`.
- **Fix:** `gh api --method PUT repos/$REPO/vulnerability-alerts`, then `gh api --method PUT repos/$REPO/automated-security-fixes`.
- **Source:** [Dependabot security updates](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-security-updates)

## GH-08 · Private vulnerability reporting is on

- **Level:** should (must in strict) · **Profile:** starter · **Applies:** public repositories
- **Why:** `SECURITY.md` links to it (DOC-04); the link must open a form.
- **Check:** `gh api repos/$REPO/private-vulnerability-reporting --jq .enabled` is `true`.
- **Fix:** `gh api --method PUT repos/$REPO/private-vulnerability-reporting`. The notifications of new reports are chosen in the interface of the owner's account: add it to the manual steps.
- **Source:** [Private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository)

## GH-09 · Code scanning analyses the code and the workflows

- **Level:** should · **Profile:** core · **Applies:** public repositories, or private ones with GitHub Code Security
- **Why:** CodeQL finds injection and unsafe data flows that a linter does not follow, and its `actions` language reads the workflows.
- **Check:** `gh api repos/$REPO/code-scanning/default-setup --jq '{state, languages, query_suite}'` shows `configured`, with every language of the project and `actions`.
- **Fix:** `gh api --method PATCH repos/$REPO/code-scanning/default-setup -f state=configured`; with the strict profile add `-f query_suite=extended`. A repository that already uploads its own CodeQL analysis keeps its workflow instead.
- **Source:** [Default setup of code scanning](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/configure-code-scanning/configure-code-scanning)

## GH-10 · The default token of workflows is read-only and cannot approve

- **Level:** must · **Profile:** starter
- **Why:** A workflow that forgets its `permissions` block gets this default; a workflow that may approve pull requests can merge its own changes.
- **Check:** `gh api repos/$REPO/actions/permissions/workflow` shows `default_workflow_permissions: read` and `can_approve_pull_request_reviews: false`.
- **Fix:** `gh api --method PUT repos/$REPO/actions/permissions/workflow -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false`.
- **Source:** [Settings of Actions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)

## GH-11 · GitHub refuses an action that is not pinned

- **Level:** should · **Profile:** core · **Applies:** the repository has workflows
- **Why:** SEC-01 is checked by a hook; this setting makes GitHub itself refuse a workflow that slipped past it.
- **Check:** `gh api repos/$REPO/actions/permissions --jq .sha_pinning_required` is `true`.
- **Fix:** `gh api --method PUT repos/$REPO/actions/permissions -F enabled=true -f allowed_actions=all -F sha_pinning_required=true`. Actions recorded in the lock file (SEC-02) satisfy it without a hash in the workflow; `$/` and reusable workflows called by tag are not refused.
- **Source:** [Settings of Actions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)

## GH-12 · Workflows from outside contributors wait for approval

- **Level:** should · **Profile:** core · **Applies:** public repositories
- **Why:** The default asks for approval only on a contributor's first pull request. Their second one, after a harmless first, runs whatever it contains.
- **Check:** `gh api repos/$REPO/actions/permissions/fork-pr-contributor-approval --jq .approval_policy` is `all_external_contributors`.
- **Fix:** `gh api --method PUT repos/$REPO/actions/permissions/fork-pr-contributor-approval -f approval_policy=all_external_contributors`.
- **Source:** [Settings of Actions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)

## GH-13 · Only the events the workflows use may start them

- **Level:** nice · **Profile:** strict
- **Why:** An Actions policy is enforced by GitHub whatever a workflow file says, so a workflow added later with a dangerous trigger does not run.
- **Check:** `gh api repos/$REPO/actions/policies` lists an `active` policy with a `restrict_action_events` rule whose `allowed_events` are exactly the triggers found in `.github/workflows/`. The list of policies does not show their rules: read each one with `gh api repos/$REPO/actions/policies/ID`.
- **Fix:** Name the events in `EVENTS` of the `Makefile`, then run `make actions-policy`. It creates the policy, or updates it. By hand: Settings → Actions → Policies, or `POST repos/OWNER/REPO/actions/policies` with this body:

  ```json
  {
    "name": "Events of the workflows",
    "enforcement": "active",
    "rules": [
      {"type": "restrict_action_events", "parameters": {"allowed_events": ["pull_request", "push"]}}
    ]
  }
  ```

- **Order:** a workflow whose event is not in the list fails from that moment on, so a new event goes to GitHub before the workflow that uses it is merged. Trying a policy without enforcing it (`evaluate`) needs GitHub Enterprise: on other plans, start each workflow once after the change, and set `enforcement` to `disabled` when one is refused by mistake. Since 2 December 2026, `pull_request_target` is blocked by default in public repositories, with or without a policy.
- **Lock file:** a rule `{"type": "require_lockfile"}` in the same policy refuses a workflow that `actions.lock` does not hold. Add it once every workflow is locked (SEC-02).
- **Source:** [Actions policies](https://docs.github.com/en/actions/concepts/about-actions-policies), [their REST API](https://docs.github.com/en/rest/actions/policies)

## GH-14 · Releases are immutable

- **Level:** should · **Profile:** core · **Applies:** the project makes releases
- **Why:** Once published, the files and the tag of a release cannot be changed or deleted, and GitHub attests the release itself.
- **Check:** `gh api repos/$REPO/immutable-releases --jq .enabled` is `true`, and the release job creates the release as a draft, attaches every file, then publishes it.
- **Fix:** `gh api --method PUT repos/$REPO/immutable-releases`. Warn the user first: it applies to future releases only, and the tag name of an immutable release can never be used again, even after the release is deleted.
- **Source:** [Immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)

## GH-15 · The community profile is complete

- **Level:** should · **Profile:** core · **Applies:** public repositories
- **Why:** GitHub shows the missing files to anyone who wants to contribute.
- **Check:** `gh api repos/$REPO/community/profile --jq .health_percentage` is 100; the `files` object names what is missing.
- **Fix:** Add the files of `docs.md`.
- **Source:** [About community profiles](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/about-community-profiles-for-public-repositories)

## GH-16 · The repository has its own social preview

- **Level:** nice · **Profile:** core · **Applies:** public repositories
- **Why:** A link shared in a chat or a post shows this image; the default is a generated card that looks like every other.
- **Check:** `gh api graphql -f query='query($o:String!,$n:String!){repository(owner:$o,name:$n){usesCustomOpenGraphImage}}' -f o=OWNER -f n=NAME --jq .data.repository.usesCustomOpenGraphImage` is `true`.
- **Fix:** Make an image of 1280×640 pixels, PNG or JPG under 1 MB, in the style of the project, and save it in the repository (`docs/assets/social-preview.png`). There is no API for the upload: tell the user to add it in Settings → General → Social preview.
- **Source:** [Social media preview](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/customizing-your-repositorys-social-media-preview)

## GH-17 · The labels the forms apply exist

- **Level:** nice · **Profile:** core · **Applies:** the issue forms set labels
- **Why:** A form that names a missing label opens the issue without it, and the triage that relies on the label misses it.
- **Check:** Every label in the `labels:` of `.github/ISSUE_TEMPLATE/*.yml` appears in `gh label list --repo $REPO --json name`.
- **Fix:** `gh label create <name> --color <hex> --description "…"`, or remove the label from the form.
- **Source:** [Syntax of issue forms](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms)

## GH-18 · One command applies every setting of this file

- **Level:** should · **Profile:** strict
- **Why:** A setting applied by hand is forgotten in the next repository. A command can be read, reviewed and run again.
- **Check:** `make github-settings` exists, sets every value of GH-01 to GH-13 that applies, can be run twice with the same result, and `CONTRIBUTING.md` lists the same values in its table of security settings.
- **Fix:** Start from the target in `assets/Makefile`. Immutable releases (GH-14) have a target of their own, `make immutable-releases`, run once the release workflow is known to work: a published release can then never be fixed.
- **Source:** a choice of this project

## GH-19 · Every label says what it is for

- **Level:** nice · **Profile:** core
- **Why:** A label without a description leaves each person to guess when to use it. `good first issue` and `help wanted` are where newcomers look first: the page `/contribute` of a repository lists the first, and people search for both.
- **Check:** Every label of `gh label list --repo $REPO --json name,description` has a description, and `good first issue` and `help wanted` exist.
- **Fix:** `gh label edit <name> --description "…"`, and `gh label create "good first issue" --color 7057ff --description "Good for newcomers"` for a missing one. `references/presentation.md` gives a set of labels.
- **Source:** [Encouraging contributions with labels](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/encouraging-helpful-contributions-to-your-project-with-labels)

## GH-20 · The owner gives defaults to every repository

- **Level:** nice · **Profile:** strict · **Applies:** public repositories
- **Why:** The public repository `OWNER/.github` lends its community files, issue forms and `FUNDING.yml` to every repository of the owner that has none of its own, so a new repository is never bare.
- **Check:** `gh api repos/OWNER/.github` answers with a public repository, and its root lists at least one community file (`CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md`, `CODE_OF_CONDUCT.md`) or a `.github` folder.
- **Fix:** Create the public repository `OWNER/.github` with the community files that hold for every project of the owner, from `assets/docs/`, and the issue forms. A repository's own file always wins over the default. For an organisation, `profile/README.md` of that repository is also the front page of the organisation.
- **Source:** [Default community health files](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)

## GH-21 · An outsider keeps only a few pull requests open

- **Level:** nice · **Profile:** core · **Applies:** public repositories
- **Why:** A tool opens twenty pull requests in the time a maintainer needs to read one. A limit lets a newcomer in and keeps the list short enough to be read.
- **Check:** `gh api repos/$REPO/interaction-limits/pulls/creation-cap` answers with `"enabled": true`. A repository where only collaborators open pull requests, or that takes none, passes too.
- **Fix:** `make github-settings` of the template sets three open pull requests, drafts included. The limit holds for people without write access, and a person who needs more goes on the bypass list. By hand:

  ```bash
  gh api --method PATCH repos/$REPO/interaction-limits/pulls/creation-cap \
    -F enabled=true -F max_open_pull_requests=3 -F include_drafts=true
  ```

- **Source:** [Limiting interactions in your repository](https://docs.github.com/en/communities/moderating-comments-and-conversations/limiting-interactions-in-your-repository)
