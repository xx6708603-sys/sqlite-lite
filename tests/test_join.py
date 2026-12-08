import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import ColumnNotFoundError, Database  # noqa: E402


class TestJoin(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT)")
        self.db.execute("CREATE TABLE orders (oid INT PRIMARY KEY, uid INT, amount REAL)")
        self.db.execute("INSERT INTO users VALUES (1, 'Ada'), (2, 'Bob'), (3, 'Cid')")
        self.db.execute("INSERT INTO orders VALUES (10, 1, 5.0), (11, 1, 2.5), (12, 2, 9.0), (13, 99, 1.0)")

    def test_inner_join_basic(self):
        rows = self.db.execute(
            "SELECT users.name, orders.oid FROM users "
            "INNER JOIN orders ON users.id = orders.uid ORDER BY orders.oid"
        )
        self.assertEqual(
            rows,
            [{"name": "Ada", "oid": 10}, {"name": "Ada", "oid": 11}, {"name": "Bob", "oid": 12}],
        )

    def test_join_keyword_without_inner(self):
        rows = self.db.execute(
            "SELECT users.name, orders.amount FROM users JOIN orders ON users.id = orders.uid "
            "ORDER BY orders.amount"
        )
        self.assertEqual([r["amount"] for r in rows], [2.5, 5.0, 9.0])

    def test_join_excludes_unmatched_both_sides(self):
        rows = self.db.execute(
            "SELECT users.name FROM users INNER JOIN orders ON users.id = orders.uid"
        )
        names = [r["name"] for r in rows]
        self.assertNotIn("Cid", names)  # user without orders
        self.assertEqual(len(names), 3)  # order 13 (uid=99) unmatched

    def test_join_with_where_and_order(self):
        rows = self.db.execute(
            "SELECT users.name, orders.amount FROM users "
            "INNER JOIN orders ON users.id = orders.uid "
            "WHERE orders.amount > 4.0 ORDER BY orders.amount DESC"
        )
        self.assertEqual(rows, [{"name": "Bob", "amount": 9.0}, {"name": "Ada", "amount": 5.0}])

    def test_join_on_reversed_operands(self):
        rows = self.db.execute(
            "SELECT orders.oid FROM users INNER JOIN orders ON orders.uid = users.id ORDER BY orders.oid"
        )
        self.assertEqual([r["oid"] for r in rows], [10, 11, 12])

    def test_join_ambiguous_column_raises(self):
        self.db.execute("CREATE TABLE t2 (id INT, x TEXT)")
        with self.assertRaises(ColumnNotFoundError):
            self.db.execute("SELECT id FROM users INNER JOIN t2 ON users.id = t2.id")

    def test_three_way_join(self):
        self.db.execute("CREATE TABLE items (oid INT, sku TEXT)")
        self.db.execute("INSERT INTO items VALUES (10, 'A'), (10, 'B'), (12, 'C')")
        rows = self.db.execute(
            "SELECT users.name, items.sku FROM users "
            "INNER JOIN orders ON users.id = orders.uid "
            "INNER JOIN items ON orders.oid = items.oid ORDER BY items.sku"
        )
        self.assertEqual(
            rows,
            [{"name": "Ada", "sku": "A"}, {"name": "Ada", "sku": "B"}, {"name": "Bob", "sku": "C"}],
        )

    def test_join_with_aggregate_group_by(self):
        rows = self.db.execute(
            "SELECT users.name, SUM(orders.amount) AS total FROM users "
            "INNER JOIN orders ON users.id = orders.uid "
            "GROUP BY users.name ORDER BY total DESC"
        )
        self.assertEqual(rows, [{"name": "Bob", "total": 9.0}, {"name": "Ada", "total": 7.5}])

    def test_join_missing_table_raises(self):
        with self.assertRaises(Exception):
            self.db.execute("SELECT * FROM users INNER JOIN ghost ON users.id = ghost.id")


if __name__ == "__main__":
    unittest.main()
