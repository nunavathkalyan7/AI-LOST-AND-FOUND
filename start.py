"""Start the Campus Lost & Found services from Windows PowerShell."""
import getpass
import json
import os
from pathlib import Path
import shutil
import secrets
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

import psycopg
from psycopg.errors import DuplicateDatabase

ROOT = Path(__file__).resolve().parent


def prepare_database():
    passfile = ROOT / "backend" / ".pgpass"
    if passfile.is_file():
        os.environ.setdefault("PGPASSFILE", str(passfile))
    if os.getenv("DATABASE_URL"):
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5):
            return
    dbname = "campus_lost_found"
    user = os.environ.get("PGUSER", "postgres")
    host = os.environ.get("PGHOST", "127.0.0.1")
    port = os.environ.get("PGPORT", "5432")
    options = dict(user=user, host=host, port=port, connect_timeout=5)
    try:
        admin = psycopg.connect(dbname="postgres", autocommit=True, **options)
    except psycopg.OperationalError as error:
        if "password" not in str(error).lower():
            raise
        os.environ["PGPASSWORD"] = getpass.getpass(f"PostgreSQL password for {user}: ")
        admin = psycopg.connect(dbname="postgres", autocommit=True, **options)
    with admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", (dbname,)).fetchone():
            try:
                admin.execute("CREATE DATABASE campus_lost_found")
            except DuplicateDatabase:
                pass
    os.environ["DATABASE_URL"] = psycopg.conninfo.make_conninfo(dbname=dbname, **options)


def free_port(start):
    for port in range(start, start + 100):
        with socket.socket() as sock:
            try:
                if os.name == "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No local port available near {start}")


def ready(url, instance=None):
    try:
        with urlopen(url, timeout=3) as response:
            if response.status != 200:
                return False
            if instance:
                data = json.load(response)
                return isinstance(data, dict) and data.get("instance") == instance
            return b"Campus Lost &amp; Found" in response.read() or False
    except (OSError, URLError, ValueError):
        return False


def wait_for(url, process, instance=None):
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(f"Service exited with code {process.returncode}")
        if ready(url, instance):
            return
        time.sleep(0.5)
    raise RuntimeError(f"Service did not become ready at {url}")


def main():
    prepare_database()
    api_port, web_port = free_port(8000), free_port(3000)
    backend_url = f"http://127.0.0.1:{api_port}"
    site = "http://localhost:3000"
    instance = secrets.token_hex(16)
    processes = []
    try:
        backend_env = dict(os.environ, CAMPUS_DB_MODE="postgres", CAMPUS_INSTANCE=instance)
        processes.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app",
                         "--host", "127.0.0.1", "--port", str(api_port)], cwd=ROOT/"backend", env=backend_env))
        wait_for(backend_url + "/api/health", processes[-1], instance)
        if ready(site + "/api/health", instance) and ready(site):
            print(f"Using the existing Campus Lost & Found frontend at {site}.", flush=True)
        else:
            site = f"http://127.0.0.1:{web_port}"
            frontend_env = {k: v for k, v in os.environ.items() if k not in ("PGPASSWORD", "PGPASSFILE", "DATABASE_URL")}
            frontend_env["CAMPUS_API_URL"] = backend_url
            frontend_env["CAMPUS_NEXT_DIR"] = f".next-launcher-{web_port}"
            processes.append(subprocess.Popen([shutil.which("node") or "node", "node_modules/next/dist/bin/next",
                             "dev", "--webpack", "-H", "127.0.0.1", "-p", str(web_port)], cwd=ROOT/"frontend", env=frontend_env))
        wait_for(site + "/api/health", processes[-1], instance)
        wait_for(site, processes[-1])
        print(f"Campus Lost & Found is ready at {site}. Press Ctrl+C here to stop.", flush=True)
        webbrowser.open(site)
        while all(process.poll() is None for process in processes):
            time.sleep(1)
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                process.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, psycopg.Error, RuntimeError) as error:
        sys.exit(str(error))
