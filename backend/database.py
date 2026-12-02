import getpass
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DATA = Path(os.environ.get("CAMPUS_DATA_DIR", Path(__file__).resolve().parent / "data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)
SQLITE = os.getenv("CAMPUS_DB_MODE") == "sqlite"
passfile = Path(__file__).resolve().with_name(".pgpass")
if passfile.is_file():
    os.environ.setdefault("PGPASSFILE", str(passfile))


@contextmanager
def connect():
    if SQLITE:
        db = sqlite3.connect(DATA / "reports.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
    else:
        db = psycopg.connect(os.getenv("DATABASE_URL", "dbname=campus_lost_found user=postgres host=127.0.0.1"),
                             row_factory=dict_row, connect_timeout=5)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def execute(db, sql, params=()):
    return db.execute(sql if SQLITE else sql.replace("?", "%s"), params)


def initialize():
    if not SQLITE and sys.stdin.isatty() and "PGPASSWORD" not in os.environ:
        try:
            with connect():
                pass
        except psycopg.OperationalError as error:
            if "no password supplied" not in str(error).lower():
                raise
            os.environ["PGPASSWORD"] = getpass.getpass("PostgreSQL password: ")
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reports (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL,
            name TEXT NOT NULL, description TEXT NOT NULL, location TEXT NOT NULL,
            contact TEXT NOT NULL, image TEXT NOT NULL, created_at TEXT NOT NULL,
            labels TEXT NOT NULL DEFAULT '{}', ocr TEXT NOT NULL DEFAULT '[]',
            analysis TEXT NOT NULL DEFAULT 'pending', embedding TEXT NOT NULL DEFAULT '[]')""")
        if SQLITE:
            columns = {r["name"] for r in db.execute("PRAGMA table_info(reports)")}
            if "embedding" not in columns:
                db.execute("ALTER TABLE reports ADD COLUMN embedding TEXT NOT NULL DEFAULT '[]'")
        else:
            db.execute("ALTER TABLE reports ADD COLUMN IF NOT EXISTS embedding TEXT NOT NULL DEFAULT '[]'")
        db.execute("CREATE INDEX IF NOT EXISTS reports_owner ON reports(owner)")
        db.execute("""CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS app_settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        import secrets
        execute(db, "INSERT INTO app_settings VALUES ('jwt_key', ?) ON CONFLICT(name) DO NOTHING",
                (secrets.token_hex(48),))
        if not SQLITE and (DATA / "reports.sqlite3").is_file():
            marker = db.execute("SELECT 1 FROM app_settings WHERE name='legacy_import'").fetchone()
            if not marker:
                legacy = sqlite3.connect(DATA / "reports.sqlite3")
                try:
                    columns = "id,owner,kind,name,description,location,contact,image,created_at,labels,ocr"
                    for row in legacy.execute(f"SELECT {columns} FROM reports"):
                        execute(db, f"INSERT INTO reports ({columns}) VALUES ({','.join(['?']*11)}) ON CONFLICT(id) DO NOTHING", row)
                    db.execute("INSERT INTO app_settings VALUES ('legacy_import','done')")
                finally:
                    legacy.close()
        return db.execute("SELECT value FROM app_settings WHERE name='jwt_key'").fetchone()["value"]
