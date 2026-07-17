"""Request/response schemas for the collection API."""
from __future__ import annotations

from pydantic import BaseModel, Field


class SampleIn(BaseModel):
    """What the field form submits.

    GPS and timestamp are deliberately NOT accepted here as authoritative
    values — they are captured server-side at submission time. The optional
    ``client_lat``/``client_lon`` are only a *secondary* source, used solely
    when ALLOW_CLIENT_POSITION_FALLBACK is on and the configured provider
    returned no fix.
    """

    sample_type: str = Field(..., min_length=1, max_length=120)
    depth_m: float | None = Field(default=None, ge=0, le=11000)
    notes: str = Field(default="", max_length=5000)

    client_lat: float | None = Field(default=None, ge=-90, le=90)
    client_lon: float | None = Field(default=None, ge=-180, le=180)


class SampleOut(BaseModel):
    uuid: str
    cert_hash: str
    gps_lat: float | None
    gps_lon: float | None
    position_source: str
    timestamp_utc: str
    sync_status: str
    qr_url: str


class TokenIn(BaseModel):
    token: str = Field(..., min_length=1, max_length=256)


class SampleSummary(BaseModel):
    uuid: str
    cert_hash: str
    sample_type: str
    gps_lat: float | None
    gps_lon: float | None
    timestamp_utc: str
    sync_status: str
    ipfs_cid: str | None
