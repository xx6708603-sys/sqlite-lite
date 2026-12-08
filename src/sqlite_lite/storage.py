"""Storage layer: in-memory tables + JSON file persistence.

Design:
- Each table keeps rows in a dict keyed by an internal monotonically
  increasing row-id, plus an insertion-ordered list of row-ids. This gives
  stable scan order and O(1) primary-key lookups via a PK map.
- Secondary indexes are hash indexes: value -> sorted list of row-ids,
  which makes equality lookups O(1)-ish. The executor uses them when a
  WHERE clause contains `indexed_col = literal`.
- Persistence is a single JSON document written atomically (temp file +
  os.replace), so a crash mid-write cannot corrupt the previous state.
"""
from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field

from . import ast as A
from .errors import (
    ColumnNotFoundError,
    ConstraintViolationError,
    IndexError_,
    TableExistsError,
    TableNotFoundError,
    TypeMismatchError,
)


@dataclass
class Table:
    name: str
    columns: list[A.ColumnDef]
    rows: dict[int, dict] = field(default_factory=dict)       # row_id -> {col: value}
    order: list[int] = field(default_factory=list)            # row_ids in insertion order
    next_row_id: int = 1
    pk_index: dict = field(default_factory=dict)              # pk value -> row_id

    @property
    def pk_column(self) -> A.ColumnDef | None:
        for c in self.columns:
            if c.primary_key:
                return c
        return None

    def column(self, name: str) -> A.ColumnDef:
        for c in self.columns:
            if c.name.lower() == name.lower():
                return c
        raise ColumnNotFoundError(f"No such column: {name!r} in table {self.name!r}")

    def has_column(self, name: str) -> bool:
        return any(c.name.lower() == name.lower() for c in self.columns)

    def canonical(self, name: str) -> str:
        return self.column(name).name


@dataclass
class Index:
    name: str
    table: str
    column: str  # canonical column name
    entries: dict = field(default_factory=dict)  # value -> list[row_id] (sorted)

    def add(self, value, row_id: int) -> None:
        if value is None:
            return
        bucket = self.entries.setdefault(value, [])
        # keep sorted; row_ids are mostly appended in order
        if not bucket or bucket[-1] < row_id:
            bucket.append(row_id)
        else:
            import bisect
            bisect.insort(bucket, row_id)

    def remove(self, value, row_id: int) -> None:
        if value is None:
            return
        bucket = self.entries.get(value)
        if bucket and row_id in bucket:
            bucket.remove(row_id)
            if not bucket:
                del self.entries[value]

    def lookup(self, value) -> list[int]:
        return list(self.entries.get(value, []))


def coerce_value(col: A.ColumnDef, value):
    """Validate/coerce a Python value against a column type. Returns stored value."""
    if value is None:
        if col.not_null or col.primary_key:
            raise ConstraintViolationError(f"Column {col.name!r} may not be NULL")
        return None
    if isinstance(value, bool):
        raise TypeMismatchError(f"Column {col.name!r} expects {col.type_name}, got bool")
    if col.type_name == "INT":
        if isinstance(value, int):
            return value
        raise TypeMismatchError(f"Column {col.name!r} expects INT, got {type(value).__name__} {value!r}")
    if col.type_name == "REAL":
        if isinstance(value, (int, float)):
            return float(value)
        raise TypeMismatchError(f"Column {col.name!r} expects REAL, got {type(value).__name__} {value!r}")
    if col.type_name == "TEXT":
        if isinstance(value, str):
            return value
        raise TypeMismatchError(f"Column {col.name!r} expects TEXT, got {type(value).__name__} {value!r}")
    raise TypeMismatchError(f"Unknown column type {col.type_name!r}")


class Storage:
    def __init__(self, path: str | None = None):
        self.path = path
        self.tables: dict[str, Table] = {}   # lower name -> Table
        self.indexes: dict[str, Index] = {}  # lower index name -> Index
        if path and os.path.exists(path):
            self._load()

    # -- table helpers --
    def get_table(self, name: str) -> Table:
        tbl = self.tables.get(name.lower())
        if tbl is None:
            raise TableNotFoundError(f"No such table: {name!r}")
        return tbl

    def create_table(self, stmt: A.CreateTable) -> None:
        key = stmt.name.lower()
        if key in self.tables:
            if stmt.if_not_exists:
                return
            raise TableExistsError(f"Table already exists: {stmt.name!r}")
        self.tables[key] = Table(stmt.name, list(stmt.columns))

    def drop_table(self, stmt: A.DropTable) -> None:
        key = stmt.name.lower()
        if key not in self.tables:
            if stmt.if_exists:
                return
            raise TableNotFoundError(f"No such table: {stmt.name!r}")
        del self.tables[key]
        for iname in [k for k, ix in self.indexes.items() if ix.table.lower() == key]:
            del self.indexes[iname]

    def create_index(self, stmt: A.CreateIndex) -> None:
        if stmt.name.lower() in self.indexes:
            raise IndexError_(f"Index already exists: {stmt.name!r}")
        tbl = self.get_table(stmt.table)
        col = tbl.column(stmt.column)
        ix = Index(stmt.name, tbl.name, col.name)
        for rid in tbl.order:
            ix.add(tbl.rows[rid][col.name], rid)
        self.indexes[stmt.name.lower()] = ix

    def index_for(self, table_name: str, column_name: str) -> Index | None:
        for ix in self.indexes.values():
            if ix.table.lower() == table_name.lower() and ix.column.lower() == column_name.lower():
                return ix
        return None

    def indexes_for_table(self, table_name: str) -> list[Index]:
        return [ix for ix in self.indexes.values() if ix.table.lower() == table_name.lower()]

    # -- row mutation (index maintenance lives here) --
    def insert_row(self, tbl: Table, values: dict) -> int:
        row = {}
        for col in tbl.columns:
            row[col.name] = coerce_value(col, values.get(col.name))
        pk = tbl.pk_column
        if pk is not None:
            pk_val = row[pk.name]
            if pk_val in tbl.pk_index:
                raise ConstraintViolationError(
                    f"PRIMARY KEY violation: duplicate value {pk_val!r} for column {pk.name!r}"
                )
        rid = tbl.next_row_id
        tbl.next_row_id += 1
        tbl.rows[rid] = row
        tbl.order.append(rid)
        if pk is not None:
            tbl.pk_index[row[pk.name]] = rid
        for ix in self.indexes_for_table(tbl.name):
            ix.add(row[ix.column], rid)
        return rid

    def update_row(self, tbl: Table, rid: int, new_values: dict) -> None:
        old = tbl.rows[rid]
        merged = dict(old)
        for k, v in new_values.items():
            col = tbl.column(k)
            merged[col.name] = coerce_value(col, v)
        pk = tbl.pk_column
        if pk is not None and merged[pk.name] != old[pk.name]:
            if merged[pk.name] in tbl.pk_index:
                raise ConstraintViolationError(
                    f"PRIMARY KEY violation: duplicate value {merged[pk.name]!r} for column {pk.name!r}"
                )
        for ix in self.indexes_for_table(tbl.name):
            if old[ix.column] != merged[ix.column]:
                ix.remove(old[ix.column], rid)
                ix.add(merged[ix.column], rid)
        if pk is not None and merged[pk.name] != old[pk.name]:
            del tbl.pk_index[old[pk.name]]
            tbl.pk_index[merged[pk.name]] = rid
        tbl.rows[rid] = merged

    def delete_row(self, tbl: Table, rid: int) -> None:
        row = tbl.rows.pop(rid)
        tbl.order.remove(rid)
        pk = tbl.pk_column
        if pk is not None:
            tbl.pk_index.pop(row[pk.name], None)
        for ix in self.indexes_for_table(tbl.name):
            ix.remove(row[ix.column], rid)

    # -- snapshots for transactions --
    def snapshot(self):
        return (copy.deepcopy(self.tables), copy.deepcopy(self.indexes))

    def restore(self, snap) -> None:
        self.tables, self.indexes = copy.deepcopy(snap[0]), copy.deepcopy(snap[1])

    # -- persistence --
    def _serialize(self) -> dict:
        tables = {}
        for key, tbl in self.tables.items():
            tables[key] = {
                "name": tbl.name,
                "columns": [
                    {"name": c.name, "type": c.type_name, "pk": c.primary_key, "not_null": c.not_null}
                    for c in tbl.columns
                ],
                "rows": [tbl.rows[rid] for rid in tbl.order],
                "next_row_id": tbl.next_row_id,
            }
        indexes = [
            {"name": ix.name, "table": ix.table, "column": ix.column}
            for ix in self.indexes.values()
        ]
        return {"format": "sqlite-lite/1", "tables": tables, "indexes": indexes}

    def save(self) -> None:
        if not self.path:
            return
        data = json.dumps(self._serialize(), ensure_ascii=False, indent=1)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, self.path)

    def _load(self) -> None:
        with open(self.path, encoding="utf-8") as f:  # type: ignore[arg-type]
            data = json.load(f)
        for key, tdata in data.get("tables", {}).items():
            cols = [
                A.ColumnDef(c["name"], c["type"], c.get("pk", False), c.get("not_null", False))
                for c in tdata["columns"]
            ]
            tbl = Table(tdata["name"], cols)
            tbl.next_row_id = tdata.get("next_row_id", 1)
            self.tables[key] = tbl
            for row in tdata.get("rows", []):
                # re-insert through the normal path to rebuild pk map; preserve ids order
                rid = tbl.next_row_id
                tbl.next_row_id += 1
                tbl.rows[rid] = {c.name: row.get(c.name) for c in cols}
                tbl.order.append(rid)
                pk = tbl.pk_column
                if pk is not None:
                    tbl.pk_index[tbl.rows[rid][pk.name]] = rid
            # next_row_id after reload: keep monotonic beyond loaded rows
            tbl.next_row_id = max(tbl.next_row_id, (max(tbl.order) + 1) if tbl.order else 1)
        for idata in data.get("indexes", []):
            self.create_index(A.CreateIndex(idata["name"], idata["table"], idata["column"]))
