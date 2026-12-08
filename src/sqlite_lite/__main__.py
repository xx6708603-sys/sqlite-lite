"""Tiny REPL: python -m sqlite_lite [dbfile]"""
import sys

from . import Database
from .errors import SQLError


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else None
    db = Database(path)
    print("sqlite-lite REPL — type SQL, end with ';'. Ctrl-D to exit.")
    buf = ""
    try:
        while True:
            try:
                line = input("sql> " if not buf else "...> ")
            except EOFError:
                print()
                break
            buf += " " + line
            if ";" in line:
                stmt, buf = buf, ""
                try:
                    result = db.execute(stmt)
                except SQLError as e:
                    print(f"Error: {e}")
                    continue
                if isinstance(result, list):
                    for row in result:
                        print(row)
                    print(f"({len(result)} rows)")
                elif isinstance(result, int):
                    print(f"({result} rows affected)")
                else:
                    print("ok")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
