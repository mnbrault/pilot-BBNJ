"""FastAPI app: serves the field form and the collection API.

Endpoints
    GET  /                 -> the field form (served locally over the ship wifi)
    POST /api/samples      -> record a sample (UUID + cert_hash + GPS + ts)
    GET  /api/samples/{id} -> fetch one sample
    GET  /api/qr/{uuid}    -> QR PNG encoding the UUID
    GET  /api/stats        -> counts for the dashboard
    GET  /healthz          -> liveness
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import db, hashing, qr
from .config import BASE_DIR, settings
from .models import SampleIn, SampleOut, SampleSummary
from .position import capture_position
from .sync import sync_worker

_stop_event: asyncio.Event | None = None
_worker_task: asyncio.Task | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _stop_event, _worker_task
    db.init_db()
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(sync_worker(_stop_event))
    try:
        yield
    finally:
        if _stop_event:
            _stop_event.set()
        if _worker_task:
            await _worker_task


app = FastAPI(title="OCP Polar Pod — Field Collection", lifespan=lifespan)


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


@app.get("/api/qr/{uuid}")
async def sample_qr(uuid: str) -> Response:
    if db.get_sample(uuid) is None:
        raise HTTPException(status_code=404, detail="sample not found")
    return Response(content=qr.qr_png(uuid), media_type="image/png")


@app.get("/api/stats")
async def stats() -> dict:
    return {
        "counts": db.counts(),
        "position_provider": settings.position_provider,
        "ipfs_provider": settings.ipfs_provider,
    }


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


# Static assets (JS/CSS) served under /static
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "app" / "static")),
    name="static",
)
