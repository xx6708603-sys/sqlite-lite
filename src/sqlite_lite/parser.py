"""Recursive-descent parser for the sqlite-lite SQL subset.

Grammar (informal):
  statement  := create_table | create_index | drop_table | insert | select
              | update | delete | begin | commit | rollback
  expr       := or_expr
  or_expr    := and_expr (OR and_expr)*
  and_expr   := not_expr (AND not_expr)*
  not_expr   := NOT not_expr | comparison
  comparison := primary ((=|!=|<|<=|>|>=) primary)?
  primary    := literal | column_ref | '(' expr ')' | '-' NUMBER
"""
from __future__ import annotations

from . import ast as A
from .errors import SQLSyntaxError
from .lexer import EOF, IDENT, KEYWORD, NUMBER, STRING, SYMBOL, Token, tokenize

AGGREGATES = {"COUNT", "SUM", "AVG", "MIN", "MAX"}
TYPES = {"INT", "TEXT", "REAL"}


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.i = 0

    # -- token helpers --
    def peek(self) -> Token:
        return self.tokens[self.i]

    def advance(self) -> Token:
        tok = self.tokens[self.i]
        if tok.kind != EOF:
            self.i += 1
        return tok

    def error(self, msg: str) -> SQLSyntaxError:
        tok = self.peek()
        return SQLSyntaxError(f"{msg}, found {tok.describe()}", pos=tok.pos, line=tok.line, col=tok.col)

    def is_kw(self, kw: str) -> bool:
        t = self.peek()
        return t.kind == KEYWORD and t.value == kw

    def match_kw(self, kw: str) -> bool:
        if self.is_kw(kw):
            self.advance()
            return True
        return False

    def expect_kw(self, kw: str) -> Token:
        if not self.is_kw(kw):
            raise self.error(f"Expected {kw}")
        return self.advance()

    def is_sym(self, sym: str) -> bool:
        t = self.peek()
        return t.kind == SYMBOL and t.value == sym

    def match_sym(self, sym: str) -> bool:
        if self.is_sym(sym):
            self.advance()
            return True
        return False

    def expect_sym(self, sym: str) -> Token:
        if not self.is_sym(sym):
            raise self.error(f"Expected '{sym}'")
        return self.advance()

    def expect_ident(self, what: str = "identifier") -> str:
        t = self.peek()
        # Allow aggregate/type keywords as identifiers in column position is NOT allowed;
        # plain identifiers only.
        if t.kind != IDENT:
            raise self.error(f"Expected {what}")
        return str(self.advance().value)

    def parse_name(self, what: str = "identifier") -> str:
        """Names may be identifiers; also accept a few keywords as names is rejected."""
        return self.expect_ident(what)

    # -- entry points --
    def parse_statement(self):
        t = self.peek()
        if t.kind == EOF:
            raise self.error("Empty statement")
        if t.kind != KEYWORD:
            raise self.error("Expected a statement keyword")
        kw = t.value
        if kw == "CREATE":
            stmt = self.parse_create()
        elif kw == "DROP":
            stmt = self.parse_drop()
        elif kw == "INSERT":
            stmt = self.parse_insert()
        elif kw == "SELECT":
            stmt = self.parse_select()
        elif kw == "UPDATE":
            stmt = self.parse_update()
        elif kw == "DELETE":
            stmt = self.parse_delete()
        elif kw == "BEGIN":
            self.advance()
            self.match_kw("TRANSACTION")
            stmt = A.Begin()
        elif kw == "COMMIT":
            self.advance()
            self.match_kw("TRANSACTION")
            stmt = A.Commit()
        elif kw == "ROLLBACK":
            self.advance()
            self.match_kw("TRANSACTION")
            stmt = A.Rollback()
        else:
            raise self.error(f"Unsupported statement starting with {kw}")
        self.match_sym(";")
        if self.peek().kind != EOF:
            raise self.error("Unexpected trailing input")
        return stmt

    # -- DDL --
    def parse_create(self):
        self.expect_kw("CREATE")
        if self.match_kw("TABLE"):
            return self._parse_create_table()
        if self.match_kw("INDEX"):
            return self._parse_create_index()
        raise self.error("Expected TABLE or INDEX after CREATE")

    def _parse_create_table(self):
        if_not_exists = False
        if self.match_kw("IF"):
            self.expect_kw("NOT")
            self.expect_kw("EXISTS")
            if_not_exists = True
        name = self.parse_name("table name")
        self.expect_sym("(")
        columns: list[A.ColumnDef] = []
        seen = set()
        while True:
            col_name = self.parse_name("column name")
            if col_name.lower() in seen:
                raise self.error(f"Duplicate column {col_name!r}")
            seen.add(col_name.lower())
            t = self.peek()
            if t.kind != KEYWORD or t.value not in TYPES:
                raise self.error("Expected column type INT, TEXT or REAL")
            type_name = str(self.advance().value)
            pk = False
            not_null = False
            # column constraints, any order
            while True:
                if self.match_kw("PRIMARY"):
                    self.expect_kw("KEY")
                    pk = True
                elif self.match_kw("NOT"):
                    self.expect_kw("NULL")
                    not_null = True
                else:
                    break
            columns.append(A.ColumnDef(col_name, type_name, pk, not_null))
            if self.match_sym(","):
                continue
            break
        self.expect_sym(")")
        pks = [c for c in columns if c.primary_key]
        if len(pks) > 1:
            raise self.error("Only one PRIMARY KEY column is supported")
        return A.CreateTable(name, columns, if_not_exists)

    def _parse_create_index(self):
        name = self.parse_name("index name")
        self.expect_kw("ON")
        table = self.parse_name("table name")
        self.expect_sym("(")
        column = self.parse_name("column name")
        self.expect_sym(")")
        return A.CreateIndex(name, table, column)

    def parse_drop(self):
        self.expect_kw("DROP")
        self.expect_kw("TABLE")
        if_exists = False
        if self.match_kw("IF"):
            self.expect_kw("EXISTS")
            if_exists = True
        name = self.parse_name("table name")
        return A.DropTable(name, if_exists)

    # -- DML --
    def parse_insert(self):
        self.expect_kw("INSERT")
        self.expect_kw("INTO")
        table = self.parse_name("table name")
        columns = None
        if self.match_sym("("):
            columns = [self.parse_name("column name")]
            while self.match_sym(","):
                columns.append(self.parse_name("column name"))
            self.expect_sym(")")
        self.expect_kw("VALUES")
        rows: list[list[object]] = []
        while True:
            self.expect_sym("(")
            row: list[object] = [self.parse_literal()]
            while self.match_sym(","):
                row.append(self.parse_literal())
            self.expect_sym(")")
            rows.append(row)
            if self.match_sym(","):
                continue
            break
        return A.Insert(table, columns, rows)

    def parse_literal(self):
        t = self.peek()
        if t.kind == NUMBER:
            self.advance()
            return A.Literal(t.value)
        if t.kind == STRING:
            self.advance()
            return A.Literal(t.value)
        if t.kind == KEYWORD and t.value == "NULL":
            self.advance()
            return A.Literal(None)
        if self.is_sym("-"):
            self.advance()
            nt = self.peek()
            if nt.kind != NUMBER:
                raise self.error("Expected number after '-'")
            self.advance()
            return A.Literal(-nt.value)  # type: ignore[operator]
        raise self.error("Expected a literal value")

    def parse_update(self):
        self.expect_kw("UPDATE")
        table = self.parse_name("table name")
        self.expect_kw("SET")
        assignments: list[tuple[str, object]] = []
        while True:
            col = self.parse_name("column name")
            self.expect_sym("=")
            expr = self.parse_expr()
            assignments.append((col, expr))
            if self.match_sym(","):
                continue
            break
        where = None
        if self.match_kw("WHERE"):
            where = self.parse_expr()
        return A.Update(table, assignments, where)

    def parse_delete(self):
        self.expect_kw("DELETE")
        self.expect_kw("FROM")
        table = self.parse_name("table name")
        where = None
        if self.match_kw("WHERE"):
            where = self.parse_expr()
        return A.Delete(table, where)

    # -- SELECT --
    def parse_select(self):
        self.expect_kw("SELECT")
        items = self._parse_select_items()
        self.expect_kw("FROM")
        table = self.parse_name("table name")
        joins: list[A.JoinClause] = []
        while True:
            if self.is_kw("INNER"):
                self.advance()
                self.expect_kw("JOIN")
            elif self.is_kw("JOIN"):
                self.advance()
            else:
                break
            jtable = self.parse_name("joined table name")
            self.expect_kw("ON")
            on = self.parse_expr()
            joins.append(A.JoinClause(jtable, on))
        where = None
        if self.match_kw("WHERE"):
            where = self.parse_expr()
        group_by: list[A.ColumnRef] = []
        if self.match_kw("GROUP"):
            self.expect_kw("BY")
            group_by.append(self.parse_column_ref())
            while self.match_sym(","):
                group_by.append(self.parse_column_ref())
        order_by: list[A.OrderKey] = []
        if self.match_kw("ORDER"):
            self.expect_kw("BY")
            while True:
                expr = self.parse_order_expr()
                descending = False
                if self.match_kw("DESC"):
                    descending = True
                else:
                    self.match_kw("ASC")
                order_by.append(A.OrderKey(expr, descending))
                if self.match_sym(","):
                    continue
                break
        limit = None
        offset = 0
        if self.match_kw("LIMIT"):
            limit = self._parse_non_negative_int("LIMIT")
        if self.match_kw("OFFSET"):
            offset = self._parse_non_negative_int("OFFSET")
        return A.Select(items, table, joins, where, group_by, order_by, limit, offset)

    def _parse_non_negative_int(self, what: str) -> int:
        t = self.peek()
        if t.kind != NUMBER or not isinstance(t.value, int) or t.value < 0:
            raise self.error(f"Expected a non-negative integer for {what}")
        self.advance()
        return int(t.value)

    def _parse_select_items(self) -> list[A.SelectItem]:
        items: list[A.SelectItem] = []
        while True:
            if self.is_sym("*"):
                self.advance()
                items.append(A.SelectItem(A.Star()))
            else:
                expr = self.parse_select_expr()
                alias = None
                if self.match_kw("AS"):
                    alias = self.parse_name("alias")
                elif self.peek().kind == IDENT:
                    alias = str(self.advance().value)
                items.append(A.SelectItem(expr, alias))
            if self.match_sym(","):
                continue
            break
        return items

    def parse_select_expr(self):
        t = self.peek()
        if t.kind == KEYWORD and t.value in AGGREGATES:
            func = str(self.advance().value)
            self.expect_sym("(")
            if self.is_sym("*"):
                if func != "COUNT":
                    raise self.error("Only COUNT(*) may use *")
                self.advance()
                arg: object = A.Star()
            else:
                arg = self.parse_column_ref()
            self.expect_sym(")")
            return A.AggregateCall(func, arg)
        return self.parse_column_ref()

    def parse_order_expr(self):
        t = self.peek()
        if t.kind == KEYWORD and t.value in AGGREGATES:
            return self.parse_select_expr()
        return self.parse_column_ref()

    def parse_column_ref(self) -> A.ColumnRef:
        name = self.parse_name("column name")
        if self.match_sym("."):
            col = self.parse_name("column name")
            return A.ColumnRef(col, table=name)
        return A.ColumnRef(name)

    # -- expressions --
    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while self.match_kw("OR"):
            right = self.parse_and()
            left = A.BinaryOp("OR", left, right)
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.match_kw("AND"):
            right = self.parse_not()
            left = A.BinaryOp("AND", left, right)
        return left

    def parse_not(self):
        if self.match_kw("NOT"):
            return A.UnaryOp("NOT", self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self):
        left = self.parse_primary()
        t = self.peek()
        if t.kind == SYMBOL and t.value in ("=", "!=", "<", "<=", ">", ">="):
            op = str(self.advance().value)
            right = self.parse_primary()
            return A.BinaryOp(op, left, right)
        return left

    def parse_primary(self):
        t = self.peek()
        if t.kind == NUMBER or t.kind == STRING or (t.kind == KEYWORD and t.value == "NULL"):
            return self.parse_literal()
        if self.is_sym("-"):
            return self.parse_literal()
        if self.match_sym("("):
            expr = self.parse_expr()
            self.expect_sym(")")
            return expr
        if t.kind == IDENT:
            return self.parse_column_ref()
        raise self.error("Expected an expression")


def parse(source: str):
    """Parse a single SQL statement into an AST node."""
    if not isinstance(source, str) or not source.strip():
        raise SQLSyntaxError("Empty SQL statement", pos=0, line=1, col=1)
    return Parser(tokenize(source)).parse_statement()
