"""AST node definitions for sqlite-lite (dataclasses)."""
from __future__ import annotations

from dataclasses import dataclass, field


# ---- expressions ----
@dataclass
class Literal:
    value: object  # int | float | str | None


@dataclass
class ColumnRef:
    column: str
    table: str | None = None


@dataclass
class Star:
    table: str | None = None


@dataclass
class BinaryOp:
    op: str  # =, !=, <, <=, >, >=, AND, OR
    left: object
    right: object


@dataclass
class UnaryOp:
    op: str  # NOT, -
    operand: object


@dataclass
class AggregateCall:
    func: str  # COUNT/SUM/AVG/MIN/MAX
    arg: object  # ColumnRef or Star (COUNT(*))


@dataclass
class SelectItem:
    expr: object
    alias: str | None = None


@dataclass
class OrderKey:
    expr: object
    descending: bool = False


@dataclass
class JoinClause:
    table: str
    on: object  # BinaryOp condition


# ---- statements ----
@dataclass
class ColumnDef:
    name: str
    type_name: str  # INT / TEXT / REAL
    primary_key: bool = False
    not_null: bool = False


@dataclass
class CreateTable:
    name: str
    columns: list[ColumnDef]
    if_not_exists: bool = False


@dataclass
class DropTable:
    name: str
    if_exists: bool = False


@dataclass
class CreateIndex:
    name: str
    table: str
    column: str


@dataclass
class Insert:
    table: str
    columns: list[str] | None
    rows: list[list[object]]  # each row: list of Literal values


@dataclass
class Select:
    items: list[SelectItem]
    table: str
    joins: list[JoinClause] = field(default_factory=list)
    where: object | None = None
    group_by: list[ColumnRef] = field(default_factory=list)
    order_by: list[OrderKey] = field(default_factory=list)
    limit: int | None = None
    offset: int = 0


@dataclass
class Update:
    table: str
    assignments: list[tuple[str, object]]  # (column, expr)
    where: object | None = None


@dataclass
class Delete:
    table: str
    where: object | None = None


@dataclass
class Begin:
    pass


@dataclass
class Commit:
    pass


@dataclass
class Rollback:
    pass
