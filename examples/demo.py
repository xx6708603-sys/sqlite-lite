"""sqlite-lite demo: DDL, DML, JOIN, GROUP BY, index, transaction, persistence.

Run:  python3 examples/demo.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sqlite_lite import Database  # noqa: E402


def show(title, rows):
    print(f"--- {title} ---")
    for row in rows:
        print(row)
    print()


def main() -> None:
    db = Database()
    db.execute("CREATE TABLE users (id INT PRIMARY KEY, name TEXT NOT NULL, city TEXT, age INT)")
    db.execute("CREATE TABLE orders (oid INT PRIMARY KEY, uid INT, amount REAL)")
    print("Inserted users:", db.execute(
        "INSERT INTO users VALUES (1, 'Ada', 'Hangzhou', 36), (2, 'Bob', 'Beijing', 20), "
        "(3, 'Cid', 'Hangzhou', 25), (4, 'Dee', 'Shanghai', 20)"
    ))
    print("Inserted orders:", db.execute(
        "INSERT INTO orders VALUES (10, 1, 5.0), (11, 1, 2.5), (12, 2, 9.0)"
    ))
    print()

    show("Adults in Hangzhou (WHERE + AND + ORDER BY)",
         db.execute("SELECT name, age FROM users WHERE city = 'Hangzhou' AND age >= 25 ORDER BY age DESC"))

    show("Orders per user (INNER JOIN)",
         db.execute("SELECT users.name, orders.oid, orders.amount FROM users "
                    "INNER JOIN orders ON users.id = orders.uid ORDER BY orders.oid"))

    show("Revenue per user (JOIN + GROUP BY + SUM)",
         db.execute("SELECT users.name, SUM(orders.amount) AS total FROM users "
                    "INNER JOIN orders ON users.id = orders.uid GROUP BY users.name ORDER BY total DESC"))

    show("Users per city (GROUP BY + COUNT + AVG)",
         db.execute("SELECT city, COUNT(*) AS n, AVG(age) AS avg_age FROM users GROUP BY city ORDER BY city"))

    db.execute("CREATE INDEX idx_city ON users (city)")
    rows = db.execute("SELECT name FROM users WHERE city = 'Hangzhou' ORDER BY id")
    show("Indexed lookup: city = 'Hangzhou'", rows)
    print("Used index:", db.last_query_used_index, "| index name:", db.last_query_index_name)
    print()

    db.execute("BEGIN")
    db.execute("INSERT INTO users VALUES (5, 'Eli', 'Beijing', 40)")
    db.execute("ROLLBACK")
    show("After ROLLBACK the tentative row is gone",
         db.execute("SELECT COUNT(*) AS users FROM users"))

    print("Updated:", db.execute("UPDATE users SET age = 21 WHERE id = 2"))
    print("Deleted:", db.execute("DELETE FROM users WHERE id = 4"))
    show("Final users", db.execute("SELECT * FROM users ORDER BY id LIMIT 2 OFFSET 1"))

    # Persistence: write to a temp file, reopen, read back.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "demo.db.json")
        fdb = Database(path)
        fdb.execute("CREATE TABLE notes (id INT PRIMARY KEY, body TEXT)")
        fdb.execute("INSERT INTO notes VALUES (1, 'persisted!')")
        fdb.close()
        reopened = Database(path)
        show("Reopened from disk", reopened.execute("SELECT * FROM notes"))
        reopened.close()


if __name__ == "__main__":
    main()
