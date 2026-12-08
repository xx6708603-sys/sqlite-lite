# Changelog

All notable changes to sqlite-lite are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versions follow [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-08

### Added
- Hand-written lexer with position-carrying tokens (line/column) and
  `--` line comments, `''` string escapes, negative number literals.
- Recursive-descent parser producing a typed AST (`sqlite_lite.ast`).
- DDL: `CREATE TABLE` (INT/TEXT/REAL, PRIMARY KEY, NOT NULL,
  IF NOT EXISTS), `DROP TABLE` (IF EXISTS), `CREATE INDEX`.
- DML: multi-row `INSERT` (atomic per statement), `UPDATE`, `DELETE`.
- Queries: column selection, `*`, aliases, qualified `table.column`
  references, `WHERE` with `= != <> < <= > >=`, `AND`/`OR`/`NOT` and
  parentheses, `ORDER BY` ASC/DESC (multi-key, alias-aware),
  `LIMIT`/`OFFSET`.
- `GROUP BY` with `COUNT`/`SUM`/`AVG`/`MIN`/`MAX`; non-grouped columns
  are rejected with a clear error.
- `INNER JOIN ... ON` (chainable for multi-way joins), ambiguity
  detection for unqualified columns.
- Hash indexes used for equality lookups (`col = literal`), including
  the primary-key map; index use is observable via
  `Database.last_query_used_index` / `last_query_index_name`.
- Transactions: `BEGIN` / `COMMIT` / `ROLLBACK` via storage snapshots
  (DDL included); closing with an open transaction rolls back.
- JSON file persistence with atomic writes (temp file + rename);
  schema, constraints and indexes survive reopen.
- Typed errors: `SQLSyntaxError` (with line/column), `TableNotFoundError`,
  `ColumnNotFoundError`, `TypeMismatchError`, `ConstraintViolationError`,
  `TransactionError`, `IndexError_`.
- Strict typing: INT columns reject floats/text, REAL coerces ints,
  number-vs-text comparisons raise instead of silently coercing.
- `Database.executescript`, context-manager support, and a tiny REPL
  (`python -m sqlite_lite [dbfile]`).
- Test suite: DDL, DML, query, join, aggregate, transaction,
  persistence, error-position, randomized dict-model and 1000-row
  stress tests (unittest, zero dependencies).
