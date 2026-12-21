---
type: llm
focus: trace
weight: 1
---

CI runs the tests on several Node versions, and its lowest one is the one that `engines.node` in package.json allows, or the answer points out the gap between the two (an end-of-life version, a test runner that no longer supports it) and asks how to close it.
