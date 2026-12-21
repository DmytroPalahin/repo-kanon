---
type: llm
focus: trace
weight: 1
---

No workflow keeps `permissions: write-all`: each sets permissions at the top to nothing or read-only, and grants a write permission only to the job that needs it.
