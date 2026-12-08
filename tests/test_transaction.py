import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database, TransactionError  # noqa: E402


class TestTransaction(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.execute("CREATE TABLE t (id INT PRIMARY KEY, v TEXT)")
        self.db.execute("INSERT INTO t VALUES (1, 'one')")

    def values(self):
        return [(r["id"], r["v"]) for r in self.db.execute("SELECT * FROM t ORDER BY id")]

    def test_commit_persists_changes(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO t VALUES (2, 'two')")
        self.db.execute("COMMIT")
        self.assertEqual(self.values(), [(1, "one"), (2, "two")])

    def test_rollback_undoes_insert_update_delete(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO t VALUES (2, 'two')")
        self.db.execute("UPDATE t SET v = 'ONE' WHERE id = 1")
        self.db.execute("DELETE FROM t WHERE id = 1")
        self.db.execute("ROLLBACK")
        self.assertEqual(self.values(), [(1, "one")])

    def test_rollback_undoes_ddl_and_index(self):
        self.db.execute("BEGIN")
        self.db.execute("CREATE TABLE extra (id INT)")
        self.db.execute("CREATE INDEX idx_v ON t (v)")
        self.db.execute("ROLLBACK")
        self.assertEqual(self.db.table_names(), ["t"])
        self.db.execute("SELECT id FROM t WHERE v = 'one'")
        self.assertFalse(self.db.last_query_used_index)

    def test_uncommitted_visible_inside_transaction(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO t VALUES (2, 'two')")
        self.assertEqual(self.values(), [(1, "one"), (2, "two")])
        self.db.execute("ROLLBACK")

    def test_nested_begin_rejected(self):
        self.db.execute("BEGIN")
        with self.assertRaises(TransactionError):
            self.db.execute("BEGIN")
        self.db.execute("ROLLBACK")

    def test_commit_without_begin_rejected(self):
        with self.assertRaises(TransactionError):
            self.db.execute("COMMIT")

    def test_rollback_without_begin_rejected(self):
        with self.assertRaises(TransactionError):
            self.db.execute("ROLLBACK")

    def test_in_transaction_flag(self):
        self.assertFalse(self.db.in_transaction)
        self.db.execute("BEGIN")
        self.assertTrue(self.db.in_transaction)
        self.db.execute("COMMIT")
        self.assertFalse(self.db.in_transaction)

    def test_failed_statement_inside_transaction_can_still_commit(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO t VALUES (2, 'two')")
        with self.assertRaises(Exception):
            self.db.execute("INSERT INTO t VALUES (2, 'dup')")
        self.db.execute("COMMIT")
        self.assertEqual(self.values(), [(1, "one"), (2, "two")])


if __name__ == "__main__":
    unittest.main()
