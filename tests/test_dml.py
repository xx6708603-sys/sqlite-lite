import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import (  # noqa: E402
    ColumnNotFoundError,
    ConstraintViolationError,
    Database,
    SQLError,
    TableNotFoundError,
    TypeMismatchError,
)


class TestDML(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT NOT NULL, age INT, score REAL)")

    def test_insert_single_and_multi_row(self):
        self.assertEqual(self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5)"), 1)
        self.assertEqual(
            self.db.execute("INSERT INTO users VALUES (2, 'Bob', 20, 7.0), (3, 'Cid', 25, NULL)"), 2
        )
        rows = self.db.execute("SELECT * FROM users ORDER BY id")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["score"], None)

    def test_insert_with_column_list(self):
        self.db.execute("INSERT INTO users (name, id) VALUES ('Ada', 1)")
        rows = self.db.execute("SELECT * FROM users")
        self.assertEqual(rows, [{"id": 1, "name": "Ada", "age": None, "score": None}])

    def test_insert_wrong_value_count(self):
        with self.assertRaises(SQLError):
            self.db.execute("INSERT INTO users VALUES (1, 'Ada')")

    def test_insert_unknown_table(self):
        with self.assertRaises(TableNotFoundError):
            self.db.execute("INSERT INTO ghost VALUES (1)")

    def test_insert_unknown_column(self):
        with self.assertRaises(ColumnNotFoundError):
            self.db.execute("INSERT INTO users (id, nope) VALUES (1, 2)")

    def test_type_mismatch_int_column(self):
        with self.assertRaises(TypeMismatchError):
            self.db.execute("INSERT INTO users VALUES ('x', 'Ada', 36, 9.5)")

    def test_type_mismatch_text_column(self):
        with self.assertRaises(TypeMismatchError):
            self.db.execute("INSERT INTO users VALUES (1, 42, 36, 9.5)")

    def test_real_column_accepts_int_and_coerces(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9)")
        rows = self.db.execute("SELECT score FROM users")
        self.assertEqual(rows[0]["score"], 9.0)
        self.assertIsInstance(rows[0]["score"], float)

    def test_not_null_violation(self):
        with self.assertRaises(ConstraintViolationError):
            self.db.execute("INSERT INTO users VALUES (1, NULL, 36, 9.5)")

    def test_primary_key_duplicate(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5)")
        with self.assertRaises(ConstraintViolationError):
            self.db.execute("INSERT INTO users VALUES (1, 'Bob', 20, 7.0)")

    def test_primary_key_null_rejected(self):
        with self.assertRaises(ConstraintViolationError):
            self.db.execute("INSERT INTO users VALUES (NULL, 'Ada', 36, 9.5)")

    def test_multi_row_insert_is_atomic_on_bad_row(self):
        with self.assertRaises(TypeMismatchError):
            self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5), (2, 99, 20, 7.0)")
        self.assertEqual(self.db.execute("SELECT * FROM users"), [])

    def test_negative_numbers_and_string_escape(self):
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, v INT, s TEXT)")
        self.db.execute("INSERT INTO t VALUES (1, -7, 'it''s')")
        rows = self.db.execute("SELECT * FROM t")
        self.assertEqual(rows, [{"id": 1, "v": -7, "s": "it's"}])

    def test_update_with_where(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5), (2, 'Bob', 20, 7.0)")
        self.assertEqual(self.db.execute("UPDATE users SET age = 21 WHERE id = 2"), 1)
        rows = self.db.execute("SELECT age FROM users WHERE id = 2")
        self.assertEqual(rows, [{"age": 21}])

    def test_update_all_rows(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5), (2, 'Bob', 20, 7.0)")
        self.assertEqual(self.db.execute("UPDATE users SET score = 0.0"), 2)

    def test_update_from_column_expression(self):
        self.db.execute("CREATE TABLE t2 (a INT, b INT)")
        self.db.execute("INSERT INTO t2 VALUES (1, 42)")
        self.db.execute("UPDATE t2 SET a = b")
        self.assertEqual(self.db.execute("SELECT a FROM t2"), [{"a": 42}])

    def test_update_real_into_int_column_rejected(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5)")
        with self.assertRaises(TypeMismatchError):
            self.db.execute("UPDATE users SET age = score WHERE id = 1")
        rows = self.db.execute("SELECT age FROM users")
        self.assertEqual(rows[0]["age"], 36)

    def test_update_type_error(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5)")
        with self.assertRaises(TypeMismatchError):
            self.db.execute("UPDATE users SET age = 'old' WHERE id = 1")

    def test_update_pk_to_duplicate_rejected(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5), (2, 'Bob', 20, 7.0)")
        with self.assertRaises(ConstraintViolationError):
            self.db.execute("UPDATE users SET id = 1 WHERE id = 2")

    def test_delete_with_where(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5), (2, 'Bob', 20, 7.0)")
        self.assertEqual(self.db.execute("DELETE FROM users WHERE age < 30"), 1)
        rows = self.db.execute("SELECT id FROM users")
        self.assertEqual(rows, [{"id": 1}])

    def test_delete_all(self):
        self.db.execute("INSERT INTO users VALUES (1, 'Ada', 36, 9.5)")
        self.assertEqual(self.db.execute("DELETE FROM users"), 1)
        self.assertEqual(self.db.execute("SELECT * FROM users"), [])


if __name__ == "__main__":
    unittest.main()
