"""Decentralised-storage sync + resilient local queue (P0 item 4 & 5).

Every sample is already in SQLite before we get here. This module pushes the
canonical metadata JSON to an IPFS pinning service and records the returned CID.
A background loop retries anything still ``pending`` forever, so a network drop
mid-collection never loses data — it just delays the pin.

Providers: Pinata (default when creds present) and Web3.Storage. Selected by
config; ``none`` keeps everything local (useful before credentials exist).
"""
from __future__ import annotations

import asyncio

import httpx

from . import db
from .config import Settings, settings


class PinError(Exception):
    """Raised when a pin attempt fails; the row stays pending for retry."""


async def pin_json(client: httpx.AsyncClient, cfg: Settings, metadata_json: str) -> str:
    """Pin a canonical metadata JSON string; return its CID."""
    if cfg.ipfs_provider == "pinata":
        return await _pin_pinata(client, cfg, metadata_json)
    if cfg.ipfs_provider == "web3storage":
        return await _pin_web3storage(client, cfg, metadata_json)
    raise PinError(f"ipfs_provider '{cfg.ipfs_provider}' cannot pin")


async def _pin_pinata(client: httpx.AsyncClient, cfg: Settings, metadata_json: str) -> str:
    if not cfg.pinata_jwt:
        raise PinError("PINATA_JWT is not set")
    # Pin the raw content so the stored CID addresses exactly the bytes we
    # hashed. pinFileToIPFS keeps the content identical to metadata_json.
    resp = await client.post(
        "https://api.pinata.cloud/pinning/pinFileToIPFS",
        headers={"Authorization": f"Bearer {cfg.pinata_jwt}"},
        files={"file": ("metadata.json", metadata_json, "application/json")},
        timeout=30,
    )
    if resp.status_code >= 400:
        raise PinError(f"pinata {resp.status_code}: {resp.text[:200]}")
    return resp.json()["IpfsHash"]


async def _pin_web3storage(
    client: httpx.AsyncClient, cfg: Settings, metadata_json: str
) -> str:
    if not cfg.web3storage_token:
        raise PinError("WEB3STORAGE_TOKEN is not set")
    resp = await client.post(
        "https://api.web3.storage/upload",
        headers={"Authorization": f"Bearer {cfg.web3storage_token}"},
        content=metadata_json.encode("utf-8"),
        timeout=30,
    )
    if resp.status_code >= 400:
        raise PinError(f"web3.storage {resp.status_code}: {resp.text[:200]}")
    return resp.json()["cid"]


async def sync_pending_once(client: httpx.AsyncClient, cfg: Settings) -> int:
    """Attempt to pin one batch of pending rows. Returns how many succeeded."""
    if cfg.ipfs_provider == "none":
        return 0
    rows = db.list_pending(cfg.sync_batch_size)
    synced = 0
    for row in rows:
        try:
            cid = await pin_json(client, cfg, row["metadata_json"])
            db.mark_synced(row["uuid"], cid)
            synced += 1
        except (PinError, httpx.HTTPError) as exc:
            db.mark_error(row["uuid"], str(exc))
            # keep going with the rest of the batch
    return synced


async def sync_worker(stop_event: asyncio.Event) -> None:
    """Background loop: periodically drains the pending queue until stopped."""
    if settings.ipfs_provider == "none":
        print("[sync] IPFS_PROVIDER=none — running local-only (no pinning).")
        return
    async with httpx.AsyncClient() as client:
        while not stop_event.is_set():
            try:
                n = await sync_pending_once(client, settings)
                if n:
                    print(f"[sync] pinned {n} sample(s)")
            except Exception as exc:  # noqa: BLE001 - never let the loop die
                print(f"[sync] loop error: {exc}")
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=settings.sync_interval_seconds
                )
            except asyncio.TimeoutError:
                pass
