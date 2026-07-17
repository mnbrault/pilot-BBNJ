"""Periodic off-device backup of the SQLite database (P0 hardening #3).

The whole dataset lives on the Pi's SD card. If the card dies or is lost on the
way home, everything goes with it. This worker writes a consistent snapshot to
an external support (USB key / mounted drive) on an interval, keeping a rolling
set of timestamped copies. Disabled unless BACKUP_DIR is configured.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .config import settings


def _snapshot_once() -> Path | None:
    if not settings.backup_dir:
        return None
    dst_dir = Path(settings.backup_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dst = dst_dir / f"polar_pod-{ts}.sqlite3"
    db.backup_to(str(dst))
    _prune(dst_dir)
    return dst


def _prune(dst_dir: Path) -> None:
    """Keep only the most recent ``backup_keep`` snapshots to bound disk use."""
    snaps = sorted(dst_dir.glob("polar_pod-*.sqlite3"))
    excess = len(snaps) - settings.backup_keep
    for old in snaps[: max(0, excess)]:
        try:
            old.unlink()
        except OSError:
            pass


async def backup_worker(stop_event: asyncio.Event) -> None:
    if not settings.backup_dir:
        print("[backup] BACKUP_DIR not set — periodic backup disabled.")
        return
    print(
        f"[backup] snapshotting to {settings.backup_dir} "
        f"every {settings.backup_interval_seconds}s (keep {settings.backup_keep})."
    )
    while not stop_event.is_set():
        try:
            dst = await asyncio.to_thread(_snapshot_once)
            if dst:
                print(f"[backup] wrote {dst.name}")
        except Exception as exc:  # noqa: BLE001 - never let the loop die
            print(f"[backup] error: {exc}")
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=settings.backup_interval_seconds
            )
        except asyncio.TimeoutError:
            pass
