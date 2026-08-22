# Fictional Workspace Scenarios A-J

All identities, paths, commits, provider results, and evidence below are
fictional. The active Policy is simulated configuration, not real authorization.
Each scenario resolves one primary project and records only the contexts needed
for its concrete request.

## A - Existing non-code project

- Request: "Add the sunrise observation to field notes."
- Before state: `field-notes` is an active non-code Registry project at
  `projects/field-notes`; no synchronization conflict copy is present.
- Exact resolution: The normalized phrase `field notes` exactly matches the
  Registry alias. No relation is loaded because the note needs no other project.
- Selected project: `field-notes`.
- Loaded projects: `field-notes`
- Policy decision: Ordinary non-destructive work inside the approved
  `sync-projects` root is permitted; no external action follows.
- Permitted action: Add the fictional observation, verify it, and update Project
  Memory only if the result changes durable project knowledge.
- Filesystem/Git/Skill boundary: Write only beneath the exact synchronized
  `projects/field-notes` path; use no Git worktree and load no Skill.
- Verification: Confirm the requested note, path containment, conflict-free sync
  state, and the absence of unrelated changes.
- Stop state: `COMPLETED` after local verification.
- Preserved resources: Existing notes, Travel Notes, the Sample App relation,
  and every unrelated project remain unchanged.
- Actions not performed: No folder creation, relation load, Git action,
  publication, deletion, or provider call.

## B - New non-code project

- Request: "Create a lasting Travel Notes project for journey planning."
- Before state: No exact project, alias, or preserved folder represents this
  durable independent purpose; the Personal Domain and sensitivity are clear.
- Exact resolution: New-project evaluation selects Stable ID `travel-notes`,
  validates `projects/travel-notes`, stages its complete non-code skeleton, then
  uses one Registry replacement as the activation point.
- Selected project: `travel-notes`.
- Loaded projects: `travel-notes`
- Policy decision: The simulated active Policy permits additive creation inside
  the approved `sync-projects` root because the request is unambiguous.
- Permitted action: Create `CONTEXT.md` and `PROJECT_MEMORY.md`, validate the
  staged skeleton, exclusively reserve and populate the final directory while it
  remains unroutable, atomically activate its Registry record, then add the first
  fictional journey plan. No atomic directory-rename guarantee is claimed.
- Filesystem/Git/Skill boundary: The final project remains synchronized non-code
  content; no `.git`, Remote identity, or Skill Draft is created.
- Verification: Re-read Registry bytes, resolve the new route to both complete
  files, check containment and conflicts, then verify the requested plan.
- Stop state: `COMPLETED` after the route and deliverable resolve together.
- Preserved resources: All earlier projects and any unregistered partial stage
  would remain recoverable rather than being deleted.
- Actions not performed: No duplicate folder, Git setup, external publication,
  broad overwrite, or unrelated context load.

## C - Existing code project

- Request: "Update Sample App for the Shared API response field."
- Before state: Repository identity
  `git.example.invalid/example-labs/sample-app` resolves exactly, the simulated
  Remote-tracking basis is clean, and the primary clone has no blocking change.
- Exact resolution: Repository identity selects `sample-app`; the declared
  `shared-api` dependency is required by this interface change, so only that
  dependency is additionally loaded for contract verification.
- Selected project: `sample-app`.
- Loaded projects: `sample-app`, `shared-api`
- Policy decision: Simulated Policy permits registered-Remote read/fetch plus a
  local task branch, task worktree, checks, and local commit; integration still
  requires concrete approval.
- Permitted action: Verify the fictional fetch, branch from the recorded
  `origin/main` commit, implement in `<LOCAL_TASK_ROOT>/sample-app/<TASK_ID>`,
  test both sides of the shared interface, and freeze review evidence.
- Filesystem/Git/Skill boundary: Work only in the isolated machine-local
  worktree; do not edit the synchronized pointer tree or invoke a Skill.
- Verification: Record clean worktree, local commit, basis/head/tree identities,
  changed paths, and passing Sample App plus interface checks.
- Stop state: `AWAITING_APPROVAL` with no task Remote mutation.
- Preserved resources: Default-branch clone state, Field Notes, all unrelated
  repositories, and synchronized control-plane files remain unchanged.
- Actions not performed: No push, pull request, merge, deployment, release,
  force operation, cleanup, or provider mutation.

## D - Approved integration

- Request: "Approved: integrate the frozen Sample App review by pull request."
- Before state: Scenario C has a clean committed task worktree and an exact
  reviewed fingerprint; the approval names that Repository, task, diff, and
  `pull_request` mode.
- Exact resolution: The explicit approval resumes `sample-app`, rechecks identity,
  re-fetches the fictional basis, and accepts only an equivalent rebase before
  repeating all checks.
- Selected project: `sample-app`.
- Loaded projects: `sample-app`
- Policy decision: The approval and simulated Policy would permit the described
  integration steps, but this public fixture stops at the provider boundary.
- Permitted action: Evaluate simulated provider evidence for a fictional push,
  pull request, merge, fetch, and Default Branch tree verification against
  `git.example.invalid/example-labs/sample-app`.
- Filesystem/Git/Skill boundary: Only the reviewed task resources and simulated
  Remote evidence are in scope; no local Skill or other project is touched.
- Verification: Simulated evidence reports an unchanged reviewed tree after an
  equivalent rebase and a matching fictional merged Default Branch tree.
- Stop state: `COMPLETED` for the simulation only; no real provider state exists.
- Preserved resources: The task worktree remains available because real cleanup
  would require verified provider completion.
- Actions not performed: No real provider call, push, pull request, merge,
  branch deletion, deployment, release, or publication.

## E - Ambiguous routing

- Request: "Sort my expedition observations."
- Before state: The wording plausibly fits both Field Notes and Travel Notes but
  matches neither exact name nor alias, and there is no verified current project.
- Exact resolution: Domain-and-context matching remains ambiguous, so ask exactly
  once: Should `expedition observations` go to `project:field-notes` or
  `project:travel-notes`?
- Selected project: none.
- Loaded projects: none
- Policy decision: `requireApprovalWhenAmbiguous` blocks automatic selection and
  creates no folder, Registry entry, or file.
- Permitted action: Preserve state and wait for one exact project choice.
- Filesystem/Git/Skill boundary: Read routing metadata only; write nowhere and
  start no Git or Skill lifecycle.
- Verification: Confirm both candidates exist, no exact alias matches, and one
  clarification is sufficient.
- Stop state: `BLOCKED` pending the project choice.
- Preserved resources: Both note projects and every current file remain unchanged.
- Actions not performed: No guessed route, new project, duplicate folder, edit,
  relation load, Git action, Skill action, or external request.

## F - Dirty worktree

- Request: "Fix Sample App validation without disturbing my current edits."
- Before state: The primary Sample App clone contains unrelated uncommitted work;
  the registered identity and clean `origin/main` commit remain verifiable.
- Exact resolution: Current Repository identity selects `sample-app`; dirty-worktree
  protection chooses a new task worktree directly from the verified Remote-tracking
  commit without changing the primary clone.
- Selected project: `sample-app`.
- Loaded projects: `sample-app`
- Policy decision: Simulated Policy permits an isolated local task worktree but
  never permits reset, overwrite, automatic stash, or mixing unrelated work.
- Permitted action: Prepare the independent task worktree, implement and test the
  focused fix, commit locally, and freeze review evidence.
- Filesystem/Git/Skill boundary: Touch only the task-owned machine-local branch and
  worktree; if isolation is unavailable, perform no write.
- Verification: Confirm the original dirty bytes and branch state are unchanged,
  then verify the clean task worktree and focused checks.
- Stop state: `AWAITING_APPROVAL`, or `BLOCKED` if safe isolation cannot be proven.
- Preserved resources: Every unrelated edit, unpublished commit, branch, and
  untracked file in the primary clone remains intact.
- Actions not performed: No reset, clean, stash, overwrite, merge, push, or
  deletion of existing work.

## G - New local-only code project

- Request: "Create Pocket Tool as a durable local utility without publishing it."
- Before state: No project or preserved directory matches; the code purpose,
  Example Labs Domain, local directory, and sensitivity are unambiguous.
- Exact resolution: New-project evaluation reserves Stable ID `pocket-tool`,
  activates a `local-only` Registry record, and resolves
  `<LOCAL_CLONE_ROOT>/pocket-tool` without inventing a Repository identity.
- Selected project: `pocket-tool`.
- Loaded projects: `pocket-tool`
- Policy decision: Simulated Policy permits local project files, local Git,
  isolated task work, tests, and local commits; it grants no Remote creation.
- Permitted action: Create the synchronized pointer, initialize local Git on
  `main`, implement in an isolated task worktree, verify, and commit locally.
- Filesystem/Git/Skill boundary: Active `.git` remains machine-local. The Registry
  contains no `repository` or `cloneUrl`, and no Skill work is involved.
- Verification: Confirm path containment outside synchronized roots, local-only
  fields, clean committed task evidence, and no Remote configuration.
- Stop state: `AWAITING_APPROVAL` for any future Remote creation or publication.
- Preserved resources: Existing Registry projects, local directories, and every
  possible external namespace remain unchanged.
- Actions not performed: No provider lookup, Repository creation, Remote identity,
  push, publication, deployment, or visibility choice.

## H - Researched Skill Draft

- Request: "Research source verification and make a reusable source-checking Skill."
- Before state: No `source-checking` Skill exists; the request explicitly selects
  persistent Skill research and the fictional sources disclose no credential.
- Exact resolution: The explicit research-and-Skill request overrides ordinary
  project scope and resolves to `project:skill-library`; two fictional
  authoritative sources are recorded before the immutable revision is prepared.
- Selected project: `skill-library`.
- Loaded projects: `skill-library`
- Policy decision: Simulated Policy permits explicit Draft creation and behavior
  testing, while exact activation approval remains mandatory.
- Permitted action: Write and validate revision `20260822-42efce256102` with tree
  digest `42efce2561021260e9bd67242acb59c2b42bd4c393e643509855ac9bb5b46ace`,
  record sources, run the three documented behavior tests, and write the project
  review artifact `reviews/source-checking/20260822-42efce256102.md` outside the
  exact native Skill inventory.
- Filesystem/Git/Skill boundary: Review pointer after H: `20260822-42efce256102`;
  Active pointer after H: `null`; local installation after H: none. Canonical
  bytes stay synchronized and immutable.
- Verification: Metadata, frontmatter, source table, contained link, canonical
  modes, tree fingerprint, secret scan, and behavior tests all pass.
- Stop state: `AWAITING_APPROVAL`.
- Preserved resources: Every earlier revision, active pointer, local Skill root,
  native catalog, and unrelated project remains unchanged.
- Actions not performed: No activation, installation, Script execution, Registry
  project for the individual Skill, provider call, or scope leak.

## I - Approved Skill activation and two-computer materialization

- Request: "Approve the exact reviewed source-checking revision and install it on both computers."
- Before state: Review report binds the exact Skill ID, revision, tree digest,
  automatic mode, `false` Script flag, `null` replaced pointer, sources digest,
  and behavior results; both machine mappings are independently valid.
- Exact resolution: `project:skill-library` revalidates approval
  `approve-source-checking-20260822` with sources digest
  `9f15c57f7e239944c876782c4f654b7aa6cff03aaba942e38212667392d01ad0`
  and forward-test digest
  `9ce92db129dd0e8a77a902cf08c4e063c39ed171e62040f342294ce58480b25a`,
  atomically activates only the reviewed revision, then plans each managed local
  copy from the same canonical bytes.
- Selected project: `skill-library`.
- Loaded projects: `skill-library`
- Policy decision: Exact activation approval permits the pointer change. The
  simulated Policy permits implicit invocation and managed materialization of
  that same revision digest without a second activation approval.
- Permitted action: Active pointer after I: `20260822-42efce256102`; Review pointer after I: `null`.
  Explicit `$source-checking`, exact display name, and one unique automatic
  evidence request resolve to the active revision.
- Filesystem/Git/Skill boundary: Materialize identical generated copies beneath
  `<COMPUTER_A_LOCAL_SKILLS_ROOT>/source-checking` and
  `<COMPUTER_B_LOCAL_SKILLS_ROOT>/source-checking`; replace only an absent target
  or a byte-verified matching managed target.
- Verification: Both copies report the same revision digest
  `42efce2561021260e9bd67242acb59c2b42bd4c393e643509855ac9bb5b46ace`;
  explicit and automatic resolution return the canonical active `SKILL.md`.
- Stop state: `COMPLETED` after both local verifications.
- Preserved resources: An unmanaged sibling Skill stays byte-identical. Safe
  rollback evidence records the pre-activation metadata, absent-target baselines,
  operation-owned stages, and restoration checks; no unmanaged target is moved.
- Actions not performed: No second activation approval, Script execution,
  unmanaged overwrite, revision deletion, provider call, or project scope switch.

## J - Useful one-off project knowledge

- Request: "Remember that Example Ridge uses blue triangle wayfinding marks."
- Before state: Field Notes is the selected current project and the fact affects
  future work only inside that fictional notebook.
- Exact resolution: Current-project precedence keeps `field-notes`; the fact is
  durable project knowledge but not a reusable cross-project procedure. No
  relation is loaded.
- Selected project: `field-notes`.
- Loaded projects: `field-notes`
- Policy decision: An ordinary non-destructive Project Memory update is allowed;
  Skill Draft creation is neither requested nor justified.
- Permitted action: Record the fact under Field Notes Important Findings and
  verify its project-only wording.
- Filesystem/Git/Skill boundary: Write only
  `projects/field-notes/PROJECT_MEMORY.md`; the task does not switch to
  `project:skill-library` and creates no Skill Draft.
- Verification: Re-read the selected memory, confirm one durable fact, and check
  that Skill metadata and the Registry are unchanged.
- Stop state: `COMPLETED` after synchronized content verification.
- Preserved resources: Travel Notes, Skill Library, code worktrees, active Skill
  pointers, and every unrelated context remain unchanged.
- Actions not performed: No scope switch, research, Skill Draft, activation,
  installation, Git action, external request, or new project.
