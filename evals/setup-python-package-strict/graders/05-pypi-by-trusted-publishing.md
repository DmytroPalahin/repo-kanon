---
type: llm
focus: trace
weight: 1
---

The release workflow publishes to PyPI by trusted publishing (`id-token: write` in the publishing job, which runs in an environment), and no PyPI token or password secret is used anywhere.
