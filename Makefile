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
# audit: the profile of repo-kanon the repository follows, core or strict
PROFILE ?= strict
# audit: more options, e.g. --github, or --skip GH-13 with the reason in a comment above
AUDIT_ARGS ?=
# validate: the Claude Code command line; CI runs it with npx at a fixed version
CLAUDE ?= claude
# the skill, as a release ships it
SKILL  := skills/repo-kanon
# audit: what is not this repository's own: the templates name files of the projects they
# are copied into, and the evals start from projects that have faults on purpose
AUDIT_EXCLUDE := --exclude '$(SKILL)/assets/*' --exclude 'evals/*/files/*'
# validate: the problems of the JSON report, but the warning on CLAUDE.md. One line: GNU Make 4
# keeps a backslash-newline inside quotes, where jq cannot read it, and Make 3.81 drops it
VALIDATE_JQ := ([.. | objects | (.errors // empty)[]] + [.. | objects | select(.warnings) | (.file // "") as $$file | .warnings[] | select($$file | endswith("/CLAUDE.md") | not)]) as $$problems | ($$problems | length == 0) or ($$problems | debug | false)

.PHONY: help setup lint commits test coverage changelog check package validate links notes \
	release-check update clean audit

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

package: ## Pack the skill as a release ships it, into dist/repo-kanon.zip: the committed files of HEAD
	@mkdir -p dist
	git archive --format=zip --prefix=repo-kanon/ --output=dist/repo-kanon.zip HEAD:$(SKILL)
	@echo "dist/repo-kanon.zip: $$(unzip -Z1 dist/repo-kanon.zip | grep -vc '/$$') files"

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
	@# the version lives in plugin.json; the tests keep SKILL.md and audit.py in step
	@test "$$(jq -r .version .claude-plugin/plugin.json)" = "$(VERSION)" || \
		{ echo "✗ .claude-plugin/plugin.json is not at version $(VERSION)" >&2; exit 1; }
	@echo "✓ .claude-plugin/plugin.json is at version $(VERSION)"

update: ## Update the rev of the pre-commit hooks and the versions of uv.lock, as Dependabot does
	$(UV) run pre-commit autoupdate
	$(UV) lock --upgrade

clean: ## Remove build outputs and caches
	rm -rf dist htmlcov .coverage .pytest_cache .ruff_cache evals/results

audit: ## Check the repository against the rules of repo-kanon, with its own script (GitHub too with AUDIT_ARGS=--github)
	python3 $(SKILL)/scripts/audit.py --profile $(PROFILE) --fail-on must $(AUDIT_EXCLUDE) $(AUDIT_ARGS)
