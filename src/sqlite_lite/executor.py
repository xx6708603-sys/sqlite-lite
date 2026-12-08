"""Executor: walks the AST against Storage and produces results.

Result convention:
- SELECT  -> list[dict] (column name -> value), keys in select order
- INSERT/UPDATE/DELETE -> int (affected row count)
- DDL / transaction control -> None
"""
from __future__ import annotations

from . import ast as A
from .errors import (
    ColumnNotFoundError,
    SQLError,
    TypeMismatchError,
)
from .storage import Storage, Table

# A joined row context: {table_lower: {canonical_col: value}}, plus table list
RowCtx = dict  # table_lower -> row dict


def _truthy(value) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return bool(value)


def _compare(op: str, left, right) -> bool:
    if left is None or right is None:
        return False  # SQL: comparisons with NULL are not true
    # numeric vs text comparison is a type error in this engine (strict, like typed columns)
    if isinstance(left, (int, float)) and isinstance(right, str):
        raise TypeMismatchError(f"Cannot compare number {left!r} with text {right!r}")
    if isinstance(left, str) and isinstance(right, (int, float)):
        raise TypeMismatchError(f"Cannot compare text {left!r} with number {right!r}")
    if op == "=":
        return left == right
    if op == "!=":
        return left != right
    if op == "<":
        return left < right
    if op == "<=":
        return left <= right
    if op == ">":
        return left > right
    if op == ">=":
        return left >= right
    raise SQLError(f"Unknown comparison operator {op!r}")


class Executor:
    def __init__(self, storage: Storage):
        self.storage = storage
        self.last_query_used_index: bool = False
        self.last_query_index_name: str | None = None

    # ---------- expression evaluation ----------
    def eval_expr(self, expr, ctx: RowCtx, tables: list[Table]):
        if isinstance(expr, A.Literal):
            return expr.value
        if isinstance(expr, A.ColumnRef):
            return self.resolve_column(expr, ctx, tables)
        if isinstance(expr, A.UnaryOp):
            if expr.op == "NOT":
                return not _truthy(self.eval_expr(expr.operand, ctx, tables))
            if expr.op == "-":
                v = self.eval_expr(expr.operand, ctx, tables)
                if not isinstance(v, (int, float)):
                    raise TypeMismatchError(f"Cannot negate {v!r}")
                return -v
            raise SQLError(f"Unknown unary operator {expr.op!r}")
        if isinstance(expr, A.BinaryOp):
            if expr.op == "AND":
                return _truthy(self.eval_expr(expr.left, ctx, tables)) and _truthy(
                    self.eval_expr(expr.right, ctx, tables)
                )
            if expr.op == "OR":
                return _truthy(self.eval_expr(expr.left, ctx, tables)) or _truthy(
                    self.eval_expr(expr.right, ctx, tables)
                )
            left = self.eval_expr(expr.left, ctx, tables)
            right = self.eval_expr(expr.right, ctx, tables)
            return _compare(expr.op, left, right)
        raise SQLError(f"Unsupported expression {expr!r}")

    def resolve_column(self, ref: A.ColumnRef, ctx: RowCtx, tables: list[Table]):
        if ref.table is not None:
            key = ref.table.lower()
            if key not in ctx:
                raise ColumnNotFoundError(f"No such table in query: {ref.table!r}")
            row = ctx[key]
            for col_name, val in row.items():
                if col_name.lower() == ref.column.lower():
                    return val
            raise ColumnNotFoundError(f"No such column: {ref.table}.{ref.column}")
        matches = []
        for tbl in tables:
            if tbl.has_column(ref.column):
                matches.append(tbl)
        if not matches:
            raise ColumnNotFoundError(f"No such column: {ref.column!r}")
        if len(matches) > 1:
            raise ColumnNotFoundError(
                f"Ambiguous column {ref.column!r}; qualify it with a table name"
            )
        tbl = matches[0]
        return ctx[tbl.name.lower()][tbl.canonical(ref.column)]

    def validate_column_refs(self, expr, tables: list[Table]) -> None:
        """Fail fast on unknown/ambiguous columns even for empty tables."""
        if isinstance(expr, A.ColumnRef):
            if expr.table is not None:
                tbls = [t for t in tables if t.name.lower() == expr.table.lower()]
                if not tbls:
                    raise ColumnNotFoundError(f"No such table in query: {expr.table!r}")
                tbls[0].column(expr.column)
            else:
                found = [t for t in tables if t.has_column(expr.column)]
                if not found:
                    raise ColumnNotFoundError(f"No such column: {expr.column!r}")
                if len(found) > 1:
                    raise ColumnNotFoundError(
                        f"Ambiguous column {expr.column!r}; qualify it with a table name"
                    )
        elif isinstance(expr, A.BinaryOp):
            self.validate_column_refs(expr.left, tables)
            self.validate_column_refs(expr.right, tables)
        elif isinstance(expr, A.UnaryOp):
            self.validate_column_refs(expr.operand, tables)
        elif isinstance(expr, A.AggregateCall):
            if isinstance(expr.arg, A.ColumnRef):
                self.validate_column_refs(expr.arg, tables)

    # ---------- index-assisted candidate selection ----------
    def _index_candidates(self, stmt: A.Select, tbl: Table) -> list[int] | None:
        """Return row_ids via an index if WHERE has `col = literal` (possibly ANDed)."""
        self.last_query_used_index = False
        self.last_query_index_name = None
        if stmt.joins or stmt.where is None:
            return None
        eq = self._find_equality(stmt.where)
        if eq is None:
            return None
        col_ref, literal = eq
        if col_ref.table is not None and col_ref.table.lower() != tbl.name.lower():
            return None
        if not tbl.has_column(col_ref.column):
            return None
        canonical = tbl.canonical(col_ref.column)
        pk = tbl.pk_column
        if pk is not None and pk.name.lower() == canonical.lower():
            rid = tbl.pk_index.get(literal)
            self.last_query_used_index = True
            self.last_query_index_name = f"PRIMARY KEY ({pk.name})"
            return [rid] if rid is not None else []
        ix = self.storage.index_for(tbl.name, canonical)
        if ix is None:
            return None
        self.last_query_used_index = True
        self.last_query_index_name = ix.name
        return ix.lookup(literal)

    def _find_equality(self, expr):
        if isinstance(expr, A.BinaryOp):
            if expr.op == "AND":
                return self._find_equality(expr.left) or self._find_equality(expr.right)
            if expr.op == "=":
                if isinstance(expr.left, A.ColumnRef) and isinstance(expr.right, A.Literal):
                    return (expr.left, expr.right.value)
                if isinstance(expr.right, A.ColumnRef) and isinstance(expr.left, A.Literal):
                    return (expr.right, expr.left.value)
        return None

    # ---------- statements ----------
    def execute(self, stmt):
        if isinstance(stmt, A.CreateTable):
            self.storage.create_table(stmt)
            return None
        if isinstance(stmt, A.DropTable):
            self.storage.drop_table(stmt)
            return None
        if isinstance(stmt, A.CreateIndex):
            self.storage.create_index(stmt)
            return None
        if isinstance(stmt, A.Insert):
            return self._insert(stmt)
        if isinstance(stmt, A.Select):
            return self._select(stmt)
        if isinstance(stmt, A.Update):
            return self._update(stmt)
        if isinstance(stmt, A.Delete):
            return self._delete(stmt)
        raise SQLError(f"Executor cannot handle {stmt!r} directly")

    def _insert(self, stmt: A.Insert) -> int:
        tbl = self.storage.get_table(stmt.table)
        if stmt.columns is None:
            target_cols = [c.name for c in tbl.columns]
        else:
            target_cols = [tbl.column(c).name for c in stmt.columns]
            if len(set(c.lower() for c in target_cols)) != len(target_cols):
                raise SQLError("Duplicate column in INSERT column list")
        # validate all rows first so a bad row inserts nothing (statement atomicity)
        prepared: list[dict] = []
        for row_literals in stmt.rows:
            if len(row_literals) != len(target_cols):
                raise SQLError(
                    f"INSERT expects {len(target_cols)} values per row, got {len(row_literals)}"
                )
            values = {}
            for col_name, lit in zip(target_cols, row_literals):
                values[col_name] = lit.value
            prepared.append(values)
        # pre-validate types/constraints on a scratch basis
        from .storage import coerce_value
        seen_pk = set()
        pk = tbl.pk_column
        for values in prepared:
            for col in tbl.columns:
                v = coerce_value(col, values.get(col.name))
                if pk is not None and col.name == pk.name:
                    if v in tbl.pk_index or v in seen_pk:
                        from .errors import ConstraintViolationError
                        raise ConstraintViolationError(
                            f"PRIMARY KEY violation: duplicate value {v!r} for column {pk.name!r}"
                        )
                    seen_pk.add(v)
        count = 0
        for values in prepared:
            self.storage.insert_row(tbl, values)
            count += 1
        return count

    def _select(self, stmt: A.Select) -> list[dict]:
        base = self.storage.get_table(stmt.table)
        tables = [base]
        join_tables: list[Table] = []
        for j in stmt.joins:
            jt = self.storage.get_table(j.table)
            join_tables.append(jt)
            tables.append(jt)
            self.validate_column_refs(j.on, tables)
        if stmt.where is not None:
            self.validate_column_refs(stmt.where, tables)
        for item in stmt.items:
            if isinstance(item.expr, (A.ColumnRef, A.AggregateCall)):
                self.validate_column_refs(item.expr, tables)
        for g in stmt.group_by:
            self.validate_column_refs(g, tables)
        aliases = {i.alias.lower() for i in stmt.items if i.alias}
        aliases |= {
            self._item_name(i.expr).lower()
            for i in stmt.items
            if isinstance(i.expr, (A.ColumnRef, A.AggregateCall))
        }
        for k in stmt.order_by:
            if isinstance(k.expr, A.ColumnRef) and k.expr.table is None and k.expr.column.lower() in aliases:
                continue
            self.validate_column_refs(k.expr, tables)

        # candidate contexts
        candidate_rids = self._index_candidates(stmt, base)
        if candidate_rids is not None:
            base_ctxs = [
                {base.name.lower(): base.rows[rid]} for rid in candidate_rids if rid in base.rows
            ]
        else:
            base_ctxs = [{base.name.lower(): base.rows[rid]} for rid in base.order]

        ctxs = base_ctxs
        for j, jt in zip(stmt.joins, join_tables):
            new_ctxs: list[RowCtx] = []
            for ctx in ctxs:
                for rid in jt.order:
                    merged = dict(ctx)
                    merged[jt.name.lower()] = jt.rows[rid]
                    if _truthy(self.eval_expr(j.on, merged, tables)):
                        new_ctxs.append(merged)
            ctxs = new_ctxs

        if stmt.where is not None:
            ctxs = [c for c in ctxs if _truthy(self.eval_expr(stmt.where, c, tables))]

        has_agg = any(isinstance(i.expr, A.AggregateCall) for i in stmt.items) or any(
            isinstance(k.expr, A.AggregateCall) for k in stmt.order_by
        )
        grouped = bool(stmt.group_by) or has_agg

        # Build output rows, keeping a sort-context alongside each.
        out: list[tuple[dict, dict]] = []  # (output_row, sort_values_by_key_index)
        if grouped:
            groups: dict[tuple, list[RowCtx]] = {}
            group_order: list[tuple] = []
            if stmt.group_by:
                for c in ctxs:
                    key = tuple(self.resolve_column(g, c, tables) for g in stmt.group_by)
                    if key not in groups:
                        groups[key] = []
                        group_order.append(key)
                    groups[key].append(c)
            else:
                groups[()] = ctxs
                group_order = [()]
            for key in group_order:
                members = groups[key]
                row: dict = {}
                for item in stmt.items:
                    name, value = self._eval_group_item(item, members, tables, stmt)
                    row[name] = value
                sort_vals = {}
                for idx, k in enumerate(stmt.order_by):
                    sort_vals[idx] = self._eval_order_key_grouped(k.expr, members, row, tables, stmt)
                out.append((row, sort_vals))
        else:
            for c in ctxs:
                row = {}
                for item in stmt.items:
                    if isinstance(item.expr, A.Star):
                        for tbl in tables:
                            if item.expr.table is not None and tbl.name.lower() != item.expr.table.lower():
                                continue
                            for col in tbl.columns:
                                row[col.name] = c[tbl.name.lower()][col.name]
                    else:
                        value = self.eval_expr(item.expr, c, tables)
                        row[item.alias or self._item_name(item.expr)] = value
                sort_vals = {}
                for idx, k in enumerate(stmt.order_by):
                    sort_vals[idx] = self._eval_order_key(k.expr, c, row, tables)
                out.append((row, sort_vals))

        if stmt.order_by:
            # stable multi-key sort, applied last-key-first
            for idx in range(len(stmt.order_by) - 1, -1, -1):
                desc = stmt.order_by[idx].descending
                out.sort(key=lambda pair, i=idx: _sort_key(pair[1][i]), reverse=desc)

        rows = [r for r, _ in out]
        if stmt.offset:
            rows = rows[stmt.offset:]
        if stmt.limit is not None:
            rows = rows[: stmt.limit]
        return rows

    def _item_name(self, expr) -> str:
        if isinstance(expr, A.ColumnRef):
            return expr.column
        if isinstance(expr, A.AggregateCall):
            if isinstance(expr.arg, A.Star):
                return f"{expr.func}(*)"
            return f"{expr.func}({expr.arg.column})"  # type: ignore[union-attr]
        return "value"

    def _eval_group_item(self, item: A.SelectItem, members: list[RowCtx], tables, stmt):
        expr = item.expr
        if isinstance(expr, A.AggregateCall):
            return (item.alias or self._item_name(expr)), self._aggregate(expr, members, tables)
        if isinstance(expr, A.ColumnRef):
            # must be a group-by column (or any column when single implicit group w/o agg is invalid)
            if stmt.group_by and not any(
                g.column.lower() == expr.column.lower()
                and (g.table is None or expr.table is None or g.table.lower() == expr.table.lower())
                for g in stmt.group_by
            ):
                raise SQLError(
                    f"Column {expr.column!r} must appear in GROUP BY or be used in an aggregate"
                )
            if not members:
                return (item.alias or expr.column), None
            return (item.alias or expr.column), self.resolve_column(expr, members[0], tables)
        if isinstance(expr, A.Star):
            raise SQLError("SELECT * is not supported with GROUP BY / aggregates")
        raise SQLError(f"Unsupported select item {expr!r}")

    def _aggregate(self, call: A.AggregateCall, members: list[RowCtx], tables):
        func = call.func
        if func == "COUNT":
            if isinstance(call.arg, A.Star):
                return len(members)
            return sum(
                1 for m in members if self.resolve_column(call.arg, m, tables) is not None  # type: ignore[arg-type]
            )
        values = [
            self.resolve_column(call.arg, m, tables)  # type: ignore[arg-type]
            for m in members
        ]
        values = [v for v in values if v is not None]
        if func == "SUM":
            if not values:
                return None
            for v in values:
                if not isinstance(v, (int, float)):
                    raise TypeMismatchError(f"SUM requires numeric values, got {v!r}")
            total = sum(values)
            return total
        if func == "AVG":
            if not values:
                return None
            for v in values:
                if not isinstance(v, (int, float)):
                    raise TypeMismatchError(f"AVG requires numeric values, got {v!r}")
            return sum(values) / len(values)
        if func == "MIN":
            return min(values) if values else None
        if func == "MAX":
            return max(values) if values else None
        raise SQLError(f"Unknown aggregate {func!r}")

    def _eval_order_key(self, expr, ctx, out_row: dict, tables):
        if isinstance(expr, A.ColumnRef) and expr.table is None:
            for k, v in out_row.items():
                if k.lower() == expr.column.lower():
                    return v
        return self.eval_expr(expr, ctx, tables)

    def _eval_order_key_grouped(self, expr, members, out_row: dict, tables, stmt):
        if isinstance(expr, A.ColumnRef) and expr.table is None:
            for k, v in out_row.items():
                if k.lower() == expr.column.lower():
                    return v
        if isinstance(expr, A.AggregateCall):
            return self._aggregate(expr, members, tables)
        if isinstance(expr, A.ColumnRef):
            if not members:
                return None
            return self.resolve_column(expr, members[0], tables)
        raise SQLError(f"Unsupported ORDER BY expression {expr!r}")

    def _update(self, stmt: A.Update) -> int:
        tbl = self.storage.get_table(stmt.table)
        for col_name, _ in stmt.assignments:
            tbl.column(col_name)
        if stmt.where is not None:
            self.validate_column_refs(stmt.where, [tbl])
        for _, expr in stmt.assignments:
            self.validate_column_refs(expr, [tbl])
        matched: list[int] = []
        for rid in list(tbl.order):
            ctx = {tbl.name.lower(): tbl.rows[rid]}
            if stmt.where is None or _truthy(self.eval_expr(stmt.where, ctx, [tbl])):
                matched.append(rid)
        # compute new values first (statement atomicity for type errors)
        plans: list[tuple[int, dict]] = []
        for rid in matched:
            ctx = {tbl.name.lower(): tbl.rows[rid]}
            new_values = {}
            for col_name, expr in stmt.assignments:
                new_values[tbl.canonical(col_name)] = self.eval_expr(expr, ctx, [tbl])
            plans.append((rid, new_values))
        from .storage import coerce_value
        for _, new_values in plans:
            for k, v in new_values.items():
                coerce_value(tbl.column(k), v)
        for rid, new_values in plans:
            self.storage.update_row(tbl, rid, new_values)
        return len(plans)

    def _delete(self, stmt: A.Delete) -> int:
        tbl = self.storage.get_table(stmt.table)
        if stmt.where is not None:
            self.validate_column_refs(stmt.where, [tbl])
        matched = []
        for rid in list(tbl.order):
            ctx = {tbl.name.lower(): tbl.rows[rid]}
            if stmt.where is None or _truthy(self.eval_expr(stmt.where, ctx, [tbl])):
                matched.append(rid)
        for rid in matched:
            self.storage.delete_row(tbl, rid)
        return len(matched)


def _sort_key(value):
    # None sorts first (ASC). Keep types comparable within a column by design.
    return (0, 0) if value is None else (1, value)
