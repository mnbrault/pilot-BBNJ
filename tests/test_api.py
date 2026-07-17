"""End-to-end API tests against an isolated temp DB (local-only, no network)."""
import importlib

import pytest
from fastapi.testclient import TestClient


def _build_client(tmp_path, monkeypatch, **extra_env):
    # Isolate storage and force local-only, static position before import.
    monkeypatch.setenv("OCP_DB_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("IPFS_PROVIDER", "none")
    monkeypatch.setenv("POSITION_PROVIDER", "static")
    monkeypatch.setenv("GPS_LAT", "48.39")
    monkeypatch.setenv("GPS_LON", "-4.48")
    for k, v in extra_env.items():
        monkeypatch.setenv(k, v)

    # Reload in dependency order so every module sees the fresh settings object.
    for name in ["app.config", "app.db", "app.sync", "app.backup",
                 "app.auth", "app.main"]:
        importlib.reload(importlib.import_module(name))
    import app.main as main
    return TestClient(main.app)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    with _build_client(tmp_path, monkeypatch) as c:
        yield c


@pytest.fixture()
def secured_client(tmp_path, monkeypatch):
    with _build_client(tmp_path, monkeypatch, ACCESS_TOKEN="s3cret") as c:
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


# --- #1 verification --------------------------------------------------------

def test_verify_confirms_integrity_from_stored_bytes(client):
    uuid = client.post("/api/samples", json={"sample_type": "Sédiment", "depth_m": 30}).json()["uuid"]
    v = client.get(f"/api/verify/{uuid}").json()
    assert v["valid"] is True
    assert v["stored_hash"] == v["recomputed_hash"]
    # Re-hashing the exact returned metadata_json must match, in any client.
    import hashlib
    assert hashlib.sha256(v["metadata_json"].encode("utf-8")).hexdigest() == v["stored_hash"]


# --- #3 export --------------------------------------------------------------

def test_export_csv_contains_rows(client):
    client.post("/api/samples", json={"sample_type": "Plancton", "notes": "abc"})
    r = client.get("/api/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    body = r.text
    assert "uuid,cert_hash" in body.splitlines()[0]
    assert "Plancton" in body


# --- #5 access token --------------------------------------------------------

def test_open_mode_needs_no_token(client):
    # Default fixture has no ACCESS_TOKEN -> everything is open.
    assert client.get("/api/stats").status_code == 200


def test_secured_blocks_then_allows_after_login(secured_client):
    c = secured_client
    assert c.get("/api/stats").status_code == 401          # no cookie yet
    assert c.post("/api/login", json={"token": "wrong"}).status_code == 401
    assert c.post("/api/login", json={"token": "s3cret"}).status_code == 200
    # Cookie now set on the client -> subsequent calls pass.
    assert c.get("/api/stats").status_code == 200
    assert c.post("/api/samples", json={"sample_type": "Eau"}).status_code == 200


def test_secured_accepts_header_token(secured_client):
    r = secured_client.get("/api/stats", headers={"X-Access-Token": "s3cret"})
    assert r.status_code == 200
