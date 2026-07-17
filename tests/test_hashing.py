"""The cert_hash must be deterministic and order-independent — this is the
proof scientists (and later OCP's Layer-1) rely on."""
from app import hashing


def test_canonical_json_is_order_independent():
    a = {"b": 2, "a": 1, "gps_lat": 1.5}
    b = {"gps_lat": 1.5, "a": 1, "b": 2}
    assert hashing.canonical_json(a) == hashing.canonical_json(b)


def test_cert_hash_is_stable_and_64_hex():
    meta = {
        "sample_type": "Sédiment",
        "depth_m": 30.0,
        "notes": "station 12",
        "gps_lat": -34.8901,
        "gps_lon": 18.0459,
        "timestamp_utc": "2026-08-01T12:00:00+00:00",
    }
    h1 = hashing.cert_hash(meta)
    h2 = hashing.cert_hash(dict(reversed(list(meta.items()))))
    assert h1 == h2
    assert len(h1) == 64
    int(h1, 16)  # valid hex


def test_hash_changes_when_metadata_changes():
    base = {"gps_lat": 1.0, "gps_lon": 2.0, "sample_type": "x"}
    changed = {"gps_lat": 1.0, "gps_lon": 2.0, "sample_type": "y"}
    assert hashing.cert_hash(base) != hashing.cert_hash(changed)


def test_new_uuid_is_unique():
    assert hashing.new_uuid() != hashing.new_uuid()
