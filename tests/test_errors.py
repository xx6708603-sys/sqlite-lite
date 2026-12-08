import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database, SQLSyntaxError  # noqa: E402
from sqlite_lite.lexer import tokenize  # noqa: E402
from sqlite_lite.parser import parse  # noqa: E402


class TestErrorsAndLexerParser(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, v TEXT)")

    def assert_syntax_error(self, sql):
        with self.assertRaises(SQLSyntaxError) as cm:
            self.db.execute(sql)
        err = cm.exception
        self.assertIsNotNone(err.line, f"no line for {sql!r}")
        self.assertIsNotNone(err.col, f"no col for {sql!r}")
        self.assertIn("line", str(err))
        return err

    def test_empty_sql(self):
        with self.assertRaises(SQLSyntaxError):
            self.db.execute("   ")

    def test_garbage_statement(self):
        self.assert_syntax_error("SELEC id FROM t")

    def test_missing_from(self):
        self.assert_syntax_error("SELECT id t")

    def test_missing_closing_paren(self):
        self.assert_syntax_error("INSERT INTO t VALUES (1, 'a'")

    def test_unterminated_string(self):
        err = self.assert_syntax_error("INSERT INTO t VALUES (1, 'abc)")
        self.assertIn("Unterminated", str(err))

    def test_unexpected_character(self):
        self.assert_syntax_error("SELECT id FROM t WHERE id = @")

    def test_trailing_garbage(self):
        self.assert_syntax_error("SELECT id FROM t banana split")

    def test_error_position_points_at_problem(self):
        # 'WHERE' value missing: error should be near end of line 1
        err = self.assert_syntax_error("SELECT id FROM t WHERE id =")
        self.assertEqual(err.line, 1)
        self.assertGreaterEqual(err.col, 25)

    def test_multiline_error_position(self):
        err = self.assert_syntax_error("SELECT id\nFROM t\nWHERE id = @")
        self.assertEqual(err.line, 3)

    def test_bad_limit(self):
        self.assert_syntax_error("SELECT id FROM t LIMIT -1")
        self.assert_syntax_error("SELECT id FROM t LIMIT 1.5")

    def test_lexer_tokens_carry_positions(self):
        toks = tokenize("SELECT id FROM t")
        self.assertEqual([t.kind for t in toks[:4]], ["KEYWORD", "IDENT", "KEYWORD", "IDENT"])
        self.assertEqual(toks[1].col, 8)

    def test_parser_builds_ast(self):
        stmt = parse("SELECT id, name AS n FROM t WHERE id > 1 ORDER BY id DESC LIMIT 5 OFFSET 2")
        self.assertEqual(stmt.table, "t")
        self.assertEqual(stmt.limit, 5)
        self.assertEqual(stmt.offset, 2)
        self.assertTrue(stmt.order_by[0].descending)

    def test_executescript(self):
        results = self.db.executescript(
            "INSERT INTO t VALUES (1, 'a'); INSERT INTO t VALUES (2, 'b;still-string'); SELECT COUNT(*) AS n FROM t;"
        )
        self.assertEqual(results[-1], [{"n": 2}])
        rows = self.db.execute("SELECT v FROM t WHERE id = 2")
        self.assertEqual(rows, [{"v": "b;still-string"}])

    def test_execute_after_close_raises(self):
        self.db.close()
        with self.assertRaises(Exception):
            self.db.execute("SELECT * FROM t")


if __name__ == "__main__":
    unittest.main()
