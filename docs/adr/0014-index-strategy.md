# ADR-0014: Query-driven index policy

- **Status:** Accepted (owner approved 2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** project lead
- **Related:** `docs/architecture/DATA_MODEL_REVIEW.md` §6; `SPEC/11_DATA_MODEL.sql`

## Context

The first schema has a reasonable but ad-hoc set of indexes: some foreign keys are unindexed,
some indexes duplicate a prefix, and new hot paths (inbox, team calendar, unread notifications,
dispatcher) are not covered. The project is a demo now, but the data model is meant to survive
product growth. Uncontrolled index growth slows writes and increases migration time.

## Decision

1. Index the query, not the column. Every new index names the API route, worker, or report it
   serves in the migration comment.
2. Foreign-key columns get an index unless they are the leading column of an existing composite
   index.
3. Use partial indexes for hot subsets: pending requests, unread notifications, active
   employees, active delegations, due outbox rows, open offboarding cases.
4. Use composite indexes with equality columns first and range/sort columns last.
5. Use covering indexes (`INCLUDE`) only after `EXPLAIN (ANALYZE, BUFFERS)` on seeded data; the
   PR includes the plan and index size before/after.
6. Do not index low-cardinality columns alone; do not add speculative indexes.
7. Prefer replacing a redundant index over adding another one. Drop unused indexes after 30
   days of `pg_stat_user_indexes` evidence.
8. Large-table index builds use `CREATE INDEX CONCURRENTLY` outside a transaction (Alembic
   `autocommit_block`); the demo migration may build normally.
9. Index naming: `ix_<table>_<columns>` / `uq_<table>_<columns>`; constraints keep the same
   pattern.
10. `pg_stat_statements` is enabled in the production-like harness (T13) for query evidence.

## Consequences

- The initial index set grows by roughly 25–30 targeted indexes and loses a few redundant ones.
- Write amplification stays bounded; migrations stay reviewable.
- Performance claims require evidence, not intuition.
- The policy applies to every later table, including admin and identity tables.

## Alternatives considered

- **Index every FK and every filter column:** rejected; write cost and bloat without evidence.
- **No new indexes until production:** rejected; the demo seed is large enough to expose N+1 and
  sequential scans, and adding indexes later is more expensive.
- **BRIN/partitioning now:** rejected; volumes do not justify it; revisit above ~10M audit rows.
