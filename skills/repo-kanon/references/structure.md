# Repository layout

What lives where in the repository, and which files pin and describe it. Read this file when an audit reaches the layout, or when a project is set up from nothing.

Each rule gives its level (`must`, `should`, `nice`), the smallest profile that holds it (`starter` ⊂ `core` ⊂ `strict`), the reason, a check that can be run, and the fix. `Applies` is given only when a rule does not concern every repository.

## LAY-01 · Each kind of file has one place

- **Level:** should (must in strict) · **Profile:** core
- **Why:** People and tools find things by convention: a linter told to read `src/` never sees code that lives elsewhere.
- **Check:** `git ls-files | cut -d/ -f1 | sort | uniq -c` shows the source under `src/` (or the layout the language prescribes), the tests under `tests/`, the documents under `docs/`, helper scripts under `tools/` or `scripts/`, and only standard files at the root. A Go module keeps the code of its package at the root, and Cargo reads `build.rs` there: that is their layout.
- **Fix:** Move the files with `git mv`, then update the paths in the build configuration, the workflows and the documents.
- **Source:** a choice of this project; see also [Good practices of pytest](https://docs.pytest.org/en/stable/explanation/goodpractices.html)

## LAY-02 · `.gitignore` covers what must never be committed

- **Level:** should (must in strict) · **Profile:** starter
- **Why:** A secret, a virtual environment or a build output that is committed once stays in the history.
- **Check:** `.gitignore` exists and names the files of the operating system, of the editors, of the language, and the secrets (`.env`, keys, credentials). In `core` the language is enough, and `.env` when the project has such a file or a library that reads one: the rest may live in the global ignore file of each person. Where the root has no manifest, a project in a folder of its own may name the files of its language in a `.gitignore` of its own. `git ls-files -ci --exclude-standard` prints nothing: no tracked file matches a rule.
- **Fix:** Start from `assets/gitignore` and keep only the project block for local additions. Untrack a file that should be ignored with `git rm --cached <path>`.
- **Source:** [Ignoring files](https://docs.github.com/en/get-started/git-basics/ignoring-files), [templates by language](https://github.com/github/gitignore)

## LAY-03 · `.gitattributes` decides line endings and what is binary

- **Level:** should · **Profile:** core
- **Why:** Without it, a checkout on Windows rewrites line endings, shell scripts break, and lock files flood the diff of a pull request.
- **Check:** `.gitattributes` starts from `* text=auto eol=lf`, keeps CRLF for Windows scripts, marks binary formats as `binary` and lock files as `linguist-generated=true`, the one of a project in a folder of its own too: a pattern without a slash, such as `uv.lock`, names the file in every folder. `git ls-files --eol | grep -E 'i/(crlf|mixed)'` prints nothing.
- **Fix:** Start from `assets/gitattributes`, then run `git add --renormalize .` and commit the result on its own.
- **Source:** [Line endings](https://docs.github.com/en/get-started/git-basics/configuring-git-to-handle-line-endings), [Overrides of Linguist](https://github.com/github-linguist/linguist/blob/main/docs/overrides.md)

## LAY-04 · `.editorconfig` gives every editor the same rules

- **Level:** should · **Profile:** core
- **Why:** Encoding, indentation and final newlines are then right before a hook has to repair them.
- **Check:** `.editorconfig` exists at the root with `root = true`, and its line endings agree with `.gitattributes` for the same files.
- **Fix:** Start from `assets/editorconfig`; put the exceptions of the project in its project block, below the general sections.
- **Source:** [EditorConfig](https://editorconfig.org/)

## LAY-05 · The runtime and every dependency are pinned in files

- **Level:** should (must in strict) · **Profile:** starter
- **Why:** A build that resolves versions when it runs gives a different result next month, and installs a compromised release the day it is published.
- **Check:** The version of the runtime is in a file (`.python-version`, `.nvmrc` or `packageManager`), and a lock file with exact versions and hashes is tracked (`uv.lock`, `package-lock.json`, `pnpm-lock.yaml`). The lock file agrees with the manifest (`uv lock --check`, `npm ci --dry-run`). A project in a folder of its own that names a dependency, such as `frontend/` beside the API, has a lock file in that folder; the members of a workspace share the one of the root. Where the root has no manifest, the runtime is asked of each such project: the file is in its folder or at the root.
- **Fix:** Create the lock file with the package manager and commit it. Never edit it by hand.
- **Source:** [Pinned-Dependencies of Scorecard](https://github.com/ossf/scorecard/blob/main/docs/checks.md#pinned-dependencies)

## LAY-06 · No secret, no private data, no large binary is tracked

- **Level:** must · **Profile:** starter
- **Why:** Everything pushed to a public repository is public for ever, and a large file is paid for at every clone.
- **Check:** `gitleaks git --no-banner` reports nothing in the history, and no tracked file is over 10 MB, or 1 MB with the strict profile: `git ls-files -z | xargs -0 ls -l | awk '$5 > 10485760'` prints nothing. Files between the two are named, not refused. Some files are listed, not refused, and a person looks once that they open nothing real: the certificates and `.env` files of a test suite, and a `.env` that sets no value named or written like a secret.
- **Fix:** Revoke a secret at its service first, then remove it. Move a large binary to Git LFS or to the files of a release. The hook `check-added-large-files` of the template refuses a new file over 1 MB before it is in the history for good.
- **Source:** [Removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository), [About large files](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github); GitHub warns from 50 MB and refuses a file over 100 MB; the limits of 1 and 10 MB are a choice of this project

## LAY-07 · Local configuration has a committed example

- **Level:** should · **Profile:** core · **Applies:** the project reads environment variables or private files
- **Why:** A newcomer learns what to configure from the repository, and the real values never enter it.
- **Check:** `.env.example` (or `conf/example/`) is tracked and names every variable the code reads, without those that the system, the shell or CI sets (`PATH`, `TERM`, `NODE_ENV`, `GITHUB_SHA`); `git check-ignore .env` confirms the real file is ignored.
- **Fix:** Write the example with invented values, ignore the real file, and add a test that compares the example with what the settings read.
- **Source:** a choice of this project; see also [Config in the environment](https://12factor.net/config)

## LAY-08 · `docs/ARCHITECTURE.md` describes the design

- **Level:** should · **Profile:** core · **Applies:** the repository holds code
- **Why:** The reasons behind the structure are in nobody's head for long; a newcomer or an agent rebuilds them wrong.
- **Check:** `docs/ARCHITECTURE.md` exists and has these parts: goals and non-goals, how the parts work together, the repository layout as a tree with one line per folder, the quality gates, CI/CD, versioning and releases.
- **Fix:** Write it from `assets/docs/ARCHITECTURE.md`. Describe what exists today, not what is planned.
- **Source:** [ARCHITECTURE.md](https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html)

## LAY-09 · A decision that shapes the project is recorded

- **Level:** should · **Profile:** strict
- **Why:** A dependency, a storage or a protocol is chosen once and questioned for years; the record keeps the context of the choice.
- **Check:** `docs/adr/` holds one file per decision, named `NNNN-title.md`, numbered from 0001 without a gap, each with a status, a date, the context, the decision and its consequences. `docs/adr/README.md` lists every record under its title and status.
- **Fix:** Start with `0001-record-architecture-decisions.md`. Write a record in the pull request that makes the decision.
- **Source:** [Documenting architecture decisions](https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions), [Architectural decision records](https://adr.github.io/)

## LAY-10 · The layers of the code are checked by a test

- **Level:** nice · **Profile:** strict · **Applies:** the code is split into layers
- **Why:** An import that points the wrong way runs all the same; only a test notices that the domain now depends on a database driver.
- **Check:** A test reads the imports of every module and fails when a module imports a layer outside its own.
- **Fix:** Add the test from the stack reference and name the layers in `docs/ARCHITECTURE.md`.
- **Source:** a choice of this project; see also [the layers of Import Linter](https://import-linter.readthedocs.io/en/stable/contract_types/layers/)

## LAY-11 · Third-party folders are named the same way everywhere

- **Level:** should · **Profile:** strict
- **Why:** Vendored code that the formatter rewrites or the link checker reads produces noise and breaks updates.
- **Check:** `.editorconfig`, `.gitattributes`, the `exclude` of `.pre-commit-config.yaml`, the `ignores` of `.markdownlint-cli2.yaml` and the `exclude_path` of `.lychee.toml` list the same folders (`vendor/`, `third_party/`, `.claude/skills/`).
- **Fix:** Edit the five files together; say so in a comment of each.
- **Source:** a choice of this project

## LAY-12 · An agent finds the rules of the repository in `AGENTS.md`

- **Level:** should · **Profile:** core
- **Why:** A coding agent reads this file before it works. Without it, the agent follows its own habits for commits, branches and checks.
- **Check:** `AGENTS.md` exists at the root, and a `CLAUDE.md` beside it imports it: `@AGENTS.md`, or `@../AGENTS.md` from `.claude/CLAUDE.md`. Claude Code reads `AGENTS.md` by itself since 2.1.277, but only when the repository has no `CLAUDE.md`. It names the command that runs every check, the path of a change (issue, branch, pull request), the commit convention, and what an agent must never do without being asked: merge, release, change a setting of GitHub.
- **Fix:** Write it from `assets/AGENTS.md`, linking to `CONTRIBUTING.md` instead of repeating it.
- **Source:** [AGENTS.md](https://agents.md/), [Memory of Claude Code](https://code.claude.com/docs/en/memory)
