"""End-to-end API tests against an isolated temp DB (local-only, no network)."""
import importlib
import os

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # Isolate storage and force local-only, static position before import.
    monkeypatch.setenv("OCP_DB_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("IPFS_PROVIDER", "none")
    monkeypatch.setenv("POSITION_PROVIDER", "static")
    monkeypatch.setenv("GPS_LAT", "48.39")
    monkeypatch.setenv("GPS_LON", "-4.48")

    import app.config as config
    importlib.reload(config)
    import app.db as db
    importlib.reload(db)
    import app.sync as sync
    importlib.reload(sync)
    import app.main as main
    importlib.reload(main)

    with TestClient(main.app) as c:
        yield c


def test_create_sample_returns_identity_and_position(client):
    resp = client.post(
        "/api/samples",
        json={"sample_type": "Sédiment", "depth_m": 30, "notes": "st 12"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["uuid"]) == 36
    assert len(data["cert_hash"]) == 64
    assert data["gps_lat"] == 48.39
    assert data["position_source"] == "static"
    assert data["sync_status"] == "pending"


def test_sample_is_retrievable_and_qr_served(client):
    uuid = client.post("/api/samples", json={"sample_type": "Eau"}).json()["uuid"]

    got = client.get(f"/api/samples/{uuid}")
    assert got.status_code == 200
    assert got.json()["sample_type"] == "Eau"

    qr = client.get(f"/api/qr/{uuid}")
    assert qr.status_code == 200
    assert qr.headers["content-type"] == "image/png"
    assert qr.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_missing_sample_is_404(client):
    assert client.get("/api/samples/does-not-exist").status_code == 404


def test_stats_reflect_inserts(client):
    for _ in range(3):
        client.post("/api/samples", json={"sample_type": "Plancton"})
    counts = client.get("/api/stats").json()["counts"]
    assert counts["total"] == 3
    assert counts["pending"] == 3


def test_validation_rejects_empty_sample_type(client):
    assert client.post("/api/samples", json={"sample_type": ""}).status_code == 422
