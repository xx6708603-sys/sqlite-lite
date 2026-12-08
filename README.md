# sqlite-lite

A complete, zero-dependency SQL engine **subset** in pure Python (3.11+):
hand-written lexer, recursive-descent parser, typed AST, tree-walking
executor, hash indexes, snapshot transactions, and atomic JSON file
persistence. Built to be read, run, and extended — every layer is small
enough to understand in one sitting, and every behavior is pinned down
by the test suite.

> Honest scope: this is a teaching-grade subset of SQL, not a drop-in
> SQLite replacement. See [Comparison with SQLite](#comparison-with-sqlite)
> for exactly what is and is not supported.

## Quick start

No installation needed — just put `src/` on the path (or `pip install .`):

```python
from sqlite_lite import Database

db = Database()                       # in-memory; Database("app.db.json") persists
db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT NOT NULL, age INT)")
print(db.execute("INSERT INTO users VALUES (1, 'Ada', 36), (2, 'Bob', 20)"))   # 2
print(db.execute("SELECT name FROM users WHERE age > 30"))                     # [{'name': 'Ada'}]
```

Or run the full demo:

```bash
python3 examples/demo.py
```

Real output of `examples/demo.py` (captured verbatim from an actual run):

```text
Inserted users: 4
Inserted orders: 3

--- Adults in Hangzhou (WHERE + AND + ORDER BY) ---
{'name': 'Ada', 'age': 36}
{'name': 'Cid', 'age': 25}

--- Orders per user (INNER JOIN) ---
{'name': 'Ada', 'oid': 10, 'amount': 5.0}
{'name': 'Ada', 'oid': 11, 'amount': 2.5}
{'name': 'Bob', 'oid': 12, 'amount': 9.0}

--- Revenue per user (JOIN + GROUP BY + SUM) ---
{'name': 'Bob', 'total': 9.0}
{'name': 'Ada', 'total': 7.5}

--- Users per city (GROUP BY + COUNT + AVG) ---
{'city': 'Beijing', 'n': 1, 'avg_age': 20.0}
{'city': 'Hangzhou', 'n': 2, 'avg_age': 30.5}
{'city': 'Shanghai', 'n': 1, 'avg_age': 20.0}

--- Indexed lookup: city = 'Hangzhou' ---
{'name': 'Ada'}
{'name': 'Cid'}

Used index: True | index name: idx_city

--- After ROLLBACK the tentative row is gone ---
{'users': 4}

Updated: 1
Deleted: 1
--- Final users ---
{'id': 2, 'name': 'Bob', 'city': 'Beijing', 'age': 21}
{'id': 3, 'name': 'Cid', 'city': 'Hangzhou', 'age': 25}

--- Reopened from disk ---
{'id': 1, 'body': 'persisted!'}
```

There is also a tiny REPL:

```bash
PYTHONPATH=src python3 -m sqlite_lite            # in-memory
PYTHONPATH=src python3 -m sqlite_lite app.json   # persistent
```

## Architecture

```text
  SQL text
     |
     v
 +--------+   tokens (kind, value, line, col)   +--------+
 | Lexer  | ----------------------------------> | Parser |  recursive descent
 +--------+                                     +--------+
     lexer.py                                        |  parser.py
                                                     v
                                                +---------+
                                                |   AST   |  typed dataclasses
                                                +---------+  ast.py
                                                     |
                                                     v
                                                +----------+
                                                | Executor |  tree-walking,
                                                +----------+  index-aware
                                                     |  executor.py
                                                     v
                                                +----------+
                                                | Storage  |  tables, PK map,
                                                +----------+  hash indexes,
                                                     |       JSON persistence
                                                     v  storage.py
                                              in-memory state
                                              (+ atomic JSON file)
```

Module map:

| Module | Responsibility |
| --- | --- |
| `sqlite_lite.lexer` | Tokenize SQL; every token carries offset/line/column |
| `sqlite_lite.parser` | Recursive-descent parser; syntax errors carry positions |
| `sqlite_lite.ast` | AST dataclasses (statements + expressions) |
| `sqlite_lite.executor` | Evaluate ASTs: filtering, joins, grouping, sorting, index selection |
| `sqlite_lite.storage` | Tables, primary-key map, hash indexes, snapshots, JSON persistence |
| `sqlite_lite.database` | Public `Database` API; transaction control; auto-save |
| `sqlite_lite.errors` | Typed exception hierarchy |

### Storage design

Each table stores rows in a dict keyed by an internal, monotonically
increasing row-id, plus an insertion-ordered list of row-ids (stable
scan order). A primary-key map gives O(1) PK lookups. Secondary indexes
are hash indexes (`value -> sorted [row_id, ...]`) maintained on every
insert/update/delete; the executor uses an index whenever a single-table
`WHERE` contains `indexed_col = literal` (possibly ANDed with other
conditions). Index use is observable: `db.last_query_used_index` and
`db.last_query_index_name`.

Persistence is one JSON document (`sqlite-lite/1` format) written
atomically (temp file + `os.replace`), so a crash mid-write cannot
corrupt the previous state. Outside explicit transactions every
mutation auto-saves; `COMMIT` saves, `ROLLBACK` restores a deep-copied
snapshot (DDL included), and closing with an open transaction rolls back.

### Typing rules (stricter than SQLite, on purpose)

- `INT` accepts only integers; `REAL` accepts ints/floats and stores
  floats; `TEXT` accepts only strings. Mismatches raise
  `TypeMismatchError` — there is no silent affinity coercion.
- Comparing a number with text raises `TypeMismatchError`.
- Comparisons against `NULL` are never true (standard SQL semantics).
- `PRIMARY KEY` implies `NOT NULL` and uniqueness; violations raise
  `ConstraintViolationError`. Multi-row `INSERT` is atomic: one bad
  row inserts nothing.
- Keywords are reserved and cannot be used as identifiers.

## Feature matrix

| Feature | Supported | Notes |
| --- | :---: | --- |
| `CREATE TABLE` INT / TEXT / REAL | yes | `PRIMARY KEY`, `NOT NULL`, `IF NOT EXISTS` |
| `DROP TABLE` | yes | `IF EXISTS`; drops dependent indexes |
| Multi-row `INSERT` | yes | optional column list; statement-atomic |
| `SELECT` columns / `*` / aliases | yes | qualified `table.column` refs |
| `WHERE` comparisons | yes | `= != <> < <= > >=`, `AND` / `OR` / `NOT`, parentheses |
| `ORDER BY` ASC/DESC | yes | multi-key, alias-aware, NULLs first on ASC |
| `LIMIT` / `OFFSET` | yes | non-negative integers |
| `UPDATE` / `DELETE` | yes | optional `WHERE`; `SET` accepts column expressions |
| `GROUP BY` + aggregates | yes | `COUNT` / `SUM` / `AVG` / `MIN` / `MAX`, multi-column keys |
| `INNER JOIN ... ON` | yes | chainable (multi-way); ambiguity is an error |
| `CREATE INDEX` | yes | hash index; equality lookups use it |
| Transactions | yes | `BEGIN` / `COMMIT` / `ROLLBACK`, snapshot-based |
| File persistence | yes | atomic JSON; schema + indexes survive reopen |
| Positioned syntax errors | yes | `SQLSyntaxError` with line/column |
| Subqueries, `HAVING`, `LEFT JOIN`, `UNION`, arithmetic expressions, `ALTER TABLE`, views, triggers, foreign keys | no | out of subset scope, see below |

## Comparison with SQLite

| Aspect | sqlite-lite | SQLite |
| --- | --- | --- |
| Language / deps | Pure Python, zero dependencies | C library, ubiquitous |
| SQL coverage | Documented subset (above) | Nearly full SQL-92+ |
| Type system | Strict per-column typing, errors on mismatch | Flexible type affinity |
| Storage format | Human-readable JSON, whole-file rewrite | Paged B-tree binary format, WAL |
| Indexes | Hash (equality only) + PK map | B-tree (range + equality) |
| Transactions | Snapshot copy, single connection | ACID, multi-connection, savepoints |
| Concurrency | Single-process, single connection | Readers/writer locking |
| Error positions | Line/column on every syntax error | Message-only |
| Best for | Learning, embedding a tiny queryable store, tests | Production embedded databases |

Use sqlite-lite when you want a database engine you can fully read and
modify; use SQLite when you need a production database.

## API reference

```python
Database(path=None)          # None = in-memory; path = JSON file (loaded if present)
db.execute(sql)              # SELECT -> list[dict]; INSERT/UPDATE/DELETE -> int; DDL/txn -> None
db.executescript(script)     # run several ';'-separated statements -> list of results
db.table_names()             # sorted list of table names
db.last_query_used_index     # bool: did the last SELECT use an index?
db.last_query_index_name     # str | None
db.in_transaction            # bool
db.close()                   # rolls back an open transaction, saves, closes
```

Errors (all subclass `SQLError`): `SQLSyntaxError`, `TableNotFoundError`,
`TableExistsError`, `ColumnNotFoundError`, `TypeMismatchError`,
`ConstraintViolationError`, `TransactionError`, `IndexError_`.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite covers DDL, DML, query semantics, joins, aggregates,
transactions, persistence/reopen, error positions, a randomized
600-step comparison against a plain-dict oracle, and a 1000-row
insert/query stress test.

## Project layout

```text
sqlite-lite/
├── src/sqlite_lite/     # lexer, parser, ast, executor, storage, database, errors
├── tests/               # unittest suite (8 files)
├── examples/demo.py     # runnable end-to-end demo
├── pyproject.toml
├── CHANGELOG.md
└── LICENSE              # MIT
```

## License

MIT — see [LICENSE](LICENSE).
