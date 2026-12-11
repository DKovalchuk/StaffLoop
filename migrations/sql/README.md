# Initial schema SQL

`0001_canonical_schema.sql` is a verbatim copy of `SPEC/11_DATA_MODEL.sql` at the time the
first migration was authored (SHA-256 recorded in the PR). It is frozen history: do not edit
it when the specification changes. A schema change is a new Alembic revision.

The migration executes the file as a single script. PostgreSQL and psycopg accept
multi-statement SQL without parameters, which keeps the DDL reviewable as a diff against the
specification.
