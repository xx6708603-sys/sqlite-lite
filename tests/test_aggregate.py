import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database, SQLError, TypeMismatchError  # noqa: E402


class TestAggregate(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.execute("CREATE TABLE sales (id INT PRIMARY KEY, city TEXT, amount REAL, qty INT)")
        self.db.execute(
            "INSERT INTO sales VALUES "
            "(1, 'HZ', 10.0, 2), (2, 'HZ', 30.0, 3), (3, 'BJ', 20.0, 1), "
            "(4, 'BJ', NULL, 4), (5, 'SH', 5.0, NULL)"
        )

    def test_count_star_and_count_column(self):
        rows = self.db.execute("SELECT COUNT(*) AS n, COUNT(amount) AS na FROM sales")
        self.assertEqual(rows, [{"n": 5, "na": 4}])

    def test_sum_avg_min_max(self):
        rows = self.db.execute(
            "SELECT SUM(amount) AS s, AVG(amount) AS a, MIN(amount) AS lo, MAX(amount) AS hi FROM sales"
        )
        self.assertEqual(rows[0]["s"], 65.0)
        self.assertAlmostEqual(rows[0]["a"], 16.25)
        self.assertEqual(rows[0]["lo"], 5.0)
        self.assertEqual(rows[0]["hi"], 30.0)

    def test_aggregate_default_names(self):
        rows = self.db.execute("SELECT COUNT(*), SUM(qty) FROM sales")
        self.assertEqual(rows[0]["COUNT(*)"], 5)
        self.assertEqual(rows[0]["SUM(qty)"], 10)

    def test_group_by(self):
        rows = self.db.execute(
            "SELECT city, COUNT(*) AS n, SUM(amount) AS s FROM sales GROUP BY city ORDER BY city"
        )
        self.assertEqual(
            rows,
            [
                {"city": "BJ", "n": 2, "s": 20.0},
                {"city": "HZ", "n": 2, "s": 40.0},
                {"city": "SH", "n": 1, "s": 5.0},
            ],
        )

    def test_group_by_with_where(self):
        rows = self.db.execute(
            "SELECT city, AVG(qty) AS a FROM sales WHERE qty > 1 GROUP BY city ORDER BY city"
        )
        self.assertEqual(rows, [{"city": "BJ", "a": 4.0}, {"city": "HZ", "a": 2.5}])

    def test_group_by_order_by_aggregate_alias(self):
        rows = self.db.execute(
            "SELECT city, SUM(amount) AS s FROM sales GROUP BY city ORDER BY s DESC"
        )
        self.assertEqual([r["city"] for r in rows], ["HZ", "BJ", "SH"])

    def test_aggregate_on_empty_table(self):
        self.db.execute("CREATE TABLE empty_t (id INT, v REAL)")
        rows = self.db.execute("SELECT COUNT(*) AS n, SUM(v) AS s, AVG(v) AS a FROM empty_t")
        self.assertEqual(rows, [{"n": 0, "s": None, "a": None}])

    def test_group_by_on_empty_table(self):
        self.db.execute("CREATE TABLE empty_t (id INT, v REAL)")
        self.assertEqual(self.db.execute("SELECT v, COUNT(*) AS n FROM empty_t GROUP BY v"), [])

    def test_non_grouped_column_rejected(self):
        with self.assertRaises(SQLError):
            self.db.execute("SELECT city, qty, COUNT(*) AS n FROM sales GROUP BY city")

    def test_sum_over_text_rejected(self):
        with self.assertRaises(TypeMismatchError):
            self.db.execute("SELECT SUM(city) AS s FROM sales")

    def test_min_max_over_text(self):
        rows = self.db.execute("SELECT MIN(city) AS lo, MAX(city) AS hi FROM sales")
        self.assertEqual(rows, [{"lo": "BJ", "hi": "SH"}])

    def test_group_by_multiple_columns(self):
        self.db.execute("CREATE TABLE t (a TEXT, b TEXT, v INT)")
        self.db.execute("INSERT INTO t VALUES ('x','p',1),('x','p',2),('x','q',5),('y','p',7)")
        rows = self.db.execute(
            "SELECT a, b, SUM(v) AS s FROM t GROUP BY a, b ORDER BY a, b"
        )
        self.assertEqual(
            rows,
            [{"a": "x", "b": "p", "s": 3}, {"a": "x", "b": "q", "s": 5}, {"a": "y", "b": "p", "s": 7}],
        )


if __name__ == "__main__":
    unittest.main()
