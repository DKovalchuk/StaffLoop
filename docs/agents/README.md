# Agent playbooks

Status: operational guidance for agents. It does **not** override `AGENTS.md`, `SPEC/`, or
`docs/engineering/*`; if it conflicts, the normative document wins.

A playbook is a short, repeatable procedure with commands and a checklist. Load the one that
matches the task before implementation.

## Start here

| Document | Use when |
|---|---|
| [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md) | a new agent needs the project map: what exists, how it is wired, where to look and what not to confuse with a real workflow |
| [`TASK_PROMPT.md`](TASK_PROMPT.md) | a human wants a copy-ready prompt that gives an agent a task and points it to the map above |

`PROJECT_CONTEXT.md` is orientation, not a normative document. `AGENTS.md` and `SPEC/` remain
the contract.

## Playbooks

| Playbook | Use when |
|---|---|
| [`skills/tdd.md`](skills/tdd.md) | any behaviour change, test-first work, coverage questions |
| [`skills/ddd.md`](skills/ddd.md) | aggregate, use case, port, mapper, repository work |
| [`skills/migrations.md`](skills/migrations.md) | schema change, Alembic revision, backfill |
| [`skills/security-auth.md`](skills/security-auth.md) | authentication, authorization, sessions, PII |
| [`skills/i18n.md`](skills/i18n.md) | user-facing strings, labels, plurals, DOCX locales |
| [`skills/review.md`](skills/review.md) | self-review before opening a PR, reviewer pass |
| [`skills/checkpoint.md`](skills/checkpoint.md) | scaled post-step verification and analysis (L0–L3) |

Rules for using a playbook:

1. Read the matching AC and feature first; the playbook cannot replace them.
2. Run the commands it lists; do not claim a result you did not observe.
3. Record the evidence in the PR: command, result, coverage, matrix cells.
4. If the playbook is wrong or incomplete, patch it in the same PR as the change that revealed
   the gap.
