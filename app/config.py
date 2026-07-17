"""Configuration for the Polar Pod on-board collection app.

All settings come from environment variables (see ``.env.example``). No secret
is hard-coded. The app is designed to run on a Raspberry Pi served over the
ship's wifi; mains power and internet are available, but a local-first fallback
is mandatory (zero data loss on network loss).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _get_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # --- Storage -----------------------------------------------------------
    db_path: str = os.getenv("OCP_DB_PATH", str(BASE_DIR / "data" / "polar_pod.sqlite3"))

    # --- Position provider -------------------------------------------------
    # "gpsd"   : read the ship's / Pi's GPS via a local gpsd daemon (production)
    # "static" : fixed coordinates from GPS_LAT/GPS_LON (dev / at the dock)
    # "client" : accept the browser's Geolocation reading sent with the form
    position_provider: str = os.getenv("POSITION_PROVIDER", "static")
    gpsd_host: str = os.getenv("GPSD_HOST", "127.0.0.1")
    gpsd_port: int = int(os.getenv("GPSD_PORT", "2947"))
    static_lat: float | None = (
        float(os.environ["GPS_LAT"]) if os.getenv("GPS_LAT") else None
    )
    static_lon: float | None = (
        float(os.environ["GPS_LON"]) if os.getenv("GPS_LON") else None
    )
    # If the configured provider yields no fix, may we fall back to the
    # coordinates the browser supplied? Off by default: the ship's GPS is
    # authoritative and wifi-only tablets have no usable GPS of their own.
    allow_client_position_fallback: bool = _get_bool(
        "ALLOW_CLIENT_POSITION_FALLBACK", False
    )

    # --- IPFS pinning ------------------------------------------------------
    # "pinata" | "web3storage" | "none" (none = keep everything local, useful
    # for a first dry run before credentials are provisioned).
    ipfs_provider: str = os.getenv("IPFS_PROVIDER", "none")
    pinata_jwt: str | None = os.getenv("PINATA_JWT")
    web3storage_token: str | None = os.getenv("WEB3STORAGE_TOKEN")

    # --- Sync worker -------------------------------------------------------
    sync_interval_seconds: int = int(os.getenv("SYNC_INTERVAL_SECONDS", "30"))
    sync_batch_size: int = int(os.getenv("SYNC_BATCH_SIZE", "25"))

    # --- Label printer -----------------------------------------------------
    # "usb" | "network" | "none" (none = generate the QR PNG but don't print).
    printer_type: str = os.getenv("PRINTER_TYPE", "none")
    printer_usb_vendor: str | None = os.getenv("PRINTER_USB_VENDOR")   # e.g. "0x04b8"
    printer_usb_product: str | None = os.getenv("PRINTER_USB_PRODUCT")  # e.g. "0x0e15"
    printer_host: str | None = os.getenv("PRINTER_HOST")

    # --- Backup / export ---------------------------------------------------
    # Periodic consistent snapshot of the SQLite DB to an external support
    # (USB key, mounted drive). Empty = disabled. Protects against SD-card loss.
    backup_dir: str | None = os.getenv("BACKUP_DIR")
    backup_interval_seconds: int = int(os.getenv("BACKUP_INTERVAL_SECONDS", "3600"))
    backup_keep: int = int(os.getenv("BACKUP_KEEP", "48"))  # rolling snapshots kept

    # --- Access control ----------------------------------------------------
    # Optional shared token. Empty = OPEN (fine only on a trusted/closed wifi).
    # When set, /api/* requires it (cookie set via /api/login, or X-Access-Token).
    access_token: str | None = os.getenv("ACCESS_TOKEN") or None

    # --- Server ------------------------------------------------------------
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8000"))


settings = Settings()
