import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database, SQLSyntaxError, TableExistsError, TableNotFoundError  # noqa: E402


class TestDDL(unittest.TestCase):
    def setUp(self):
        self.db = Database()

    def test_create_table_and_list(self):
        self.db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT NOT NULL, score REAL)")
        self.assertEqual(self.db.table_names(), ["users"])

    def test_create_duplicate_table_raises(self):
        self.db.execute("CREATE TABLE t (id INT)")
        with self.assertRaises(TableExistsError):
            self.db.execute("CREATE TABLE t (id INT)")

    def test_create_if_not_exists_is_idempotent(self):
        self.db.execute("CREATE TABLE t (id INT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS t (id INT)")
        self.assertEqual(self.db.table_names(), ["t"])

    def test_unknown_type_raises_syntax_error_with_position(self):
        with self.assertRaises(SQLSyntaxError) as cm:
            self.db.execute("CREATE TABLE t (id BLOB)")
        self.assertIsNotNone(cm.exception.line)
        self.assertIsNotNone(cm.exception.col)

    def test_two_primary_keys_rejected(self):
        with self.assertRaises(SQLSyntaxError):
            self.db.execute("CREATE TABLE t (a INT PRIMARY KEY, b INT PRIMARY KEY)")

    def test_duplicate_column_rejected(self):
        with self.assertRaises(SQLSyntaxError):
            self.db.execute("CREATE TABLE t (a INT, a TEXT)")

    def test_drop_table(self):
        self.db.execute("CREATE TABLE t (id INT)")
        self.db.execute("DROP TABLE t")
        self.assertEqual(self.db.table_names(), [])
        with self.assertRaises(TableNotFoundError):
            self.db.execute("SELECT * FROM t")

    def test_drop_missing_table(self):
        with self.assertRaises(TableNotFoundError):
            self.db.execute("DROP TABLE nope")
        self.db.execute("DROP TABLE IF EXISTS nope")  # no error

    def test_create_index(self):
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, city TEXT)")
        self.db.execute("CREATE INDEX idx_city ON t (city)")
        self.db.execute("INSERT INTO t VALUES (1, 'Hangzhou'), (2, 'Beijing'), (3, 'Hangzhou')")
        rows = self.db.execute("SELECT id FROM t WHERE city = 'Hangzhou' ORDER BY id")
        self.assertEqual([r["id"] for r in rows], [1, 3])
        self.assertTrue(self.db.last_query_used_index)
        self.assertEqual(self.db.last_query_index_name, "idx_city")

    def test_create_index_on_missing_column(self):
        self.db.execute("CREATE TABLE t (id INT)")
        with self.assertRaises(Exception):
            self.db.execute("CREATE INDEX i1 ON t (nope)")

    def test_create_index_on_missing_table(self):
        with self.assertRaises(TableNotFoundError):
            self.db.execute("CREATE INDEX i1 ON ghost (id)")

    def test_index_not_used_without_index(self):
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, city TEXT)")
        self.db.execute("INSERT INTO t VALUES (1, 'A')")
        self.db.execute("SELECT id FROM t WHERE city = 'A'")
        self.assertFalse(self.db.last_query_used_index)

    def test_primary_key_lookup_uses_pk_index(self):
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, v TEXT)")
        self.db.execute("INSERT INTO t VALUES (1, 'a'), (2, 'b')")
        rows = self.db.execute("SELECT v FROM t WHERE id = 2")
        self.assertEqual(rows, [{"v": "b"}])
        self.assertTrue(self.db.last_query_used_index)

    def test_index_stays_correct_after_update_and_delete(self):
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, city TEXT)")
        self.db.execute("CREATE INDEX idx_city ON t (city)")
        self.db.execute("INSERT INTO t VALUES (1, 'A'), (2, 'B')")
        self.db.execute("UPDATE t SET city = 'A' WHERE id = 2")
        rows = self.db.execute("SELECT id FROM t WHERE city = 'A' ORDER BY id")
        self.assertEqual([r["id"] for r in rows], [1, 2])
        self.db.execute("DELETE FROM t WHERE id = 1")
        rows = self.db.execute("SELECT id FROM t WHERE city = 'A'")
        self.assertEqual([r["id"] for r in rows], [2])


if __name__ == "__main__":
    unittest.main()
