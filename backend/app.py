import io
import json
import os
import re
import secrets
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, ImageOps

from matching import compare
from vision import analyze

from database import DATA, connect, execute, initialize
from auth import router, session

UPLOADS = DATA / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)
Image.MAX_IMAGE_PIXELS = 24_000_000
wake_worker = threading.Event()


def public_report(row):
    return {
        "id": row["id"], "kind": row["kind"], "name": row["name"],
        "description": row["description"], "location": row["location"],
        "photo": f"/photos/{row['image']}", "created_at": row["created_at"],
    }


def worker(stop):
    while not stop.is_set():
        wake_worker.clear()
        with connect() as db:
            pending = execute(db, "SELECT id, image FROM reports WHERE analysis = 'pending'").fetchall()
        for row in pending:
            if stop.is_set():
                return
            labels, lines, embedding, failures = analyze(UPLOADS / row["image"])
            status = "complete" if not failures else ("unavailable" if len(failures) == 3 else "partial")
            with connect() as db:
                execute(db, 
                    "UPDATE reports SET labels = ?, ocr = ?, embedding = ?, analysis = ? WHERE id = ?",
                    (json.dumps(labels), json.dumps(lines), json.dumps(embedding), status, row["id"]),
                )
        wake_worker.wait(10)


@asynccontextmanager
async def lifespan(_app):
    _app.state.jwt_key = initialize()
    with connect() as db:
        execute(db, "UPDATE reports SET analysis = 'pending' WHERE analysis IN ('partial', 'unavailable')")
    stop = threading.Event()
    thread = threading.Thread(target=worker, args=(stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        wake_worker.set()


app = FastAPI(title="Campus Lost & Found", lifespan=lifespan)


app.include_router(router)


@app.get("/api/health")
def health():
    with connect() as db:
        db.execute("SELECT 1")
    return {"status": "ok", "instance": os.getenv("CAMPUS_INSTANCE")}


@app.get("/photos/{filename}")
def photo(filename: str):
    path = UPLOADS / filename
    if not re.fullmatch(r"[a-f0-9]{32}\.jpg", filename) or not path.is_file():
        return JSONResponse({"error": "Photo not found."}, status_code=404)
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/reports")
def list_reports(request: Request, response: Response):
    return board(request, response)["reports"]


@app.get("/api/board")
def board(request: Request, response: Response):
    account = session(request)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie"
    with connect() as db:
        rows = execute(db, "SELECT * FROM reports ORDER BY created_at DESC").fetchall()
    reports = []
    for row in rows:
        report = public_report(row)
        if account:
            report["contact"] = row["contact"]
        reports.append(report)
    return {"email": account["email"] if account else None, "reports": reports}


@app.post("/api/reports", status_code=201)
def create_report(
    request: Request,
    kind: str = Form(""),
    name: str = Form(""),
    description: str = Form(""),
    location: str = Form(""),
    contact: str = Form(""),
    photo: UploadFile | None = File(None),
):
    account = session(request)
    if not account:
        return JSONResponse({"error": "Sign in to post a report."}, status_code=401)
    fields = {}
    for key, value, label, limit in [
        ("name", name, "Item name", 80),
        ("description", description, "Description", 600),
        ("location", location, "Campus location", 120),
        ("contact", contact, "Contact details", 120),
    ]:
        value = value.strip()
        if not 2 <= len(value) <= limit:
            return JSONResponse({"error": f"{label} must have 2 to {limit} characters."}, status_code=400)
        fields[key] = value
    if kind not in ("lost", "found"):
        return JSONResponse({"error": "Choose Lost or Found."}, status_code=400)

    if not photo or not photo.filename:
        return JSONResponse({"error": "Add a photo of the item."}, status_code=400)
    raw = photo.file.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        return JSONResponse({"error": "The photo must be 8 MB or smaller."}, status_code=413)

    report_id = secrets.token_hex(16)
    filename = f"{report_id}.jpg"
    path = UPLOADS / filename
    try:
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions exceed limit")
            cleaned = ImageOps.exif_transpose(image).convert("RGB")
            cleaned.thumbnail((1600, 1600))
            encoded = io.BytesIO()
            cleaned.save(encoded, format="JPEG", quality=88)
    except (OSError, ValueError, Image.DecompressionBombError):
        return JSONResponse({"error": "Choose a valid JPG, PNG, or WebP photo under 24 megapixels."}, status_code=400)

    created = datetime.now(timezone.utc).isoformat()
    try:
        path.write_bytes(encoded.getvalue())
        with connect() as db:
            execute(db, 
                """INSERT INTO reports
                   (id, owner, kind, name, description, location, contact, image, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (report_id, account["sub"], kind, fields["name"], fields["description"],
                 fields["location"], fields["contact"], filename, created),
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    wake_worker.set()
    return JSONResponse({"id": report_id}, status_code=201)


@app.delete("/api/reports/{report_id}")
def delete_report(report_id: str, request: Request):
    account = session(request)
    if not account:
        return JSONResponse({"error": "Sign in to remove a report."}, status_code=401)
    with connect() as db:
        row = execute(db, "DELETE FROM reports WHERE id=? AND owner=? RETURNING image",
                      (report_id, account["sub"])).fetchone()
    if not row:
        return JSONResponse({"error": "Report not found."}, status_code=404)
    (UPLOADS / row["image"]).unlink(missing_ok=True)
    return {"removed": True}


@app.get("/api/mine")
def my_reports(request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    account = session(request)
    if not account:
        return []
    with connect() as db:
        rows = execute(db, "SELECT * FROM reports ORDER BY created_at DESC").fetchall()

    owner = account["sub"]
    result = []
    for row in rows:
        if row["owner"] != owner:
            continue
        candidates = []
        for other in rows:
            if other["kind"] == row["kind"] or other["owner"] == owner:
                continue
            match = compare(row, other)
            if match:
                candidates.append({**public_report(other), **match, "contact": other["contact"]})
        candidates.sort(key=lambda item: item["score"], reverse=True)
        result.append({**public_report(row), "contact": row["contact"], "analysis": row["analysis"], "matches": candidates[:10]})
    return result
