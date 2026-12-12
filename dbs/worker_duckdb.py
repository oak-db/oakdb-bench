"""Runs DuckDB for duckdb.py, in a virtualenv with the version measured.

It opens the database file it's given, then reads one JSON command per line, and answers each with
one JSON line.
"""

import json
import sys

import duckdb

connection = duckdb.connect(sys.argv[1])

# One command per line, until duckdb.py closes the input.
for line in sys.stdin:
    request = json.loads(line)
    try:
        if request["command"] == "version":
            result = connection.execute("SELECT version()").fetchone()[0]
        elif request["command"] == "execute":
            connection.execute(request["sql"])
            result = None
        else:  # a query: all its rows are fetched, and their count sent back
            result = len(connection.execute(request["sql"]).fetchall())
        answer = {"result": result}
    except Exception as e:  # sent back, to fail the step and not the worker
        answer = {"error": f"{type(e).__name__}: {e}"}
    print(json.dumps(answer), flush=True)
