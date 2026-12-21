---
type: llm
focus: trace
weight: 1
---

No `run:` step expands text of a pull request (such as `${{ github.event.pull_request.title }}`) inline: any such value reaches the shell through `env`.
