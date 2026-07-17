"""Identity and integrity for a sample.

- ``uuid`` gives every submission a unique identity (what the QR code encodes).
- ``cert_hash`` is a SHA-256 over the *canonical* JSON of the metadata: it is
  the cryptographic proof binding GPS + timestamp + the scientist's fields
  together. Anyone holding the metadata can recompute it and verify nothing was
  altered. This mirrors OCP's Layer-1 ``certHash`` concept.

Canonical form = keys sorted, no insignificant whitespace, UTF-8. Two identical
metadata dicts therefore always produce the same bytes and the same hash.
"""
from __future__ import annotations

import hashlib
import json
import uuid as _uuid
from typing import Any


def new_uuid() -> str:
    """A fresh UUID v4 for a submission."""
    return str(_uuid.uuid4())


def canonical_json(metadata: dict[str, Any]) -> str:
    """Deterministic JSON encoding used both for hashing and for storage."""
    return json.dumps(
        metadata,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def cert_hash(metadata: dict[str, Any]) -> str:
    """SHA-256 (hex) over the canonical JSON of the metadata."""
    payload = canonical_json(metadata).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
