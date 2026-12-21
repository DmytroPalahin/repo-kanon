<!-- repo-kanon template (rule LAY-08). Describe what exists today, not what is planned:
a plan goes in an issue or a decision record. Delete the comments once each part is written. -->

# 🧱 Architecture

<!-- One paragraph: what {{PROJECT}} is, for whom, and the shape of the solution. -->

## 🎯 Goals and non-goals

### Goals

<!-- What the design must achieve, one line each. -->

### Non-goals

<!-- What it deliberately does not do, so that nobody builds it by accident. -->

## 🔄 How it works

<!-- The parts and how they talk to each other. Replace the diagram with the parts of the
project. It stays outside this comment: its arrows would end the comment early. -->

```mermaid
flowchart LR
  input[Input] --> core[Core] --> output[Output]
```

## 📁 Repository layout

```text
.
├── src/{{MODULE}}/       the package
├── tests/                its tests
├── tools/                what a contributor and CI run on the repository
├── docs/                 this file and the decision records
└── .github/              workflows, rulesets, forms, Dependabot
```

## 🚦 Quality gates

| Gate | Runs | Stops |
| --- | --- | --- |
| Hooks | before a commit and a push | a badly formed file, a secret, a lint or type error, a failing test |
| CI | on every pull request and on `main` | a merge, until every job passed |
| Release | on a version tag | a publication, until CI passed on the tagged commit |

## 🚀 CI/CD

<!-- The workflows, what triggers each one, and what it may write. -->

## 🔖 Versioning and releases

<!-- What major, minor and patch mean for this project, and where the version is written. -->

## 🧭 Design decisions

The decisions that shaped the project are recorded in [docs/adr/](adr/README.md).
