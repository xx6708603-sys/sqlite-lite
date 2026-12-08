"""Hand-written lexer for the sqlite-lite SQL subset."""
from __future__ import annotations

from dataclasses import dataclass

from .errors import SQLSyntaxError

KEYWORDS = {
    "CREATE", "TABLE", "INSERT", "INTO", "VALUES", "SELECT", "FROM", "WHERE",
    "ORDER", "BY", "ASC", "DESC", "LIMIT", "OFFSET", "UPDATE", "SET",
    "DELETE", "GROUP", "JOIN", "INNER", "ON", "INDEX", "BEGIN", "COMMIT",
    "ROLLBACK", "PRIMARY", "KEY", "NOT", "NULL", "AND", "OR", "AS",
    "COUNT", "SUM", "AVG", "MIN", "MAX", "DROP", "IF", "EXISTS",
    "INT", "TEXT", "REAL", "TRANSACTION",
}

# Token kinds
KEYWORD = "KEYWORD"
IDENT = "IDENT"
NUMBER = "NUMBER"
STRING = "STRING"
SYMBOL = "SYMBOL"
EOF = "EOF"


@dataclass(frozen=True)
class Token:
    kind: str
    value: object  # str for most; int/float for NUMBER
    pos: int       # 0-based offset in source
    line: int      # 1-based
    col: int       # 1-based

    def describe(self) -> str:
        if self.kind == EOF:
            return "end of input"
        return f"{self.kind} {self.value!r}"


class Lexer:
    def __init__(self, source: str):
        self.src = source
        self.i = 0
        self.line = 1
        self.col = 1
        self.n = len(source)

    def _advance(self, count: int = 1) -> None:
        for _ in range(count):
            if self.i >= self.n:
                return
            ch = self.src[self.i]
            self.i += 1
            if ch == "\n":
                self.line += 1
                self.col = 1
            else:
                self.col += 1

    def _error(self, msg: str) -> SQLSyntaxError:
        return SQLSyntaxError(msg, pos=self.i, line=self.line, col=self.col)

    def tokenize(self) -> list[Token]:
        tokens: list[Token] = []
        while True:
            tok = self._next_token()
            tokens.append(tok)
            if tok.kind == EOF:
                return tokens

    def _skip_space_and_comments(self) -> None:
        while self.i < self.n:
            ch = self.src[self.i]
            if ch in " \t\r\n":
                self._advance()
            elif ch == "-" and self.i + 1 < self.n and self.src[self.i + 1] == "-":
                while self.i < self.n and self.src[self.i] != "\n":
                    self._advance()
            else:
                return

    def _next_token(self) -> Token:
        self._skip_space_and_comments()
        pos, line, col = self.i, self.line, self.col
        if self.i >= self.n:
            return Token(EOF, None, pos, line, col)
        ch = self.src[self.i]

        # String literal: '...' with '' escape
        if ch == "'":
            self._advance()
            buf: list[str] = []
            while True:
                if self.i >= self.n:
                    raise SQLSyntaxError("Unterminated string literal", pos=pos, line=line, col=col)
                c = self.src[self.i]
                if c == "'":
                    if self.i + 1 < self.n and self.src[self.i + 1] == "'":
                        buf.append("'")
                        self._advance(2)
                    else:
                        self._advance()
                        break
                else:
                    buf.append(c)
                    self._advance()
            return Token(STRING, "".join(buf), pos, line, col)

        # Number (optionally signed handled by parser via unary minus? support here if digit start)
        if ch.isdigit() or (ch == "." and self.i + 1 < self.n and self.src[self.i + 1].isdigit()):
            start = self.i
            seen_dot = False
            while self.i < self.n and (self.src[self.i].isdigit() or self.src[self.i] == "."):
                if self.src[self.i] == ".":
                    if seen_dot:
                        break
                    seen_dot = True
                self._advance()
            text = self.src[start:self.i]
            value: int | float = float(text) if seen_dot else int(text)
            return Token(NUMBER, value, pos, line, col)

        # Identifier / keyword
        if ch.isalpha() or ch == "_":
            start = self.i
            while self.i < self.n and (self.src[self.i].isalnum() or self.src[self.i] == "_"):
                self._advance()
            word = self.src[start:self.i]
            upper = word.upper()
            if upper in KEYWORDS:
                return Token(KEYWORD, upper, pos, line, col)
            return Token(IDENT, word, pos, line, col)

        # Symbols
        two = self.src[self.i:self.i + 2]
        if two in ("!=", "<>", "<=", ">="):
            self._advance(2)
            return Token(SYMBOL, "!=" if two == "<>" else two, pos, line, col)
        if ch in "(),;*.=<>-":
            self._advance()
            return Token(SYMBOL, ch, pos, line, col)

        raise self._error(f"Unexpected character {ch!r}")


def tokenize(source: str) -> list[Token]:
    return Lexer(source).tokenize()
