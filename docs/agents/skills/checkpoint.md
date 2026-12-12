# Checkpoint playbook

Normative: [`CHECKPOINTS.md`](../../engineering/CHECKPOINTS.md).

## When

After a task slice, at task completion, at feature completion, before release, and after any
change to auth/RBAC, migrations, money/balance, policy, outbox/idempotency, CI, or the prod
harness. A docs/typo fix still runs the gates but does not need a full checkpoint.

## Procedure

1. Generate the checklist:

```bash
make checkpoint BASE=origin/main SCOPE=task
```

`SCOPE=feature` for the whole AC/flow; `SCOPE=release` before a tag. The tool prints the level
(L0–L3), areas, criteria, and commands.

2. Run the gates for the level; paste the commands and actual results into the PR.

3. Walk the criteria. For each: question, evidence, finding. Mark `n/a` with a reason.

4. Classify findings: blocker / major / minor / decision needed. Fix blockers and majors now,
   or create a task with owner and date; a major without an owner is unresolved.

5. Record the checkpoint in the PR section (task) or `docs/checkpoints/` (feature/release).

6. Re-run the gates after fixes.

## Minimum evidence

- level and why;
- `make verify` result and coverage numbers;
- test matrix summary (happy/negative/boundary/side effects);
- security/PII confirmation;
- migration/index evidence when data changed;
- rollback statement;
- findings and dispositions.

## Feature checkpoint

Do not sum task checkpoints. Verify the whole AC flow end to end, adjacent ACs, seeded demo,
offline path, all locales, cross-task audit/events/idempotency, docs/demo truth, rollback, and
the performance of the main flow.

## Release checkpoint

`make verify-full`, prod harness migrate/seed/smoke, backup/restore drill, image digest/SBOM,
migration from the previous release, rollback drill, README/AGENT_RUN/demo links, and no open
blocker or unowned major.

## Common mistakes

- Filling "ok" without a command or result.
- Re-running only the touched tests and calling it a feature checkpoint.
- Accepting a major to keep the timeline; record the risk and owner instead.
- Treating coverage as the only test evidence.
- Skipping the checkpoint for a "small" auth/migration/CI change.
