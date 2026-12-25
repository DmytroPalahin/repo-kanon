# Python stack

How the rules apply to a Python project managed with uv: the tools, the configuration files, and the lines of the templates that need the project's own values. The templates in `assets/` are written for this stack; read this file before copying them into a Python repository.

## Contents

- [Tools](#tools)
- [pyproject.toml](#pyprojecttoml)
- [Hooks](#hooks)
- [Makefile and CI](#makefile-and-ci)
- [Tests](#tests)
- [Tools of the repository](#tools-of-the-repository)
- [Publishing to PyPI](#publishing-to-pypi)

## Tools

| Need | Tool | Rule |
| --- | --- | --- |
| Python and packages, lock file | uv (`uv.lock`, `.python-version`) | LAY-05, CI-08 |
| Format and lint | Ruff | QA-12, QA-14 |
| Types | ty | QA-12 |
| Tests and coverage | pytest 9 with pytest-cov | TST-01, TST-02 |
| Hooks | pre-commit, run through uv | QA-05 |

Add the development tools to the `dev` group, so that the hooks, the editor and CI use the versions of `uv.lock`:

```bash
uv add --dev ruff ty pytest pytest-cov pre-commit
```

## pyproject.toml

Start from `assets/python/pyproject.toml` (the maintainer's own template). Adapt the project block: `name`, `description`, `requires-python`, `[project.scripts]`, and `version = "0.0.0"` until the first release (FLOW-10). Keep its tool sections as they are:

- **Never add to the `ignore` list of Ruff, and avoid `# noqa`.** Fix the code instead. When a rule really cannot be met, name it in a `per-file-ignores` entry with a comment, and say so in the pull request (QA-14).
- `target-version` of Ruff and `requires-python` name the same version; the classifiers `Programming Language :: Python :: 3.X` list every minor version CI tests (TST-03).
- `[tool.pytest]` (pytest 9 reads it natively) keeps `strict = true`, `filterwarnings = ["error"]` and `--import-mode=importlib` (TST-07).
- `[tool.coverage.run]` keeps `branch = true` (TST-02).

An existing project keeps its own `pyproject.toml`: add only what a rule needs, and show the diff to the user.

The code reads its version from the installed metadata, never from a second copy (FLOW-10):

```python
from importlib.metadata import version

__version__ = version("{{PACKAGE}}")
```

## Hooks

`assets/pre-commit-config.yaml` is the maintainer's template, written for this stack. Its last block holds two local hooks commented out; uncomment the commit message hook and point it at the tool of the repository:

```yaml
  - repo: local
    hooks:
      - id: commit-msg
        name: commit message (Conventional Commits)
        entry: uv run --quiet python tools/commit_msg.py
        language: unsupported
        stages: [commit-msg]
      - id: changelog
        name: CHANGELOG.md (Keep a Changelog)
        entry: uv run --quiet python tools/changelog.py check
        language: unsupported
        files: ^CHANGELOG\.md$
        pass_filenames: false
```

The hooks of Ruff, ty and pytest are `repo: local` with `uv run`, so they take their versions from `uv.lock` (QA-12); pytest runs at `pre-push` (QA-13). The `uv-lock` hook refuses a `pyproject.toml` whose lock file was not updated.

## Makefile and CI

`assets/Makefile` and `assets/github/workflows/ci.yml` are written for this stack. Replace:

| Placeholder | Value |
| --- | --- |
| `{{COMMAND}}` in `ci.yml` | the command of `[project.scripts]`; for a library, use the `import` line of the comment above it |
| matrix `python` in `ci.yml` | every minor version from `requires-python` up to the newest stable Python, as the classifiers say |
| `{{DESCRIPTION}}`, `{{TOPICS}}`, `{{REPO}}`, `{{PROJECT}}` in the `Makefile` | the values of the repository |

The Test job needs a service (a database) only when the tests do; pin its image by digest (CI-14).

## Tests

- Tests live in `tests/`, import the package by its name, and never reach the network (TST-05). A test that needs a service gets a container in CI and is skipped locally with the command that starts it.
- A layer test (LAY-10, strict) reads the imports with `ast` and fails when a module imports a layer outside its own:

  ```python
  import ast
  from pathlib import Path

  import pytest

  PACKAGE = Path("src/{{MODULE}}")
  # each layer may import the ones listed, and itself
  ALLOWED = {"domain": set(), "ports": {"domain"}, "adapters": {"domain", "ports"}}


  @pytest.mark.parametrize("path", sorted(PACKAGE.rglob("*.py")), ids=str)
  def test_imports_point_inward(path: Path) -> None:
      layer = path.relative_to(PACKAGE).parts[0]
      if layer not in ALLOWED:
          return
      for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
          if isinstance(node, ast.ImportFrom) and node.module:
              parts = node.module.split(".")
              if parts[0] == "{{MODULE}}" and len(parts) > 1 and parts[1] in ALLOWED:
                  assert parts[1] in ALLOWED[layer] | {layer}, f"{path}: {node.module}"
  ```

- The configuration of the repository is checked by `tools/kanon_audit.py` (TST-08 to TST-11), not by tests copied into each project: see the next section.

## Tools of the repository

Copy these files into `tools/` unchanged; they need nothing but Python 3.9 or newer, and they pass the Ruff and ty settings of the template:

| File | Command | Rules |
| --- | --- | --- |
| `assets/tools/commit_msg.py` | `make commits`, the `commit-msg` hook | FLOW-04, FLOW-05 |
| `assets/tools/changelog.py` | `make changelog`, `make notes`, `make release-check` | DOC-06, FLOW-10, FLOW-11 |
| `scripts/audit.py`, copied as `tools/kanon_audit.py`, and `scripts/kanon_reader.py`, which it imports | `make audit`, in the Lint job | TST-08 to TST-11, and the rest that files can show |

They are the same in every repository: improve them in repo-kanon, where they are tested, and copy them again, rather than changing one copy (TST-12).

## Publishing to PyPI

A job of `release.yml`, after the release job, with no stored token (SEC-06, SEC-07):

```yaml
  pypi:
    name: Publish to PyPI
    needs: release
    runs-on: ubuntu-latest
    timeout-minutes: 10
    environment:
      name: pypi
      url: https://pypi.org/p/{{PACKAGE}}
    permissions:
      contents: read # download the files of the release
      id-token: write # trusted publishing: a short-lived token for this workflow only
    steps:
      # the files the release job built and attested, not a second build
      - name: Download the files of the release
        env:
          GH_TOKEN: ${{ github.token }}
          TAG: ${{ github.ref_name }}
        run: gh release download "$TAG" --repo "$GITHUB_REPOSITORY" --dir dist --pattern "*.whl" --pattern "*.tar.gz"
      - name: Upload to PyPI, with attestations
        uses: pypa/gh-action-pypi-publish@v1
```

Run `scripts/pin_actions.py` again after adding the job. Before its first run, register the trusted publisher on PyPI (owner, repository, `release.yml`, environment `pypi`) and on GitHub limit the environment to tags `v*` (SEC-07) and name a reviewer (SEC-14): manual steps for the user.
