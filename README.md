# MCP Server on a Messy Database

A Model Context Protocol (MCP)-style server, speaking JSON-RPC 2.0 over
stdio, that lets an AI client explore and query a deliberately messy
SQLite database — safely, read-only.

Personal project by Swetha Siddi. Synthetic data, generated in code.
Not a production system. Python 3 standard library only — no pip
installs, no API keys.

## Why a messy database?

Real databases rarely have clean schemas. The seeded database has:

- Inconsistent column names for the same concept (`CustID` vs `Cust_ID`)
- Mixed date formats (`2024-01-15`, `15/02/2024`, `Mar 5, 2024`)
- Amounts stored as text (`"$120.50"`, `"89.99"`, `NULL`)
- Exact duplicate rows, orphan foreign keys, inconsistent casing
  (`shipped` / `SHIPPED`, `India` / `india`)

An agent that can profile this before querying it makes far fewer
silent mistakes than one that assumes a clean schema.

## Architecture

```
AI client ──JSON-RPC 2.0 / stdio──► MCPServer.handle()
                                       ├─ initialize / ping
                                       ├─ tools/list
                                       └─ tools/call
                                            ├─ list_tables
                                            ├─ describe_schema
                                            ├─ profile_table      (nulls, distinct, duplicates)
                                            └─ run_readonly_query (guardrailed SELECT)
                                                  │
                                            SQLite (query_only connection)
```

Guardrails on `run_readonly_query`, enforced in two layers:

1. **Validator** — single statement only; must start with `SELECT`/`WITH`;
   write/DDL keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`,
   `PRAGMA`, …) rejected; results capped at 100 rows. Keywords inside
   string literals are not false-flagged.
2. **Connection** — SQLite is opened with `PRAGMA query_only = ON`, so
   writes fail at the database layer even if the validator were bypassed.

## Run the demo

```bash
python3 demo.py
```

Drives the server with real JSON-RPC messages: `initialize`,
`tools/list`, `list_tables`, `profile_table`, a grouped query, and a
`DELETE` attempt that is rejected.

To run the server itself (e.g. from an MCP client config):

```bash
PYTHONPATH=src python3 -m mcp_messy_database.server
```

## Run the tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Measured results (actual runs, 2026-12-18)

- **14/14 unit tests pass** (protocol, guardrails, profiling).
- Demo profile of `orders_messy` (9 rows): `amt_usd` 1 null (11.1%),
  `order_date` 1 null (11.1%), 1 exact-duplicate group (1 extra row),
  5 distinct `STATUS` values for what is really 4 statuses (`shipped`
  vs `SHIPPED` counted separately — the mess, surfaced honestly).
- Tables seeded: `Customers_RAW` 9 rows, `orders_messy` 9 rows,
  `product_catalog` 5 rows, each containing known duplicates/nulls that
  the profiler correctly reports.
- Write attempts (`DELETE`/`UPDATE`/`INSERT`/`DROP`/`ALTER`/`PRAGMA`,
  multi-statement) are all rejected in tests; row limit truncates
  correctly with `truncated: true`.

## Limitations

- Implements the core MCP tool-calling subset (`initialize`, `ping`,
  `tools/list`, `tools/call`); not the full MCP spec (no resources,
  prompts, sampling, or HTTP transport).
- Synthetic, tiny, in-memory database by design; profiling is exact
  counts, not sampled estimates for large tables.
- The SQL validator is keyword/statement based, not a full SQL parser;
  the query-only connection is the hard backstop.
- Personal project, not production-hardened (no auth — it is a local
  stdio server, like most MCP servers).

## License

MIT — see [LICENSE](LICENSE).
