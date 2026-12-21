<!-- repo-kanon template (rules DOC-01 and DOC-15). Replace every {{…}} placeholder, keep the order of the
sections, and delete what the project does not have. Run the quick start in a fresh clone
before the first commit. -->

# {{PROJECT}}

[![CI](https://github.com/{{REPO}}/actions/workflows/ci.yml/badge.svg)](https://github.com/{{REPO}}/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/{{REPO}}/badge)](https://scorecard.dev/viewer/?uri=github.com/{{REPO}})
[![License](https://img.shields.io/github/license/{{REPO}})](LICENSE)

{{DESCRIPTION}}

<!-- A picture before the first section (DOC-15): the social preview, a screenshot, or a
recording of a terminal. Its alt text says what it shows. -->
![{{PROJECT}}](docs/assets/social-preview.png)

## 📖 Contents

- [Why](#-why)
- [Quick start](#-quick-start)
- [Configuration](#-configuration)
- [Documents](#-documents)
- [License](#-license)

## 🎯 Why

<!-- The problem, for whom, and what this project does differently. Three to six sentences. -->

## ⚡ Quick start

```bash
git clone https://github.com/{{REPO}}.git
cd {{REPO_NAME}}
make setup        # the environment and the Git hooks
make check        # the hooks on every file, the commit messages, the tests
```

<!-- Then the first useful command, and what it prints. -->

## 🔐 Configuration

<!-- Each setting: its name, what it does, its default. Secrets come from the environment or
from an ignored file; `.env.example` lists them with invented values. -->

## 📚 Documents

| Document | What it holds |
| --- | --- |
| [CONTRIBUTING.md](CONTRIBUTING.md) | The setup of a machine, the commands, the path of a change, the release |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the project is built, and why |
| [docs/adr/](docs/adr/README.md) | The decisions that shaped it |
| [SECURITY.md](SECURITY.md) | How to report a weakness, and how to verify a release |
| [SUPPORT.md](SUPPORT.md) | Where to ask a question |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |

## 📜 License

[{{LICENSE}}](LICENSE) © {{YEAR}} {{OWNER}}
