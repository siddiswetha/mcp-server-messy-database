"""MCP-style server over a deliberately messy SQLite database."""
from .db import create_database
from .server import MCPServer, ToolError, validate_readonly_sql

__all__ = ["create_database", "MCPServer", "ToolError", "validate_readonly_sql"]
__version__ = "0.1.0"
