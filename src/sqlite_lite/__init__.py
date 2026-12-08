"""sqlite-lite: a zero-dependency SQL engine subset in pure Python.

Public API:
    from sqlite_lite import Database
    db = Database("app.db.json")   # or Database() for in-memory
    db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT NOT NULL)")
    db.execute("INSERT INTO users VALUES (1, 'Ada')")
    rows = db.execute("SELECT * FROM users WHERE id = 1")
"""
from .database import Database
from .errors import (
    ColumnNotFoundError,
    ConstraintViolationError,
    IndexError_,
    SQLError,
    SQLSyntaxError,
    TableExistsError,
    TableNotFoundError,
    TransactionError,
    TypeMismatchError,
)

__version__ = "1.0.0"

__all__ = [
    "Database",
    "SQLError",
    "SQLSyntaxError",
    "TableNotFoundError",
    "TableExistsError",
    "ColumnNotFoundError",
    "TypeMismatchError",
    "ConstraintViolationError",
    "TransactionError",
    "IndexError_",
    "__version__",
]
