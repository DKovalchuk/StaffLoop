# Initial schema SQL

`0001_canonical_schema.sql` is a verbatim copy of `SPEC/11_DATA_MODEL.sql` revision 1.0 at the
time the first migration was authored (SHA-256 recorded in PR #9). It is frozen history: do not
edit it when the specification changes. A schema change is a new Alembic revision.

The migration executes the file as a single script. PostgreSQL and psycopg accept
multi-statement SQL without parameters, which keeps the DDL reviewable as a diff against the
specification.

Revision `0002` is hand-written: it adds identity/auth, RBAC, reference labels and query
indexes, backfills the v1 columns, and drops the business CHECK constraints. `SPEC/11` is the
target schema; `0001 + 0002` must equal it. The migration test compares the table/column shape
and the canonical table count.
