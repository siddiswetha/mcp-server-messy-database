"""Seed a deliberately messy synthetic SQLite database.

The mess is the point: inconsistent column names across tables that mean the
same thing (CustID vs Cust_ID), mixed date formats, amounts stored as text
with currency symbols, NULLs, exact duplicate rows, and inconsistent casing.
All data is synthetic and generated deterministically in code.
"""
import sqlite3

CUSTOMERS = [
    # CustID, cust_name, EMAIL, signup_dt, Country
    (1, "Asha Rao", "asha@example.com", "2024-01-15", "India"),
    (2, "ben Carter", "BEN@example.com", "15/02/2024", "USA"),
    (3, "Chen Wei", None, "2024-03-01", "china"),
    (4, "Dana Kim", "dana@example.com", "Mar 5, 2024", "South Korea"),
    (5, "Eli Novak", "eli@example.com", None, "Czechia"),
    (6, "Farah Ali", "farah@example.com", "2024-04-20", "india"),
    (6, "Farah Ali", "farah@example.com", "2024-04-20", "india"),  # exact duplicate
    (7, "Gus Meyer", "", "2024-05-11", "Germany"),
    (8, "Hana Sato", "hana@example.com", "11/06/2024", "Japan"),
]

ORDERS = [
    # order_id, Cust_ID, prod_sku, amt_usd (text!), order_date, STATUS
    (101, 1, "SKU-1", "$120.50", "2024-02-01", "shipped"),
    (102, 1, "SKU-2", "89.99", "02/03/2024", "SHIPPED"),
    (103, 2, "SKU-1", "$120.50", "2024-03-10", "pending"),
    (104, 3, "SKU-3", None, "2024-03-15", "cancelled"),
    (105, 4, "SKU-2", "$45.00", "Apr 2, 2024", "shipped"),
    (105, 4, "SKU-2", "$45.00", "Apr 2, 2024", "shipped"),  # exact duplicate
    (106, 6, "SKU-4", "210", "2024-05-01", "refunded"),
    (107, 99, "SKU-1", "$120.50", "2024-05-09", "shipped"),  # orphan customer id
    (108, 8, "SKU-3", "$75.25", None, "pending"),
]

PRODUCTS = [
    # sku, ProductName, price, category
    ("SKU-1", "Wireless Mouse", 120.50, "Accessories"),
    ("SKU-2", "Mechanical Keyboard", 89.99, "accessories"),
    ("SKU-3", "USB-C Hub", 75.25, "Accessories"),
    ("SKU-4", "Noise-Cancelling Headphones", 210.00, "Audio"),
    ("SKU-4", "Noise-Cancelling Headphones", 210.00, "Audio"),  # exact duplicate
]


def create_database(path=":memory:"):
    """Create and seed the messy database. Returns an sqlite3 connection."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE Customers_RAW (
            CustID INTEGER, cust_name TEXT, EMAIL TEXT,
            signup_dt TEXT, Country TEXT
        );
        CREATE TABLE orders_messy (
            order_id INTEGER, Cust_ID INTEGER, prod_sku TEXT,
            amt_usd TEXT, order_date TEXT, STATUS TEXT
        );
        CREATE TABLE product_catalog (
            sku TEXT, ProductName TEXT, price REAL, category TEXT
        );
        """
    )
    cur.executemany("INSERT INTO Customers_RAW VALUES (?,?,?,?,?)", CUSTOMERS)
    cur.executemany("INSERT INTO orders_messy VALUES (?,?,?,?,?,?)", ORDERS)
    cur.executemany("INSERT INTO product_catalog VALUES (?,?,?,?)", PRODUCTS)
    conn.commit()
    # Belt-and-braces: this connection can never write, even if a guardrail
    # in the server layer were bypassed.
    conn.execute("PRAGMA query_only = ON")
    return conn
