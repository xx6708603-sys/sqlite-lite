"""Randomized model-based test (engine vs plain dict oracle) + stress test."""
import os
import random
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database  # noqa: E402


class TestRandomModel(unittest.TestCase):
    def test_random_operations_match_dict_model(self):
        rng = random.Random(20261208)
        db = Database()
        db.execute("CREATE TABLE kv (id INT PRIMARY KEY, val INT, tag TEXT)")
        db.execute("CREATE INDEX idx_tag ON kv (tag)")
        model: dict[int, tuple[int, str]] = {}
        tags = ["a", "b", "c"]

        for step in range(600):
            op = rng.choice(["insert", "insert", "update", "delete", "query"])
            key = rng.randint(1, 40)
            if op == "insert":
                val = rng.randint(-100, 100)
                tag = rng.choice(tags)
                if key in model:
                    with self.assertRaises(Exception):
                        db.execute(f"INSERT INTO kv VALUES ({key}, {val}, '{tag}')")
                else:
                    db.execute(f"INSERT INTO kv VALUES ({key}, {val}, '{tag}')")
                    model[key] = (val, tag)
            elif op == "update":
                val = rng.randint(-100, 100)
                n = db.execute(f"UPDATE kv SET val = {val} WHERE id = {key}")
                if key in model:
                    self.assertEqual(n, 1)
                    model[key] = (val, model[key][1])
                else:
                    self.assertEqual(n, 0)
            elif op == "delete":
                n = db.execute(f"DELETE FROM kv WHERE id = {key}")
                if key in model:
                    self.assertEqual(n, 1)
                    del model[key]
                else:
                    self.assertEqual(n, 0)
            else:  # query: full scan + indexed tag query + aggregate
                rows = db.execute("SELECT * FROM kv ORDER BY id")
                expected = [{"id": k, "val": v, "tag": t} for k, (v, t) in sorted(model.items())]
                self.assertEqual(rows, expected, f"mismatch at step {step}")
                tag = rng.choice(tags)
                rows = db.execute(f"SELECT id FROM kv WHERE tag = '{tag}' ORDER BY id")
                self.assertTrue(db.last_query_used_index)
                self.assertEqual(
                    [r["id"] for r in rows],
                    sorted(k for k, (_, t) in model.items() if t == tag),
                )
                agg = db.execute("SELECT COUNT(*) AS n, SUM(val) AS s FROM kv")[0]
                self.assertEqual(agg["n"], len(model))
                self.assertEqual(agg["s"], sum(v for v, _ in model.values()) if model else None)

        # final group-by check against the model
        rows = db.execute("SELECT tag, COUNT(*) AS n FROM kv GROUP BY tag ORDER BY tag")
        expected = [
            {"tag": t, "n": sum(1 for _, tt in model.values() if tt == t)}
            for t in sorted({t for _, t in model.values()})
        ]
        self.assertEqual(rows, expected)


class TestStress(unittest.TestCase):
    def test_1000_row_insert_and_query(self):
        db = Database()
        db.execute("CREATE TABLE big (id INT PRIMARY KEY, grp INT, payload TEXT, val REAL)")
        db.execute("CREATE INDEX idx_grp ON big (grp)")
        start = time.perf_counter()
        # 10 batches of 100 rows via multi-row INSERT
        for batch in range(10):
            values = ", ".join(
                f"({batch * 100 + i}, {(batch * 100 + i) % 10}, 'row-{batch * 100 + i}', {(batch * 100 + i) * 0.5})"
                for i in range(100)
            )
            db.execute(f"INSERT INTO big VALUES {values}")
        insert_s = time.perf_counter() - start
        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM big"), [{"n": 1000}])

        start = time.perf_counter()
        rows = db.execute("SELECT id FROM big WHERE grp = 7 ORDER BY id")
        query_s = time.perf_counter() - start
        self.assertTrue(db.last_query_used_index)
        self.assertEqual(len(rows), 100)
        self.assertEqual(rows[0]["id"], 7)
        self.assertEqual(rows[-1]["id"], 997)

        agg = db.execute("SELECT grp, SUM(val) AS s FROM big GROUP BY grp ORDER BY grp")
        self.assertEqual(len(agg), 10)
        total = db.execute("SELECT SUM(val) AS s FROM big")[0]["s"]
        self.assertAlmostEqual(total, sum(i * 0.5 for i in range(1000)))

        top = db.execute("SELECT id FROM big ORDER BY val DESC LIMIT 3")
        self.assertEqual([r["id"] for r in top], [999, 998, 997])

        # generous ceilings: this asserts "fast enough", not a benchmark record
        self.assertLess(insert_s, 10.0)
        self.assertLess(query_s, 5.0)

    def test_persistence_at_scale(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "big.json")
            db = Database(path)
            db.execute("CREATE TABLE big (id INT PRIMARY KEY, v INT)")
            values = ", ".join(f"({i}, {i * 2})" for i in range(500))
            db.execute(f"INSERT INTO big VALUES {values}")
            db.close()
            db2 = Database(path)
            self.assertEqual(db2.execute("SELECT SUM(v) AS s FROM big"), [{"s": sum(i * 2 for i in range(500))}])
            db2.close()


if __name__ == "__main__":
    unittest.main()
