"""Demo: drive the MCP server with JSON-RPC messages, like a real client."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from mcp_messy_database import MCPServer  # noqa: E402


def rpc(server, method, params=None, req_id=1):
    resp = server.handle(
        {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
    )
    print(f"\n>>> {method} {json.dumps(params or {})}")
    print(json.dumps(resp, indent=2)[:1600])
    return resp


def main():
    server = MCPServer()
    rpc(server, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})
    rpc(server, "tools/list")
    rpc(server, "tools/call", {"name": "list_tables", "arguments": {}})
    rpc(server, "tools/call",
        {"name": "profile_table", "arguments": {"table": "orders_messy"}})
    rpc(server, "tools/call", {
        "name": "run_readonly_query",
        "arguments": {
            "sql": "SELECT STATUS, COUNT(*) AS n FROM orders_messy GROUP BY STATUS",
        },
    })
    print("\n--- guardrail: a write attempt must be rejected ---")
    rpc(server, "tools/call", {
        "name": "run_readonly_query",
        "arguments": {"sql": "DELETE FROM orders_messy WHERE order_id = 101"},
    })


if __name__ == "__main__":
    main()
