"""
One-time database setup for Karachi Emergency AI.

    python scripts/setup_database.py

1. Asks for your PostgreSQL password (the one you chose when installing PostgreSQL)
   unless a DATABASE_URL already exists in .env
2. Creates the database  karachi_ems  (if it does not exist)
3. Creates all tables (database/schema.sql) and loads sample data (database/seed.sql)
4. Writes the connection settings to .env

Run it again any time to RESET the database to a clean state.
"""
from __future__ import annotations

import getpass
import os
import secrets
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = os.path.join(ROOT, ".env")

try:
    import psycopg
except ImportError:
    sys.exit("psycopg is not installed. Run:  pip install -r requirements.txt")


def read_env() -> dict:
    env = {}
    if os.path.exists(ENV):
        with open(ENV, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    return env


def write_env(env: dict):
    with open(ENV, "w", encoding="utf-8") as f:
        f.write("# Karachi Emergency AI settings (created by scripts/setup_database.py)\n")
        for k, v in env.items():
            f.write(f"{k}={v}\n")


def main():
    env = read_env()
    url = env.get("DATABASE_URL", "")
    if not url:
        print("PostgreSQL connection")
        host = input("  Host [localhost]: ").strip() or "localhost"
        port = input("  Port [5432]: ").strip() or "5432"
        user = input("  User [postgres]: ").strip() or "postgres"
        pw = getpass.getpass("  Password (typing is hidden): ")
        dbname = input("  Database name [karachi_ems]: ").strip() or "karachi_ems"
        url = f"postgresql+psycopg://{urllib.parse.quote(user)}:{urllib.parse.quote(pw)}@{host}:{port}/{dbname}"
    parsed = urllib.parse.urlparse(url.replace("postgresql+psycopg://", "postgresql://"))
    dbname = parsed.path.lstrip("/") or "karachi_ems"
    conn_kw = dict(host=parsed.hostname or "localhost", port=parsed.port or 5432,
                   user=urllib.parse.unquote(parsed.username or "postgres"),
                   password=urllib.parse.unquote(parsed.password or ""))

    print(f"Connecting to PostgreSQL at {conn_kw['host']}:{conn_kw['port']} as {conn_kw['user']} ...")
    try:
        with psycopg.connect(dbname="postgres", autocommit=True, **conn_kw) as c:
            exists = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
            if not exists:
                c.execute(f'CREATE DATABASE "{dbname}" ENCODING \'UTF8\'')
                print(f"  created database {dbname}")
            else:
                print(f"  database {dbname} exists - it will be reset")
    except psycopg.OperationalError as exc:
        sys.exit(f"\nCould not connect: {str(exc).strip()}\n"
                 "Check that PostgreSQL is running and the password is correct, then run this script again.")

    with psycopg.connect(dbname=dbname, autocommit=True, **conn_kw) as c:
        for name in ("schema.sql", "seed.sql"):
            with open(os.path.join(ROOT, "database", name), encoding="utf-8") as f:
                c.execute(f.read())
            print(f"  ran database/{name}")
        h = c.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0]
        a = c.execute("SELECT COUNT(*) FROM ambulances").fetchone()[0]
        print(f"  {h} hospitals and {a} ambulances loaded")

    env["DATABASE_URL"] = url
    env.setdefault("JWT_SECRET", secrets.token_hex(32))
    write_env(env)
    print("\nDone. Settings saved to .env  ->  now start the app with run.bat")


if __name__ == "__main__":
    main()
