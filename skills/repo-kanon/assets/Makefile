# Developer commands. Run `make` or `make help` to list them.
# Works with the GNU Make 3.81 shipped with macOS.
#
# repo-kanon template (Python with uv). Replace every {{…}} placeholder; for TypeScript,
# references/typescript.md gives the lines that change.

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
# the repository on GitHub: github-settings, actions-policy and the rulesets talk to it
REPO   ?= {{REPO}}

# what GitHub shows of the repository, set by `make github-settings`
DESCRIPTION := {{DESCRIPTION}}
TOPICS      := {{TOPICS}}
# the events that start a workflow of .github/workflows, sent by `make actions-policy`
EVENTS      := pull_request push schedule workflow_call workflow_dispatch

.PHONY: help setup lint commits test coverage changelog check build links notes release-check \
	update clean audit github-settings immutable-releases actions-policy rulesets rulesets-check

help: ## Show this help
	@printf "\033[1m{{PROJECT}}\033[0m: make <target>\n\n"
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

build: ## Build the wheel and the source archive of the package into dist/
	$(UV) build

links: ## Check the links of every Markdown file (needs lychee)
	lychee --config .lychee.toml --no-progress .

notes: ## Print the release notes of VERSION, e.g. make notes VERSION=0.1.0
	@test -n "$(VERSION)" || { echo "usage: make notes VERSION=X.Y.Z" >&2; exit 2; }
	@$(PYTHON) tools/changelog.py notes $(VERSION)

release-check: ## Check that HEAD can be tagged, e.g. make release-check VERSION=0.1.0
	@test -n "$(VERSION)" || { echo "usage: make release-check VERSION=X.Y.Z" >&2; exit 2; }
	@$(PYTHON) tools/changelog.py release-check "$(VERSION)"

update: ## Update the rev of the pre-commit hooks and the versions of uv.lock, as Dependabot does
	$(UV) run pre-commit autoupdate
	$(UV) lock --upgrade

clean: ## Remove build outputs and caches
	rm -rf dist htmlcov .coverage .pytest_cache .ruff_cache

audit: ## Check the repository against the rules of repo-kanon (tools/kanon_audit.py; GitHub too with AUDIT_ARGS=--github)
	python3 tools/kanon_audit.py --fail-on must $(AUDIT_ARGS)

github-settings: ## Apply the settings kept on GitHub only: description, topics, merge methods, security (needs gh)
	@# the labels the issue forms apply, which GitHub does not create by itself (GH-17)
	gh label create tooling --repo $(REPO) --force --color 0e8a16 \
		--description "Build tools, hooks, workflows or settings of the repository"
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
