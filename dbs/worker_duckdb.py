"""Runs DuckDB for duckdb.py, in a virtualenv with the version measured.

It opens the database file it's given, then reads pickled commands, and answers each the same way.
"""

import pickle
import sys

import duckdb

connection = duckdb.connect(sys.argv[1])

# One command at a time, until duckdb.py closes the input.
while True:
    try:
        request = pickle.load(sys.stdin.buffer)
    except EOFError:
        break
    try:
        if request["command"] == "version":
            result = connection.execute("SELECT version()").fetchone()[0]
        elif request["command"] == "execute":
            connection.execute(request["sql"])
            result = None
        else:  # a query: all its rows are sent back
            result = connection.execute(request["sql"]).fetchall()
        answer = {"result": result}
    except Exception as e:  # sent back, to fail the step and not the worker
        answer = {"error": f"{type(e).__name__}: {e}"}
    pickle.dump(answer, sys.stdout.buffer)
    sys.stdout.buffer.flush()
