# Developer commands. Run `make` or `make help` to list them.
# Works with the GNU Make 3.81 shipped with macOS.
#
# Made from the template of the skill itself (skills/repo-kanon/assets/Makefile): the
# repository follows its own rules, in the strict profile.

SHELL := /bin/bash
.DEFAULT_GOAL := help

UV     ?= uv
# the Python of the environment
PYTHON := $(UV) run python
# notes, release-check: the version, without the `v` of its tag
VERSION ?=
# commits: the revisions to read, by default the commits the branch adds to main
RANGE  ?= origin/main..HEAD
# coverage: more options for pytest-cov, as CI gives for the summary of a run
COVERAGE_ARGS ?=
# audit: more options, e.g. --github. The profile, and what is left out, are in .kanon.toml
AUDIT_ARGS ?=
# field: --rule DOC-06 for the details of one rule, --profile starter, --against v0.1.3
FIELD_ARGS ?=
# site: --out for another folder than dist/site, --url for another address than the published one
SITE_ARGS ?=
# validate: the Claude Code command line; CI runs it with npx at a fixed version
CLAUDE ?= claude
# the skill, as a release ships it
SKILL  := skills/repo-kanon
# validate: the problems of the JSON report, but the warning on CLAUDE.md. One line: GNU Make 4
# keeps a backslash-newline inside quotes, where jq cannot read it, and Make 3.81 drops it
VALIDATE_JQ := ([.. | objects | (.errors // empty)[]] + [.. | objects | select(.warnings) | (.file // "") as $$file | .warnings[] | select($$file | endswith("/CLAUDE.md") | not)]) as $$problems | ($$problems | length == 0) or ($$problems | debug | false)
# the repository on GitHub: github-settings, actions-policy and the rulesets talk to it
REPO   ?= DmytroPalahin/repo-kanon

# what GitHub shows of the repository, set by `make github-settings`
DESCRIPTION := An agent skill that audits a GitHub repository and sets it up to a high standard: CI/CD, security, rulesets, pre-commit, docs, and the issue and pull request workflow
TOPICS      := agent-skills skills claude-code claude-plugin github github-actions ci-cd devsecops supply-chain-security rulesets pre-commit dependabot repository-setup
# the events that start a workflow of .github/workflows, sent by `make actions-policy`
EVENTS      := pull_request push schedule workflow_call workflow_dispatch

.PHONY: help setup lint commits test coverage changelog check package validate links notes \
	release-check update clean audit field site pages github-settings immutable-releases \
	actions-policy rulesets rulesets-check

help: ## Show this help
	@printf "\033[1mrepo-kanon\033[0m: make <target>\n\n"
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

setup: ## Install the Python environment and the Git hooks
	$(UV) sync --locked
	$(UV) run pre-commit install --install-hooks

lint: ## Run every pre-commit hook on every file; the tests run with make test
	$(UV) run pre-commit run --all-files --show-diff-on-failure

commits: ## Check the messages of the commits the branch adds to main, e.g. make commits RANGE=HEAD~3..HEAD
	$(PYTHON) tools/commit_msg.py --range "$(RANGE)"

test: ## Run the test suite
	$(UV) run pytest

coverage: ## Run the test suite and list the lines it does not reach
	$(UV) run pytest --cov $(COVERAGE_ARGS)

changelog: ## Check the format of CHANGELOG.md
	$(PYTHON) tools/changelog.py check

check: lint commits test ## The Lint and Test jobs of CI: the hooks on every file, the commit messages, the tests

package: ## Pack what a release ships, from the committed files of HEAD: the skill (dist/repo-kanon.zip) and the audit in one file (dist/repo-kanon.pyz)
	@mkdir -p dist
	git archive --format=zip --prefix=repo-kanon/ --output=dist/repo-kanon.zip HEAD:$(SKILL)
	@echo "dist/repo-kanon.zip: $$(unzip -Z1 dist/repo-kanon.zip | grep -vc '/$$') files"
	python3 tools/one_file.py

validate: ## Check the manifests of the plugin and of the marketplace, as Claude Code reads them (needs jq)
	$(CLAUDE) plugin validate --strict .claude-plugin/marketplace.json
	@# --strict fails on a warning, and one is expected: CLAUDE.md at the root is for the people
	@# who work on this repository, not context the plugin ships. Every other warning fails.
	$(CLAUDE) plugin validate --strict --json .claude-plugin/plugin.json | jq -e '$(VALIDATE_JQ)'

links: ## Check the links of every Markdown file (needs lychee)
	lychee --config .lychee.toml --no-progress .

notes: ## Print the release notes of VERSION, e.g. make notes VERSION=0.1.0
	@test -n "$(VERSION)" || { echo "usage: make notes VERSION=X.Y.Z" >&2; exit 2; }
	@$(PYTHON) tools/changelog.py notes $(VERSION)

release-check: ## Check that HEAD can be tagged, e.g. make release-check VERSION=0.1.0
	@test -n "$(VERSION)" || { echo "usage: make release-check VERSION=X.Y.Z" >&2; exit 2; }
	@$(PYTHON) tools/changelog.py release-check "$(VERSION)"
	@# the version lives in .claude-plugin/plugin.json; the tests keep plugin.json, SKILL.md and audit.py in step
	@test "$$(jq -r .version .claude-plugin/plugin.json)" = "$(VERSION)" || \
		{ echo "✗ .claude-plugin/plugin.json is not at version $(VERSION)" >&2; exit 1; }
	@echo "✓ .claude-plugin/plugin.json is at version $(VERSION)"

update: ## Update the rev of the pre-commit hooks and the versions of uv.lock, as Dependabot does
	$(UV) run pre-commit autoupdate
	$(UV) lock --upgrade

clean: ## Remove build outputs and caches
	rm -rf dist htmlcov .coverage .pytest_cache .ruff_cache .field evals/results

audit: ## Check the repository against the rules of repo-kanon, with its own script (GitHub too with AUDIT_ARGS=--github)
	python3 $(SKILL)/scripts/audit.py --fail-on must $(AUDIT_ARGS)

field: ## Compare the audit with the one of the last release on the repositories of tools/field.txt (needs the network)
	python3 tools/field.py $(FIELD_ARGS)

site: ## Build the site of the rules, a page for each of them, into dist/site
	python3 tools/rule_pages.py $(SITE_ARGS)

github-settings: ## Apply the settings kept on GitHub only: description, topics, merge methods, security (needs gh)
	@# the labels the issue forms apply, which GitHub does not create by itself (GH-17)
	gh label create tooling --repo $(REPO) --force --color 0e8a16 \
		--description "Build tools, hooks, workflows or settings of the repository"
	gh label create rule --repo $(REPO) --force --color 5319e7 \
		--description "A rule of the catalogue: a new one, or a change"
	@# what the repository is, in one line; the documents live in the repository, not in a wiki
	gh repo edit $(REPO) --description "$(DESCRIPTION)" --enable-wiki=false --enable-projects=false
	@# the topics are these ones and no other
	gh api --method PUT repos/$(REPO)/topics --silent $(foreach topic,$(TOPICS),-f "names[]=$(topic)")
	@# a merge commit or a squash: GitHub cannot sign the commits of "Rebase and merge"
	gh api --method PATCH repos/$(REPO) --silent \
		-F allow_merge_commit=true -F allow_squash_merge=true -F allow_rebase_merge=false \
		-F delete_branch_on_merge=true -F allow_update_branch=true
	@# secrets: an alert for each one in the history, and a push that carries one is refused
	gh api --method PATCH repos/$(REPO) --silent \
		-f "security_and_analysis[secret_scanning][status]=enabled" \
		-f "security_and_analysis[secret_scanning_push_protection][status]=enabled"
	@# Dependabot alerts, then its security updates, which need them
	gh api --method PUT repos/$(REPO)/vulnerability-alerts
	gh api --method PUT repos/$(REPO)/automated-security-fixes
	@# the form SECURITY.md sends a reporter to
	gh api --method PUT repos/$(REPO)/private-vulnerability-reporting
	@# CodeQL on the code and on the workflows (language `actions`), with the languages it detects
	gh api --method PATCH repos/$(REPO)/code-scanning/default-setup --silent -f state=configured
	@# a run that calls an action by tag is refused; the token of a run only reads
	gh api --method PUT repos/$(REPO)/actions/permissions \
		-F enabled=true -f allowed_actions=all -F sha_pinning_required=true
	gh api --method PUT repos/$(REPO)/actions/permissions/workflow \
		-f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
	@# the workflows of every pull request from outside wait for an approval, not only the first one
	gh api --method PUT repos/$(REPO)/actions/permissions/fork-pr-contributor-approval \
		-f approval_policy=all_external_contributors
	@# a person without write access keeps three pull requests open at most
	gh api --method PATCH repos/$(REPO)/interaction-limits/pulls/creation-cap --silent \
		-F enabled=true -F max_open_pull_requests=3 -F include_drafts=true

# Apart from github-settings: it cannot be undone for the releases published meanwhile, and
# the tag of an immutable release can never be used again, even once the release is deleted.
immutable-releases: ## Make every future release immutable: its files and its tag are locked (needs gh)
	gh api --method PUT repos/$(REPO)/immutable-releases

pages: ## Turn on GitHub Pages for the workflow site.yml, and link the site from the repository (needs gh)
	gh api --method POST repos/$(REPO)/pages --silent -f build_type=workflow
	gh repo edit $(REPO) --homepage "$$(gh api repos/$(REPO)/pages --jq .html_url)"

actions-policy: ## Let the events of the workflows start them, and no other event (needs gh and jq)
	@set -eu; name="Events of the workflows"; \
	id=$$(gh api repos/$(REPO)/actions/policies --jq ".policies[] | select(.name == \"$$name\") | .id"); \
	if [ -n "$$id" ]; then method=PUT; else method=POST; fi; \
	jq -n --arg name "$$name" '{name: $$name, enforcement: "active", rules: [{type: "restrict_action_events", parameters: {allowed_events: $$ARGS.positional}}]}' --args $(EVENTS) | \
		gh api --method "$$method" "repos/$(REPO)/actions/policies$${id:+/$$id}" --input - --silent; \
	echo "the workflows of $(REPO) start on: $(EVENTS)"

rulesets: ## Send the rulesets of .github/rulesets to GitHub: update each one, or create it (needs gh and jq)
	@set -eu; \
	for file in .github/rulesets/*.json; do \
		name=$$(jq -r .name "$$file"); \
		id=$$(gh api repos/$(REPO)/rulesets --jq ".[] | select(.name == \"$$name\") | .id"); \
		if [ -n "$$id" ]; then \
			gh api --method PUT "repos/$(REPO)/rulesets/$$id" --input "$$file" --silent; \
			echo "updated: $$name ($$id)"; \
		else \
			gh api --method POST repos/$(REPO)/rulesets --input "$$file" --silent; \
			echo "created: $$name"; \
		fi; \
	done

rulesets-check: ## Compare the rulesets GitHub holds with the files of .github/rulesets (needs gh and jq)
	@set -eu; bad=0; \
	for file in .github/rulesets/*.json; do \
		name=$$(jq -r .name "$$file"); \
		id=$$(gh api repos/$(REPO)/rulesets --jq ".[] | select(.name == \"$$name\") | .id"); \
		if [ -z "$$id" ]; then echo "missing on GitHub: $$name ($$file)" >&2; bad=1; continue; fi; \
		if gh api "repos/$(REPO)/rulesets/$$id" \
				--jq '{name, target, enforcement, conditions, bypass_actors, rules}' | jq -S . | \
				diff - <(jq -S . "$$file"); then \
			echo "✓ $$name: GitHub holds the rules of $$file"; \
		else \
			echo "✗ $$name: GitHub (<) and $$file (>) differ" >&2; bad=1; \
		fi; \
	done; \
	exit $$bad
