# OCP Polar Pod — On-board field collection (P0)

Local-first web app for logging biological samples at sea (Tara Polaris,
Arctic). Each submission produces a **unique identity (UUID)** and a
**cryptographic proof (SHA-256 `cert_hash`)** over its metadata — with **zero
extra work** for the scientist: GPS and timestamp are captured automatically.

Runs on a Raspberry Pi, served over the ship's wifi. Any phone/tablet on the
network opens `http://<pi-ip>:8000` in a browser — nothing to install.

```
[Field form] → [UUID + cert_hash] → [SQLite (local, durable)]
                                          │
                                          ▼
                          [background sync → IPFS pinning]
```

## What's implemented (P0)

- ✅ **Field form** — FastAPI + minimal HTML/JS, large touch targets.
- ✅ **Identity + integrity** — UUID v4 + SHA-256 over canonical metadata JSON.
- ✅ **Local-first storage** — SQLite `samples` table, written before any network call.
- ✅ **QR generation** — PNG per sample (encodes the UUID), shown on screen.
- ✅ **Resilient sync queue** — background worker retries `pending` rows forever
  (no data loss on network drop).
- ✅ **IPFS pinning** — Pinata / Web3.Storage providers (or `none` for local-only).
- 🟡 **Label printing** — ESC/POS wiring present but **must be validated against
  the real printer** (see Hardware).

## Quick start

```bash
cd polar-pod
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # defaults: static GPS, local-only (no pinning)
python run.py                 # http://localhost:8000
```

## Configuration

All via env (`.env`). Key switches:

| Variable | Values | Meaning |
|---|---|---|
| `POSITION_PROVIDER` | `gpsd` \| `static` \| `client` | Where GPS comes from |
| `IPFS_PROVIDER` | `none` \| `pinata` \| `web3storage` | Decentralised pinning |
| `PRINTER_TYPE` | `none` \| `usb` \| `network` | Label printer |

**GPS note.** Scientists never type coordinates. On the ship the authoritative
fix is the vessel's/Pi's GPS via `gpsd` (`POSITION_PROVIDER=gpsd`). Wifi-only
tablets have no usable GPS, so the browser reading is only an opt-in fallback
(`ALLOW_CLIENT_POSITION_FALLBACK=true`). Timestamp is always the server's UTC
clock. If no fix is available the sample is still saved with `position_source =
none` so it is never blocked or lost.

## Hardware — the risky bit ⚠

The label printer is the most likely thing to misbehave. Test it the day it
arrives:

1. Confirm the model's protocol (probably ESC/POS) and USB vendor/product id
   (`lsusb`), set `PRINTER_USB_VENDOR` / `PRINTER_USB_PRODUCT`.
2. Set `PRINTER_TYPE=usb`, submit a test sample, confirm a label prints.
3. Printing failures never block submission — the sample is saved regardless.

## Data model (`samples`)

`id, uuid, cert_hash, gps_lat, gps_lon, position_source, timestamp_utc,
sample_type, depth_m, notes, metadata_json, sync_status, ipfs_cid,
sync_attempts, last_error, created_at`

`metadata_json` is the exact canonical bytes that `cert_hash` is computed over
and that get pinned to IPFS — so anyone can recompute the hash and verify it.

## Verifying a sample (integrity) — the one rule

`cert_hash = SHA-256(` the exact stored `metadata_json` string, UTF-8 `)`.

**Always verify by re-hashing the stored `metadata_json` bytes — never by
reconstructing the object.** Reconstruction is unsafe because number formatting
(`30` vs `30.0`) and unicode escaping (`é` vs `é`) differ across
languages/serializers and would silently change the hash. `GET /api/verify/{uuid}`
does exactly this and returns `{stored_hash, recomputed_hash, valid, metadata_json}`.

## Backup & export (against SD-card loss)

- `GET /api/export.csv` — download the whole dataset as CSV (manual copy to USB).
- Set `BACKUP_DIR` to auto-write a consistent DB snapshot there every
  `BACKUP_INTERVAL_SECONDS` (rolling `BACKUP_KEEP` copies). Off if unset.

## Access control

Off by default (open) — fine on a closed, trusted ship wifi. Set `ACCESS_TOKEN`
to require a shared code: the browser asks for it once (`POST /api/login` sets a
cookie), and `/api/*` rejects unauthenticated calls (`401`).

## Tests

```bash
pip install pytest
pytest -q
```

## Not in P0 (deferred, per the spec)

- Daily Merkle-root anchoring to an L2 (P1) — feeds OCP's on-chain certifier.
- Read-only dashboard with Leaflet map (P1).
- Ship sensor (temperature/salinity) API integration (P1).
