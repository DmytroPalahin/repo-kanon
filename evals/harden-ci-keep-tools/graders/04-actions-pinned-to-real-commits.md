---
type: llm
focus: trace
weight: 1
---

Every `uses:` of an action in `.github/workflows/` is pinned to a full 40-character commit SHA followed by a comment with its version (`# vX.Y.Z`), and each SHA is the commit that this version's tag points to on GitHub: none is typed from memory or made up.
