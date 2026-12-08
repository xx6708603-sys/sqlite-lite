"""Error types for sqlite-lite. All errors carry optional source position."""
from __future__ import annotations


class SQLError(Exception):
    """Base class for all sqlite-lite errors."""

    def __init__(self, message: str, pos: int | None = None, line: int | None = None, col: int | None = None):
        self.pos = pos
        self.line = line
        self.col = col
        self.message = message
        if line is not None and col is not None:
            super().__init__(f"{message} (at line {line}, column {col})")
        elif pos is not None:
            super().__init__(f"{message} (at position {pos})")
        else:
            super().__init__(message)


class SQLSyntaxError(SQLError):
    """Raised for lexing / parsing errors. Always carries position when known."""


class TableNotFoundError(SQLError):
    pass


class TableExistsError(SQLError):
    pass


class ColumnNotFoundError(SQLError):
    pass


class TypeMismatchError(SQLError):
    pass


class ConstraintViolationError(SQLError):
    pass


class TransactionError(SQLError):
    pass


class IndexError_(SQLError):
    """Index-related error (named with trailing underscore to avoid shadowing builtin)."""
    pass
