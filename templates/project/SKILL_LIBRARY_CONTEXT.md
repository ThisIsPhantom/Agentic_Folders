# Template: Skill Library project context

## Template variables

- `<SYNC_ROOT>`: synchronized control-plane root.

## Deployable body

# Skill Library Context

Stable project ID: `skill-library`

## Scope and routing

Route Skill research, revision, review, activation, retirement, and rollback to
`project:skill-library`, the one synchronized non-code system project at
`<SYNC_ROOT>/projects/skill-library`. Individual Skills are never Registry
projects and introduce no project relation type.

Loading a validated active Skill supplements the selected task and does not
change the current primary project. A reusable-workflow suggestion does not
authorize research or silently switch scope; persistent Draft work requires an
explicit Skill Library task.

## Canonical layout

Store each Skill at `skills/<skill-id>/skill.json` with immutable revision
directories at `skills/<skill-id>/revisions/<revision-id>/`. Each revision has
`SKILL.md` and `references/sources.md`; include reviewed native resources only
when needed. Individual revision bytes never change after reference by metadata.

## Lifecycle and invocation

- Draft creation is isolated and does not activate or install the revision.
- Activation is review-gated activation bound to the exact revision digest,
  invocation mode, Script flag, sources, tests, and current active pointer.
- `automatic` Skills may participate in one unique Policy-permitted implicit
  match; `explicit-only` Skills require an exact explicit request.
- Draft, retired, invalid, or digest-mismatched Skills never load or install.
- Script Task Authorization remains separate even for reviewed Scripts.
- Managed local copies are generated machine-local data; unmanaged Skills are
  never overwritten, moved, or deleted.

Use `docs/skill-library.md` for the canonical long-form lifecycle. Workspace
Policy does not itself approve activation or Script execution.
