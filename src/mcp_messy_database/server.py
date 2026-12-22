"""MCP-style JSON-RPC 2.0 server over stdio (Model Context Protocol shape).

Implements the subset of MCP a client needs to discover and call tools:
  initialize, notifications/initialized, ping, tools/list, tools/call

Tools (all read-only):
  list_tables, describe_schema, profile_table, run_readonly_query

Guardrails for run_readonly_query: single statement, SELECT/WITH only,
write/DDL keywords rejected, result rows capped. The database connection
itself is also opened query-only (see db.py), so writes fail at two layers.

No third-party dependencies: Python standard library only.
"""
import json
import re
import sqlite3
import sys

from .db import create_database

MAX_ROWS = 100
FORBIDDEN = {
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "pragma", "attach", "detach", "vacuum", "reindex", "truncate",
    "grant", "revoke",
}


class ToolError(Exception):
    """A tool-level error, returned to the client as isError content."""


def validate_readonly_sql(sql):
    """Return cleaned SQL or raise ToolError if it is not a safe read."""
    if not isinstance(sql, str) or not sql.strip():
        raise ToolError("sql must be a non-empty string")
    cleaned = sql.strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise ToolError("multiple statements are not allowed")
    # Strip string literals before keyword scanning so 'delete' as data is fine.
    without_strings = re.sub(r"'[^']*'", "''", cleaned)
    words = re.findall(r"[A-Za-z_]+", without_strings.lower())
    if not words or words[0] not in ("select", "with"):
        raise ToolError("only SELECT (or WITH ... SELECT) queries are allowed")
    bad = FORBIDDEN.intersection(words)
    if bad:
        raise ToolError(f"forbidden keyword(s) in query: {', '.join(sorted(bad))}")
    return cleaned


class MCPServer:
    def __init__(self, conn=None):
        self.conn = conn if conn is not None else create_database()

    # ---- tools ---------------------------------------------------------
    def _table_names(self):
        rows = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [r[0] for r in rows]

    def _require_table(self, table):
        if table not in self._table_names():
            raise ToolError(
                f"unknown table {table!r}; available: {', '.join(self._table_names())}"
            )
        return table

    def list_tables(self):
        out = []
        for name in self._table_names():
            count = self.conn.execute(
                f'SELECT COUNT(*) FROM "{name}"'
            ).fetchone()[0]
            out.append({"table": name, "row_count": count})
        return {"tables": out}

    def describe_schema(self, table=None):
        names = [self._require_table(table)] if table else self._table_names()
        schema = {}
        for name in names:
            cols = self.conn.execute(f'PRAGMA table_info("{name}")').fetchall()
            schema[name] = [
                {"column": c[1], "type": c[2] or "ANY", "not_null": bool(c[3])}
                for c in cols
            ]
        return {"schema": schema}

    def profile_table(self, table):
        """Data-quality profile: nulls, distinct counts, exact duplicate rows."""
        self._require_table(table)
        cols = [c["column"] for c in self.describe_schema(table)["schema"][table]]
        total = self.conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        columns = {}
        for col in cols:
            nulls, distinct = self.conn.execute(
                f'SELECT SUM(CASE WHEN "{col}" IS NULL THEN 1 ELSE 0 END), '
                f'COUNT(DISTINCT "{col}") FROM "{table}"'
            ).fetchone()
            nulls = nulls or 0
            columns[col] = {
                "null_count": nulls,
                "null_pct": round(100.0 * nulls / total, 1) if total else 0.0,
                "distinct_count": distinct,
            }
        col_list = ", ".join(f'"{c}"' for c in cols)
        dup_groups, dup_extra = self.conn.execute(
            f"SELECT COUNT(*), COALESCE(SUM(n - 1), 0) FROM "
            f"(SELECT COUNT(*) AS n FROM \"{table}\" GROUP BY {col_list} "
            f"HAVING COUNT(*) > 1)"
        ).fetchone()
        return {
            "table": table,
            "row_count": total,
            "columns": columns,
            "exact_duplicate_groups": dup_groups,
            "exact_duplicate_extra_rows": dup_extra,
        }

    def run_readonly_query(self, sql, limit=MAX_ROWS):
        cleaned = validate_readonly_sql(sql)
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            raise ToolError("limit must be an integer")
        limit = max(1, min(limit, MAX_ROWS))
        try:
            cur = self.conn.execute(
                f"SELECT * FROM ({cleaned}) LIMIT ?", (limit + 1,)
            )
        except sqlite3.Error as exc:
            raise ToolError(f"query failed: {exc}")
        columns = [d[0] for d in cur.description]
        rows = [dict(zip(columns, r)) for r in cur.fetchall()]
        truncated = len(rows) > limit
        return {
            "columns": columns,
            "rows": rows[:limit],
            "row_count": min(len(rows), limit),
            "truncated": truncated,
            "limit": limit,
        }

    # ---- MCP / JSON-RPC ------------------------------------------------
    TOOLS = [
        {
            "name": "list_tables",
            "description": "List tables in the messy database with row counts.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "describe_schema",
            "description": "Describe columns/types for one table, or all tables.",
            "inputSchema": {
                "type": "object",
                "properties": {"table": {"type": "string"}},
            },
        },
        {
            "name": "profile_table",
            "description": "Profile data quality: nulls, distinct counts, duplicate rows.",
            "inputSchema": {
                "type": "object",
                "properties": {"table": {"type": "string"}},
                "required": ["table"],
            },
        },
        {
            "name": "run_readonly_query",
            "description": "Run a single read-only SELECT query (row-capped). Writes/DDL are rejected.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS},
                },
                "required": ["sql"],
            },
        },
    ]

    def call_tool(self, name, arguments=None):
        arguments = arguments or {}
        dispatch = {
            "list_tables": lambda: self.list_tables(),
            "describe_schema": lambda: self.describe_schema(arguments.get("table")),
            "profile_table": lambda: self.profile_table(arguments.get("table")),
            "run_readonly_query": lambda: self.run_readonly_query(
                arguments.get("sql"), arguments.get("limit", MAX_ROWS)
            ),
        }
        if name not in dispatch:
            raise ToolError(f"unknown tool {name!r}")
        return dispatch[name]()

    def handle(self, request):
        """Handle one JSON-RPC request dict; return response dict or None."""
        method = request.get("method")
        req_id = request.get("id")
        params = request.get("params") or {}

        def ok(result):
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        def err(code, message):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": code, "message": message},
            }

        if method == "initialize":
            return ok({
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mcp-messy-database", "version": "0.1.0"},
            })
        if method in ("notifications/initialized", "notifications/cancelled"):
            return None  # notifications get no response
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": self.TOOLS})
        if method == "tools/call":
            try:
                result = self.call_tool(params.get("name"), params.get("arguments"))
            except ToolError as exc:
                return ok({
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                })
            return ok({
                "content": [{"type": "text", "text": json.dumps(result, indent=2)}],
                "isError": False,
            })
        return err(-32601, f"method not found: {method}")

    def serve_stdio(self, stdin=None, stdout=None):
        stdin = stdin or sys.stdin
        stdout = stdout or sys.stdout
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError:
                response = {
                    "jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": "parse error"},
                }
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()
                continue
            response = self.handle(request)
            if response is not None:
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()


def main():
    MCPServer().serve_stdio()


if __name__ == "__main__":
    main()
