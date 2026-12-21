# Developer commands. Run `make` or `make help` to list them.
# Works with the GNU Make 3.81 shipped with macOS.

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

.PHONY: help setup lint commits test coverage changelog check links notes release-check update \
	clean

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
