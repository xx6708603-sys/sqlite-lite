import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import ColumnNotFoundError, Database, TypeMismatchError  # noqa: E402


class TestQuery(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT, age INT, city TEXT)")
        self.db.execute(
            "INSERT INTO users VALUES "
            "(1, 'Ada', 36, 'HZ'), (2, 'Bob', 20, 'BJ'), (3, 'Cid', 25, 'HZ'), "
            "(4, 'Dee', 20, 'SH'), (5, 'Eli', NULL, 'HZ')"
        )

    def ids(self, sql):
        return [r["id"] for r in self.db.execute(sql)]

    def test_select_star(self):
        rows = self.db.execute("SELECT * FROM users WHERE id = 1")
        self.assertEqual(rows, [{"id": 1, "name": "Ada", "age": 36, "city": "HZ"}])

    def test_select_columns_and_alias(self):
        rows = self.db.execute("SELECT name AS n, age FROM users WHERE id = 2")
        self.assertEqual(rows, [{"n": "Bob", "age": 20}])

    def test_select_qualified_column(self):
        rows = self.db.execute("SELECT users.name FROM users WHERE users.id = 3")
        self.assertEqual(rows, [{"name": "Cid"}])

    def test_where_comparisons(self):
        self.assertEqual(self.ids("SELECT id FROM users WHERE age > 24 ORDER BY id"), [1, 3])
        self.assertEqual(self.ids("SELECT id FROM users WHERE age >= 25 ORDER BY id"), [1, 3])
        self.assertEqual(self.ids("SELECT id FROM users WHERE age < 25 ORDER BY id"), [2, 4])
        self.assertEqual(self.ids("SELECT id FROM users WHERE age <= 20 ORDER BY id"), [2, 4])
        self.assertEqual(self.ids("SELECT id FROM users WHERE age != 20 ORDER BY id"), [1, 3])
        self.assertEqual(self.ids("SELECT id FROM users WHERE age <> 20 ORDER BY id"), [1, 3])

    def test_where_and_or_not(self):
        self.assertEqual(
            self.ids("SELECT id FROM users WHERE city = 'HZ' AND age > 30"), [1]
        )
        self.assertEqual(
            self.ids("SELECT id FROM users WHERE city = 'BJ' OR city = 'SH' ORDER BY id"), [2, 4]
        )
        self.assertEqual(
            self.ids("SELECT id FROM users WHERE NOT city = 'HZ' ORDER BY id"), [2, 4]
        )

    def test_where_parentheses_precedence(self):
        # AND binds tighter than OR
        self.assertEqual(
            self.ids("SELECT id FROM users WHERE city = 'BJ' OR city = 'HZ' AND age > 30 ORDER BY id"),
            [1, 2],
        )
        self.assertEqual(
            self.ids("SELECT id FROM users WHERE (city = 'BJ' OR city = 'HZ') AND age > 30 ORDER BY id"),
            [1],
        )

    def test_null_comparison_is_not_true(self):
        # Eli has NULL age: age = NULL / age > 0 must not match
        self.assertEqual(self.ids("SELECT id FROM users WHERE age = NULL"), [])
        self.assertNotIn(5, self.ids("SELECT id FROM users WHERE age > 0"))

    def test_order_by_asc_desc(self):
        self.assertEqual(self.ids("SELECT id FROM users ORDER BY age ASC, id ASC"), [5, 2, 4, 3, 1])
        self.assertEqual(self.ids("SELECT id FROM users ORDER BY age DESC, id ASC"), [1, 3, 2, 4, 5])

    def test_order_by_text(self):
        rows = self.db.execute("SELECT name FROM users ORDER BY name DESC")
        self.assertEqual([r["name"] for r in rows], ["Eli", "Dee", "Cid", "Bob", "Ada"])

    def test_limit_offset(self):
        self.assertEqual(self.ids("SELECT id FROM users ORDER BY id LIMIT 2"), [1, 2])
        self.assertEqual(self.ids("SELECT id FROM users ORDER BY id LIMIT 2 OFFSET 2"), [3, 4])
        self.assertEqual(self.ids("SELECT id FROM users ORDER BY id OFFSET 4"), [5])
        self.assertEqual(self.ids("SELECT id FROM users ORDER BY id LIMIT 0"), [])

    def test_unknown_column_raises(self):
        with self.assertRaises(ColumnNotFoundError):
            self.db.execute("SELECT nope FROM users")
        with self.assertRaises(ColumnNotFoundError):
            self.db.execute("SELECT id FROM users WHERE nope = 1")
        with self.assertRaises(ColumnNotFoundError):
            self.db.execute("SELECT id FROM users ORDER BY nope")

    def test_compare_number_with_text_raises(self):
        with self.assertRaises(TypeMismatchError):
            self.db.execute("SELECT id FROM users WHERE age = 'old'")

    def test_empty_result(self):
        self.assertEqual(self.db.execute("SELECT * FROM users WHERE id = 999"), [])

    def test_case_insensitive_keywords(self):
        rows = self.db.execute("select id from users where id = 1")
        self.assertEqual(rows, [{"id": 1}])

    def test_trailing_semicolon(self):
        rows = self.db.execute("SELECT id FROM users WHERE id = 1;")
        self.assertEqual(rows, [{"id": 1}])


if __name__ == "__main__":
    unittest.main()
