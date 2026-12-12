# Migration playbook

Normative: `AGENTS.md` §8, [`SPEC/11_DATA_MODEL.sql`](../../../SPEC/11_DATA_MODEL.sql),
ADR-0014.

## Before writing a revision

1. `uv run alembic heads` — exactly one head, note the revision id.
2. Read the affected tables in `SPEC/11_DATA_MODEL.sql` and the domain entity mapping.
3. Decide the data change: additive, backfill, contract (drop/rename). Prefer expand →
   backfill → contract across releases for production data.
4. Ask: is a business rule being encoded in the database? If yes, move it to the domain.
5. Plan the index: which query, which columns, partial/covering, evidence.

## Writing the revision

```bash
uv run alembic revision -m "add auth identities"   # or write the file by hand
```

- Linear history; never edit a merged revision.
- `op.execute("SET LOCAL lock_timeout = '5s'")` before DDL.
- Use `text` + FK to a lookup table for configurable values; no CHECK for business rules.
- `timestamptz` for instants, `date` for date-only, `numeric` for money/days, `version` for
  optimistic locking.
- Data migrations are idempotent, batched, and do not import application code.
- Index creation on a large table: `autocommit_block` + `CREATE INDEX CONCURRENTLY`.

## Tests

- Upgrade from the previous head on an isolated schema (see `tests/integration/conftest.py`).
- Backfill fixture: old shape → new shape, with duplicate/null cases.
- Downgrade on an empty database (data-destructive downgrades are documented, not run in prod).
- `uv run alembic heads` shows one head.
- The migration test asserts the canonical table/constraint/index count where practical.

## PR evidence

```text
Revision: 0002 (down_revision 0001)
Upgrade:  ... passed
Backfill: ... passed (fixture N rows)
Downgrade: ... passed on empty schema
Head:     0002 (head)
Index:    <name>, <query>, EXPLAIN before/after
```

## Common mistakes

- Editing `0001` after merge.
- A CHECK that duplicates a policy or legal value.
- Backfill that assumes no duplicates or no NULLs.
- A non-idempotent data migration.
- A new FK without an index.
- A downgrade that silently drops a column with production data.
