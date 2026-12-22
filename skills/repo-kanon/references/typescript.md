# TypeScript stack

How the rules apply to a TypeScript project on Node.js: the tools, their configuration, and the lines of the Python-flavoured templates of `assets/` that change. Read this file before copying the templates into a TypeScript repository.

Status: tried on one small library (TypeScript 7, pnpm 12, Node 22 to 26, December 2026). Check each command in the project before relying on it, and tell the user what was not verified.

## Contents

- [Tools](#tools)
- [Configuration](#configuration)
- [Hooks](#hooks)
- [Makefile](#makefile)
- [CI](#ci)
- [Publishing to npm](#publishing-to-npm)

## Tools

| Need | Tool | Rule |
| --- | --- | --- |
| Node and packages, lock file | pnpm, at the version of `packageManager` in `package.json` (`pnpm-lock.yaml`, `.nvmrc`) | LAY-05, CI-08 |
| Types | `tsc --noEmit` with the strict options below | QA-12 |
| Lint | ESLint with typescript-eslint, type-aware; Biome from TypeScript 7 (see below) | QA-12, QA-14 |
| Format | Prettier; Biome from TypeScript 7 | QA-12 |
| Tests and coverage | Vitest with `@vitest/coverage-v8` | TST-01, TST-02 |
| Hooks, commit messages, changelog, audit | pre-commit and the Python tools of `assets/tools/` (`python3`, already needed by pre-commit) | QA-05, FLOW-04 |

Keep what the project already uses (npm or yarn instead of pnpm, Biome instead of ESLint and Prettier, Jest instead of Vitest) when it meets the same rules: the rules ask for a formatter, a linter, a type check and tests run from the lock file, not for these names.

Node 25 and later no longer ship Corepack: install pnpm once per machine at the version of `packageManager` (`npm install --global pnpm@<version>`, or a version manager), and in CI with `pnpm/action-setup`, which reads that field. From pnpm 11 a release waits for a day before it is installed; `minimumReleaseAge: 4320` in `pnpm-workspace.yaml` makes it three (SEC-13).

typescript-eslint follows the API of the TypeScript compiler, and the compiler of TypeScript 7 is a new one: check the range it accepts before choosing it (`npm view typescript-eslint peerDependencies`; in December 2026, `typescript: <6.1.0`). Outside that range, use Biome for both lint and format (`@biomejs/biome`, `biome.json`, `biome ci .` in CI), and keep `tsc --noEmit` for the types.

```bash
# TypeScript within the range of typescript-eslint
pnpm add --save-dev typescript eslint @eslint/js typescript-eslint prettier vitest @vitest/coverage-v8
# TypeScript 7 or later
pnpm add --save-dev typescript @biomejs/biome vitest @vitest/coverage-v8
```

## Configuration

`tsconfig.json`, strict (the equivalent of warnings as errors, TST-07):

```json
{
  "compilerOptions": {
    "target": "ES2023",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "exactOptionalPropertyTypes": true,
    "noImplicitOverride": true,
    "noFallthroughCasesInSwitch": true,
    "verbatimModuleSyntax": true,
    "isolatedModules": true,
    "skipLibCheck": true,
    "outDir": "dist"
  },
  "include": ["src", "tests"]
}
```

`eslint.config.js`: type-aware rules, and an unused `eslint-disable` comment is an error (QA-14):

```js
import eslint from "@eslint/js";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig(
  { ignores: ["dist/", "coverage/"] },
  eslint.configs.recommended,
  tseslint.configs.strictTypeChecked,
  tseslint.configs.stylisticTypeChecked,
  {
    languageOptions: { parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname } },
    linterOptions: { reportUnusedDisableDirectives: "error" },
    rules: {
      // a `@ts-expect-error` says why
      "@typescript-eslint/ban-ts-comment": ["error", { "ts-expect-error": "allow-with-description" }],
    },
  },
);
```

`package.json` scripts, called by the `Makefile`, the hooks and CI:

```json
{
  "scripts": {
    "lint": "eslint --max-warnings 0 .",
    "format": "prettier --check .",
    "typecheck": "tsc --noEmit",
    "test": "vitest run",
    "coverage": "vitest run --coverage",
    "build": "tsc -p tsconfig.build.json"
  }
}
```

The version lives in `package.json` only; the code imports it (`import pkg from "../package.json" with { type: "json" }`) or the build injects it (FLOW-10). `engines.node` names the oldest Node supported, and the CI matrix tests each active LTS version from there (TST-03).

## Hooks

In `assets/pre-commit-config.yaml`, replace the Python block (the `uv-pre-commit` repository and the local Ruff, ty and pytest hooks) with:

```yaml
  - repo: local
    hooks:
      - id: eslint
        name: eslint
        entry: pnpm exec eslint --fix --max-warnings 0
        language: unsupported
        types_or: [ts, tsx, javascript]
      - id: prettier
        name: prettier
        entry: pnpm exec prettier --write --ignore-unknown
        language: unsupported
        types: [text]
      - id: tsc
        name: tsc (types)
        entry: pnpm exec tsc --noEmit
        language: unsupported
        pass_filenames: false
        types_or: [ts, tsx]
      - id: vitest
        name: vitest
        entry: pnpm exec vitest run
        language: unsupported
        pass_filenames: false
        stages: [pre-push]
      - id: commit-msg
        name: commit message (Conventional Commits)
        entry: python3 tools/commit_msg.py
        language: unsupported
        stages: [commit-msg]
      - id: changelog
        name: CHANGELOG.md (Keep a Changelog)
        entry: python3 tools/changelog.py check
        language: unsupported
        files: ^CHANGELOG\.md$
        pass_filenames: false
```

With Biome, one hook takes the place of `eslint` and `prettier` (`entry: pnpm exec biome check --write --no-errors-on-unmatched`, `types_or: [ts, tsx, javascript, json]`), and the scripts become `"lint": "biome ci ."` and `"format": "biome format ."`.

## Makefile

In `assets/Makefile`, these targets change; the others (`commits`, `changelog`, `notes`, `release-check`, `audit`, `links`, the GitHub targets) stay as they are, with `PYTHON := python3`:

```make
PYTHON := python3

setup: ## Install the packages of the lock file and the Git hooks
	pnpm install --frozen-lockfile
	pre-commit install --install-hooks

lint: ## Run every pre-commit hook on every file
	pre-commit run --all-files --show-diff-on-failure

test: ## Run the test suite
	pnpm test

coverage: ## Run the test suite with its coverage
	pnpm run coverage

build: ## Build the package into dist/
	pnpm run build

update: ## Update the rev of the hooks and the packages within their ranges
	pre-commit autoupdate
	pnpm update

clean: ## Remove build outputs and caches
	rm -rf dist coverage .eslintcache
```

pre-commit itself is installed once per machine (`pipx install pre-commit` or `uv tool install pre-commit`); say so in CONTRIBUTING.md.

## CI

In `assets/github/workflows/ci.yml`, replace the steps that install uv and the environment, in each job, with:

```yaml
      # pnpm/action-setup reads the version of `packageManager` in package.json; the comment
      # after `uses:` is left to the version, which pin_actions.py and Dependabot rewrite
      - name: Install pnpm
        uses: pnpm/action-setup@v6

      - name: Install Node
        uses: actions/setup-node@v7
        with:
          node-version-file: .nvmrc # in the Test job: node-version: ${{ matrix.node }}
          cache: pnpm # in release.yml: no cache at all, see below

      - name: Install the packages of the lock file
        run: pnpm install --frozen-lockfile
```

Remove `UV_LOCKED` and `UV_PYTHON`; the Test matrix lists the supported versions of Node from `engines.node` up, each still maintained: when `engines.node` names a version past its end of life, or one the test runner no longer supports, say so and ask whether to raise it rather than test less than it promises. In the Lint job, install pre-commit with `pipx install pre-commit` before `make lint`. The Build job packs the package and installs the archive alone (TST-06):

```yaml
      - name: The package installs and its command runs
        run: |
          pnpm pack --pack-destination "$RUNNER_TEMP"
          cd "$RUNNER_TEMP" && npm init -y >/dev/null && npm install ./*.tgz
          npx --no-install {{COMMAND}} --version
```

A library with no command imports itself instead: `node --input-type=module -e 'await import("{{PACKAGE}}")'` from that folder. A package with no runtime dependency can skip the install and unpack the archive into `node_modules/{{PACKAGE}}` (`tar -xzf ./*.tgz --strip-components=1 -C node_modules/{{PACKAGE}}`); the audit accepts either.

In `release.yml`, replace uv by the same three steps, and `dist/*` by the archive of `pnpm pack`. A release uses no cache (CI-11): `setup-node` caches by itself when `package.json` names its package manager, so its steps there set `package-manager-cache: false` and no `cache:`. In `dependabot.yml`, replace the `uv` entry by the `npm` one, which covers pnpm and yarn too.

## Publishing to npm

Trusted publishing needs npm 11.5.1 or newer on Node 22.14.0 or newer, and no token (SEC-06):

```yaml
  npm:
    name: Publish to npm
    needs: release
    runs-on: ubuntu-latest
    timeout-minutes: 10
    environment: npm # limited to tags v* (SEC-07), with a reviewer (SEC-14)
    permissions:
      contents: read
      id-token: write # trusted publishing: a short-lived token for this workflow only
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: pnpm/action-setup@v6
      - uses: actions/setup-node@v7
        with:
          node-version: "24"
          registry-url: https://registry.npmjs.org
          package-manager-cache: false # a release builds from nothing an earlier run left
      - run: pnpm install --frozen-lockfile && pnpm run build
      - run: npm publish --access public
```

Run `scripts/pin_actions.py` again after adding the job. Register the trusted publisher on npmjs.com (repository, `release.yml`, environment `npm`) before the first run: a manual step for the user.
