"""FastAPI app: serves the field form and the collection API.

Endpoints
    GET  /                 -> the field form (served locally over the ship wifi)
    POST /api/samples      -> record a sample (UUID + cert_hash + GPS + ts)
    GET  /api/samples/{id} -> fetch one sample
    GET  /api/verify/{id}  -> re-hash the stored bytes and confirm integrity
    GET  /api/qr/{uuid}    -> QR PNG encoding the UUID
    GET  /api/export.csv   -> full dataset as CSV (manual off-device export)
    GET  /api/stats        -> counts for the dashboard
    POST /api/login        -> exchange the shared token for an auth cookie
    GET  /healthz          -> liveness
"""
from __future__ import annotations

import asyncio
import csv
import io
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import auth, backup, db, hashing, qr
from .config import BASE_DIR, settings
from .models import SampleIn, SampleOut, SampleSummary, TokenIn
from .position import capture_position
from .sync import sync_worker

_stop_event: asyncio.Event | None = None
_worker_tasks: list[asyncio.Task] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _stop_event, _worker_tasks
    db.init_db()
    _stop_event = asyncio.Event()
    _worker_tasks = [
        asyncio.create_task(sync_worker(_stop_event)),
        asyncio.create_task(backup.backup_worker(_stop_event)),
    ]
    try:
        yield
    finally:
        if _stop_event:
            _stop_event.set()
        for task in _worker_tasks:
            await task


app = FastAPI(title="OCP Polar Pod — Field Collection", lifespan=lifespan)
app.middleware("http")(auth.auth_middleware)


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse((BASE_DIR / "app" / "static" / "index.html").read_text("utf-8"))


@app.post("/api/samples", response_model=SampleOut)
async def create_sample(sample: SampleIn, request: Request) -> SampleOut:
    # 1. Timestamp + position captured server-side (never typed by hand).
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    position = capture_position(settings, sample.client_lat, sample.client_lon)

    # 2. Canonical metadata -> the exact bytes we hash and later pin.
    metadata = {
        "sample_type": sample.sample_type,
        "depth_m": sample.depth_m,
        "notes": sample.notes,
        "gps_lat": position.lat,
        "gps_lon": position.lon,
        "timestamp_utc": timestamp_utc,
    }
    metadata_json = hashing.canonical_json(metadata)
    cert_hash = hashing.cert_hash(metadata)
    uuid = hashing.new_uuid()

    # 3. Local-first write. This is the point of durability.
    db.insert_sample(
        {
            "uuid": uuid,
            "cert_hash": cert_hash,
            "gps_lat": position.lat,
            "gps_lon": position.lon,
            "position_source": position.source,
            "timestamp_utc": timestamp_utc,
            "sample_type": sample.sample_type,
            "depth_m": sample.depth_m,
            "notes": sample.notes,
            "metadata_json": metadata_json,
        }
    )

    # 4. Best-effort label print (never blocks or fails the submission).
    try:
        qr.print_label(uuid, sample.sample_type)
    except Exception as exc:  # noqa: BLE001
        print(f"[api] label print skipped: {exc}")

    return SampleOut(
        uuid=uuid,
        cert_hash=cert_hash,
        gps_lat=position.lat,
        gps_lon=position.lon,
        position_source=position.source,
        timestamp_utc=timestamp_utc,
        sync_status="pending",
        qr_url=f"/api/qr/{uuid}",
    )


@app.get("/api/samples/{uuid}", response_model=SampleSummary)
async def read_sample(uuid: str) -> SampleSummary:
    row = db.get_sample(uuid)
    if row is None:
        raise HTTPException(status_code=404, detail="sample not found")
    return SampleSummary(
        uuid=row["uuid"],
        cert_hash=row["cert_hash"],
        sample_type=row["sample_type"],
        gps_lat=row["gps_lat"],
        gps_lon=row["gps_lon"],
        timestamp_utc=row["timestamp_utc"],
        sync_status=row["sync_status"],
        ipfs_cid=row["ipfs_cid"],
    )


@app.get("/api/verify/{uuid}")
async def verify_sample(uuid: str) -> dict:
    """Prove a sample's integrity by re-hashing the EXACT stored bytes.

    This is the correct verification path: SHA-256 of the stored
    ``metadata_json`` string, compared to the stored ``cert_hash``. It never
    reconstructs the object, so it is immune to number/unicode formatting drift.
    """
    row = db.get_sample(uuid)
    if row is None:
        raise HTTPException(status_code=404, detail="sample not found")
    recomputed = hashing.sha256_hex(row["metadata_json"])
    return {
        "uuid": uuid,
        "stored_hash": row["cert_hash"],
        "recomputed_hash": recomputed,
        "valid": recomputed == row["cert_hash"],
        "metadata_json": row["metadata_json"],
    }


@app.get("/api/qr/{uuid}")
async def sample_qr(uuid: str) -> Response:
    if db.get_sample(uuid) is None:
        raise HTTPException(status_code=404, detail="sample not found")
    return Response(content=qr.qr_png(uuid), media_type="image/png")


@app.get("/api/export.csv")
async def export_csv() -> StreamingResponse:
    """Full dataset as CSV — for a manual copy onto a USB key before leaving."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(db.EXPORT_COLUMNS)
    for row in db.all_rows():
        writer.writerow([row[c] for c in db.EXPORT_COLUMNS])
    buf.seek(0)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="samples-{stamp}.csv"'},
    )


@app.get("/api/stats")
async def stats() -> dict:
    return {
        "counts": db.counts(),
        "position_provider": settings.position_provider,
        "ipfs_provider": settings.ipfs_provider,
        "backup_enabled": bool(settings.backup_dir),
        "auth_enabled": bool(settings.access_token),
    }


@app.post("/api/login")
async def login(body: TokenIn) -> JSONResponse:
    """Exchange the shared token for an auth cookie. Only meaningful when
    ACCESS_TOKEN is configured."""
    if not settings.access_token or not auth.token_matches(body.token):
        raise HTTPException(status_code=401, detail="invalid token")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        "ocp_token",
        body.token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return resp


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


# Static assets (JS/CSS) served under /static
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "app" / "static")),
    name="static",
)
