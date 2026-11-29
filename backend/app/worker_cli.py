"""Child entry point for the execution worker (run via `python -m app.worker_cli`).

Reads one JSON request {path, sql, mem} on stdin, runs the SQL against a read-only
DuckDB with a memory limit, applies the result caps, and writes one JSON result on
stdout. Imports nothing heavy, so it starts fast and stays isolated from the server.
"""

import json
import sys

ROW_CAP = 1000
COL_CAP = 100
BYTE_CAP = 1024 * 1024


def main() -> None:
    req = json.loads(sys.stdin.read())
    con = None
    try:
        import duckdb

        con = duckdb.connect(req["path"], read_only=True)
        con.execute(f"SET memory_limit='{req['mem']}'")
        con.execute("SET threads=1")
        cur = con.execute(req["sql"])
        columns = [c[0] for c in cur.description]
        if len(columns) > COL_CAP:
            sys.stdout.write(json.dumps({"error": "too_many_columns"}))
            return
        rows = cur.fetchmany(ROW_CAP + 1)
        if len(rows) > ROW_CAP:
            sys.stdout.write(json.dumps({"error": "too_many_rows"}))
            return
        payload = {"columns": columns, "rows": [list(r) for r in rows]}
        encoded = json.dumps(payload, default=str)
        if len(encoded.encode("utf-8")) > BYTE_CAP:
            sys.stdout.write(json.dumps({"error": "result_too_large"}))
            return
        sys.stdout.write(json.dumps({"ok": payload}, default=str))
    except Exception as e:  # noqa: BLE001 - bounded message only, never a stack
        sys.stdout.write(json.dumps({"error": "exec", "detail": str(e)[:300]}))
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
