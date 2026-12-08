"""Public Database API tying lexer -> parser -> executor -> storage."""
from __future__ import annotations

from . import ast as A
from .errors import TransactionError
from .executor import Executor
from .parser import parse
from .storage import Storage


class Database:
    """A sqlite-lite database.

    Args:
        path: JSON file path for persistence, or None for in-memory only.
              If the file exists it is loaded; mutations are saved
              automatically outside explicit transactions.

    Example:
        >>> db = Database()
        >>> db.execute("CREATE TABLE t (id INT PRIMARY KEY, name TEXT)")
        >>> db.execute("INSERT INTO t VALUES (1, 'ada')")
        1
        >>> db.execute("SELECT name FROM t WHERE id = 1")
        [{'name': 'ada'}]
    """

    def __init__(self, path: str | None = None):
        self.storage = Storage(path)
        self.executor = Executor(self.storage)
        self._in_transaction = False
        self._snapshot = None
        self._closed = False

    # -- introspection helpers (used by tests / curious users) --
    @property
    def last_query_used_index(self) -> bool:
        return self.executor.last_query_used_index

    @property
    def last_query_index_name(self) -> str | None:
        return self.executor.last_query_index_name

    @property
    def in_transaction(self) -> bool:
        return self._in_transaction

    def table_names(self) -> list[str]:
        return sorted(t.name for t in self.storage.tables.values())

    # -- execution --
    def execute(self, sql: str):
        """Execute one SQL statement.

        Returns list[dict] for SELECT, int row-count for INSERT/UPDATE/DELETE,
        and None for DDL / transaction control.
        """
        if self._closed:
            raise TransactionError("Database is closed")
        stmt = parse(sql)
        if isinstance(stmt, A.Begin):
            if self._in_transaction:
                raise TransactionError("BEGIN inside an active transaction")
            self._snapshot = self.storage.snapshot()
            self._in_transaction = True
            return None
        if isinstance(stmt, A.Commit):
            if not self._in_transaction:
                raise TransactionError("COMMIT with no active transaction")
            self._in_transaction = False
            self._snapshot = None
            self.storage.save()
            return None
        if isinstance(stmt, A.Rollback):
            if not self._in_transaction:
                raise TransactionError("ROLLBACK with no active transaction")
            self.storage.restore(self._snapshot)
            self._in_transaction = False
            self._snapshot = None
            return None
        result = self.executor.execute(stmt)
        if not self._in_transaction:
            self.storage.save()
        return result

    def executescript(self, script: str) -> list:
        """Execute several ';'-separated statements; returns each result."""
        results = []
        for chunk in _split_script(script):
            results.append(self.execute(chunk))
        return results

    def close(self) -> None:
        if not self._closed:
            if self._in_transaction:
                # Closing with an open transaction rolls it back (documented behavior).
                self.storage.restore(self._snapshot)
                self._in_transaction = False
                self._snapshot = None
            self.storage.save()
            self._closed = True

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def _split_script(script: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    in_string = False
    i = 0
    while i < len(script):
        ch = script[i]
        if in_string:
            buf.append(ch)
            if ch == "'":
                if i + 1 < len(script) and script[i + 1] == "'":
                    buf.append(script[i + 1])
                    i += 1
                else:
                    in_string = False
        elif ch == "'":
            in_string = True
            buf.append(ch)
        elif ch == ";":
            text = "".join(buf).strip()
            if text:
                parts.append(text)
            buf = []
        else:
            buf.append(ch)
        i += 1
    text = "".join(buf).strip()
    if text:
        parts.append(text)
    return parts
