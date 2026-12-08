import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database  # noqa: E402


class TestPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "db.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_data_survives_reopen(self):
        db = Database(self.path)
        db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT, score REAL)")
        db.execute("INSERT INTO users VALUES (1, 'Ada', 9.5), (2, 'Bob', NULL)")
        db.close()

        db2 = Database(self.path)
        rows = db2.execute("SELECT * FROM users ORDER BY id")
        self.assertEqual(
            rows,
            [{"id": 1, "name": "Ada", "score": 9.5}, {"id": 2, "name": "Bob", "score": None}],
        )
        db2.close()

    def test_schema_and_constraints_survive_reopen(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT PRIMARY KEY, v TEXT NOT NULL)")
        db.execute("INSERT INTO t VALUES (1, 'a')")
        db.close()

        db2 = Database(self.path)
        with self.assertRaises(Exception):
            db2.execute("INSERT INTO t VALUES (1, 'dup')")
        with self.assertRaises(Exception):
            db2.execute("INSERT INTO t VALUES (2, NULL)")
        with self.assertRaises(Exception):
            db2.execute("INSERT INTO t VALUES ('x', 'a')")
        db2.close()

    def test_index_survives_reopen(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT PRIMARY KEY, city TEXT)")
        db.execute("CREATE INDEX idx_city ON t (city)")
        db.execute("INSERT INTO t VALUES (1, 'HZ'), (2, 'BJ')")
        db.close()

        db2 = Database(self.path)
        rows = db2.execute("SELECT id FROM t WHERE city = 'BJ'")
        self.assertEqual(rows, [{"id": 2}])
        self.assertTrue(db2.last_query_used_index)
        self.assertEqual(db2.last_query_index_name, "idx_city")
        db2.close()

    def test_rolled_back_transaction_not_persisted(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT PRIMARY KEY)")
        db.execute("BEGIN")
        db.execute("INSERT INTO t VALUES (1)")
        db.execute("ROLLBACK")
        db.close()

        db2 = Database(self.path)
        self.assertEqual(db2.execute("SELECT * FROM t"), [])
        db2.close()

    def test_committed_transaction_persisted(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT PRIMARY KEY)")
        db.execute("BEGIN")
        db.execute("INSERT INTO t VALUES (1)")
        db.execute("COMMIT")
        db.close()

        db2 = Database(self.path)
        self.assertEqual(db2.execute("SELECT * FROM t"), [{"id": 1}])
        db2.close()

    def test_updates_and_deletes_persist(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT PRIMARY KEY, v INT)")
        db.execute("INSERT INTO t VALUES (1, 10), (2, 20)")
        db.execute("UPDATE t SET v = 99 WHERE id = 2")
        db.execute("DELETE FROM t WHERE id = 1")
        db.close()

        db2 = Database(self.path)
        self.assertEqual(db2.execute("SELECT * FROM t"), [{"id": 2, "v": 99}])
        db2.close()

    def test_unicode_round_trip(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT PRIMARY KEY, s TEXT)")
        db.execute("INSERT INTO t VALUES (1, '杭州你好')")
        db.close()
        db2 = Database(self.path)
        self.assertEqual(db2.execute("SELECT s FROM t"), [{"s": "杭州你好"}])
        db2.close()

    def test_context_manager(self):
        with Database(self.path) as db:
            db.execute("CREATE TABLE t (id INT)")
            db.execute("INSERT INTO t VALUES (7)")
        with Database(self.path) as db:
            self.assertEqual(db.execute("SELECT * FROM t"), [{"id": 7}])

    def test_close_with_open_transaction_rolls_back(self):
        db = Database(self.path)
        db.execute("CREATE TABLE t (id INT)")
        db.execute("BEGIN")
        db.execute("INSERT INTO t VALUES (1)")
        db.close()
        db2 = Database(self.path)
        self.assertEqual(db2.execute("SELECT * FROM t"), [])
        db2.close()


if __name__ == "__main__":
    unittest.main()
