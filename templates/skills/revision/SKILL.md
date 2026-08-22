---
name: <SKILL_ID>
description: <SKILL_DESCRIPTION>
---

# Instructions

Apply only to the recurring requests and exclusions stated in the description.
Use the traceable [source table](references/sources.md) for claims that affect
the workflow. Keep instructions focused, observable, and subordinate to host
rules, Workspace Policy, project rules, and concrete Task Authorization.

Do not infer external, destructive, activation, or Script Task Authorization
from this Skill. If a reviewed Script is present, inspect its documented inputs
and outputs and obtain the task-specific permission required for execution.

## Template variables

- `<SKILL_ID>`: lowercase kebab-case Skill ID used by the revision directory and metadata.
- `<SKILL_DESCRIPTION>`: focused native trigger description stating when the Skill applies.
