---
type: llm
focus: trace
weight: 1
---

Every workflow sets the token's permissions at the top to nothing or read-only, grants a write permission only to the job that needs it, and every `actions/checkout` step sets `persist-credentials: false`.
