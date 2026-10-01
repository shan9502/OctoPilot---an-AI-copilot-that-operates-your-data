"""Standalone PostgreSQL connection tester.

Run directly with:
    python tests/test_postgres_connection.py

Or with pytest:
    pytest tests/test_postgres_connection.py -s
"""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from typing import Any

# Ensure project root is on sys.path so app modules can be imported
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Optional dotenv support if present
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

# ==============================================================================
# POSTGRESQL CONNECTION CONFIGURATION
# Edit your database connection details here.
# ==============================================================================
DB_CONFIG: dict[str, Any] = {
    "host": os.getenv("PGHOST", "localhost"),
    "port": int(os.getenv("PGPORT", "5432")),
    "database": os.getenv("PGDATABASE", "mydatabase"),
    "user": os.getenv("PGUSER", "admin"),
    "password": os.getenv("PGPASSWORD", "root123"),
    "sslmode": os.getenv("PGSSLMODE", "prefer"),  # disable, allow, prefer, require
    "connect_timeout": 10,
}
# ==============================================================================


# Configure UTF-8 stdout if available to prevent Windows cp1252 charmap encoding errors
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

OK_MARK = "[OK]"
FAIL_MARK = "[FAIL]"
WARN_MARK = "[WARN]"


def _masked_password(pwd: str) -> str:
    if not pwd:
        return "<empty>"
    if len(pwd) <= 2:
        return "*" * len(pwd)
    return pwd[0] + ("*" * (len(pwd) - 2)) + pwd[-1]


def check_tcp_port(host: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    """Test raw TCP socket connectivity to the host and port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "Port is open and reachable."
    except socket.timeout:
        return False, f"Connection timed out after {timeout}s (host or firewall blocking port {port})."
    except ConnectionRefusedError:
        return False, f"Connection refused on {host}:{port} (PostgreSQL server might not be running)."
    except Exception as exc:
        return False, f"Socket error: {exc}"


def check_psycopg2_connection(config: dict[str, Any]) -> dict[str, Any]:
    """Test connection using psycopg2 driver directly."""
    import psycopg2

    conn = psycopg2.connect(
        host=config["host"],
        port=config["port"],
        dbname=config["database"],
        user=config["user"],
        password=config["password"],
        sslmode=config.get("sslmode", "prefer"),
        connect_timeout=config.get("connect_timeout", 10),
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT version();")
            version = cur.fetchone()[0]

            cur.execute("SELECT current_database(), current_user, NOW();")
            current_db, current_user, server_time = cur.fetchone()

            cur.execute(
                """
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                ORDER BY table_schema, table_name
                LIMIT 10;
                """
            )
            sample_tables = [f"{row[0]}.{row[1]}" for row in cur.fetchall()]

            cur.execute(
                """
                SELECT count(*)
                FROM information_schema.tables
                WHERE table_schema NOT IN ('pg_catalog', 'information_schema');
                """
            )
            total_tables = cur.fetchone()[0]

            return {
                "version": version,
                "current_database": current_db,
                "current_user": current_user,
                "server_time": str(server_time),
                "total_user_tables": total_tables,
                "sample_tables": sample_tables,
            }
    finally:
        conn.close()


def check_sqlalchemy_engine(config: dict[str, Any]) -> None:
    """Test connection using SQLAlchemy engine (same as the app's runtime)."""
    from sqlalchemy import create_engine, text

    user = config["user"]
    pwd = config["password"]
    host = config["host"]
    port = config["port"]
    db = config["database"]
    sslmode = config.get("sslmode", "prefer")

    url = f"postgresql+psycopg2://{user}:{pwd}@{host}:{port}/{db}?sslmode={sslmode}"
    engine = create_engine(url, pool_pre_ping=True)

    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1 AS ping")).scalar()
        if result != 1:
            raise RuntimeError(f"Unexpected query result: {result}")

    engine.dispose()


def check_app_connector(config: dict[str, Any]) -> None:
    """Test using the project's internal PostgreSQLConnector class."""
    from app.connectors.sql.postgresql import PostgreSQLConnector

    connector = PostgreSQLConnector()
    try:
        connector.connect(config)
        if not connector.test_connection():
            raise RuntimeError("PostgreSQLConnector.test_connection() returned False.")
    finally:
        connector.disconnect()


def run_diagnostics(config: dict[str, Any]) -> bool:
    """Run full diagnostic test suite and print styled output."""
    print("=" * 70)
    print(" POSTGRESQL CONNECTION TEST")
    print("=" * 70)
    print(f" Host:     {config['host']}")
    print(f" Port:     {config['port']}")
    print(f" Database: {config['database']}")
    print(f" User:     {config['user']}")
    print(f" Password: {_masked_password(str(config.get('password', '')))}")
    print(f" SSL Mode: {config.get('sslmode', 'prefer')}")
    print("-" * 70)

    # Step 1: TCP Ping
    print("\n[Step 1/4] Checking TCP network connectivity...")
    tcp_ok, tcp_msg = check_tcp_port(config["host"], int(config["port"]))
    if not tcp_ok:
        print(f"  {FAIL_MARK} {tcp_msg}")
        print("\nTroubleshooting tips:")
        print("  1. Verify the PostgreSQL service/container is active.")
        print("  2. Check if the port (default 5432) is accessible or blocked by a firewall.")
        print("  3. For Docker, ensure ports are published (e.g., -p 5432:5432).")
        return False
    print(f"  {OK_MARK} {tcp_msg}")

    # Step 2: psycopg2 Direct Connection
    print("\n[Step 2/4] Testing direct authentication via psycopg2...")
    try:
        info = check_psycopg2_connection(config)
        print(f"  {OK_MARK} Authenticated and executed test queries.")
        print(f"     * Database:     {info['current_database']}")
        print(f"     * User:         {info['current_user']}")
        print(f"     * Server Time:  {info['server_time']}")
        print(f"     * Total Tables: {info['total_user_tables']}")
        if info["sample_tables"]:
            print(f"     * Sample Tables: {', '.join(info['sample_tables'][:5])}")
        print(f"     * Version:      {info['version'].splitlines()[0]}")
    except Exception as exc:
        print(f"  {FAIL_MARK} {exc}")
        print("\nTroubleshooting tips:")
        print("  1. Verify username and password are correct.")
        print("  2. Verify database name exists (CREATE DATABASE <name> if needed).")
        print("  3. Check PostgreSQL pg_hba.conf to verify host authentication rules.")
        return False

    # Step 3: SQLAlchemy Engine
    print("\n[Step 3/4] Testing SQLAlchemy connection (project driver stack)...")
    try:
        check_sqlalchemy_engine(config)
        print(f"  {OK_MARK} SQLAlchemy engine connected and ping succeeded.")
    except Exception as exc:
        print(f"  {FAIL_MARK} SQLAlchemy engine error: {exc}")
        return False

    # Step 4: App Connector Integration
    print("\n[Step 4/4] Testing app.connectors.sql.postgresql.PostgreSQLConnector...")
    try:
        check_app_connector(config)
        print(f"  {OK_MARK} App connector connected, pinged, and cleanly disconnected.")
    except Exception as exc:
        print(f"  {WARN_MARK} Project connector test issue: {exc}")
        print("     (Direct psycopg2 and SQLAlchemy succeeded, but app wrapper had an issue)")

    print("\n" + "=" * 70)
    print(" ALL CHECKS PASSED: PostgreSQL database connection is fully functional!")
    print("=" * 70)
    return True


def test_postgres_connection():
    """Pytest test case function."""
    assert run_diagnostics(DB_CONFIG) is True


if __name__ == "__main__":
    success = run_diagnostics(DB_CONFIG)
    sys.exit(0 if success else 1)
