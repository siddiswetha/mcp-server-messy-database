import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from mcp_messy_database import MCPServer, ToolError, validate_readonly_sql  # noqa: E402


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = MCPServer()

    def call(self, method, params=None):
        return self.server.handle(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        )

    def test_initialize(self):
        resp = self.call("initialize")
        self.assertEqual(resp["result"]["serverInfo"]["name"], "mcp-messy-database")
        self.assertIn("tools", resp["result"]["capabilities"])

    def test_notification_gets_no_response(self):
        self.assertIsNone(self.call("notifications/initialized"))

    def test_tools_list_has_four_tools(self):
        names = [t["name"] for t in self.call("tools/list")["result"]["tools"]]
        self.assertEqual(
            names,
            ["list_tables", "describe_schema", "profile_table", "run_readonly_query"],
        )

    def test_unknown_method(self):
        self.assertEqual(self.call("nope/nope")["error"]["code"], -32601)

    def test_tools_call_round_trip(self):
        resp = self.call("tools/call", {"name": "list_tables", "arguments": {}})
        payload = json.loads(resp["result"]["content"][0]["text"])
        tables = {t["table"]: t["row_count"] for t in payload["tables"]}
        self.assertEqual(tables["orders_messy"], 9)
        self.assertFalse(resp["result"]["isError"])

    def test_unknown_tool_is_tool_error(self):
        resp = self.call("tools/call", {"name": "drop_everything", "arguments": {}})
        self.assertTrue(resp["result"]["isError"])


class GuardrailTests(unittest.TestCase):
    def setUp(self):
        self.server = MCPServer()

    def test_writes_and_ddl_rejected(self):
        for sql in [
            "DELETE FROM orders_messy",
            "UPDATE orders_messy SET STATUS='x'",
            "INSERT INTO orders_messy VALUES (1,2,3,4,5,6)",
            "DROP TABLE orders_messy",
            "ALTER TABLE orders_messy ADD COLUMN x TEXT",
            "PRAGMA table_info(orders_messy)",
        ]:
            with self.assertRaises(ToolError, msg=sql):
                self.server.run_readonly_query(sql)

    def test_multi_statement_rejected(self):
        with self.assertRaises(ToolError):
            validate_readonly_sql("SELECT 1; SELECT 2")

    def test_keyword_inside_string_literal_allowed(self):
        result = self.server.run_readonly_query(
            "SELECT COUNT(*) AS n FROM orders_messy WHERE STATUS = 'delete'"
        )
        self.assertEqual(result["rows"][0]["n"], 0)

    def test_row_limit_enforced(self):
        result = self.server.run_readonly_query(
            "SELECT * FROM orders_messy", limit=3
        )
        self.assertEqual(result["row_count"], 3)
        self.assertTrue(result["truncated"])

    def test_with_select_allowed(self):
        result = self.server.run_readonly_query(
            "WITH shipped AS (SELECT * FROM orders_messy WHERE lower(STATUS)='shipped') "
            "SELECT COUNT(*) AS n FROM shipped"
        )
        self.assertEqual(result["rows"][0]["n"], 5)


class ProfilingTests(unittest.TestCase):
    def setUp(self):
        self.server = MCPServer()

    def test_profile_finds_nulls_and_duplicates(self):
        profile = self.server.profile_table("orders_messy")
        self.assertEqual(profile["row_count"], 9)
        self.assertEqual(profile["columns"]["amt_usd"]["null_count"], 1)
        self.assertEqual(profile["exact_duplicate_groups"], 1)
        self.assertEqual(profile["exact_duplicate_extra_rows"], 1)

    def test_describe_schema_all_tables(self):
        schema = self.server.describe_schema()["schema"]
        self.assertEqual(
            set(schema), {"Customers_RAW", "orders_messy", "product_catalog"}
        )
        cols = [c["column"] for c in schema["Customers_RAW"]]
        self.assertIn("CustID", cols)  # inconsistent naming is preserved

    def test_unknown_table_rejected(self):
        with self.assertRaises(ToolError):
            self.server.profile_table("users; DROP TABLE x")


if __name__ == "__main__":
    unittest.main()
