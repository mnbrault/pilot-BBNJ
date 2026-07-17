"""Automatic position capture at submission time.

Design note — the scientists must NEVER type coordinates by hand. On a ship,
the authoritative position comes from the vessel's / Pi's GPS, not from the
tablet: wifi-only tablets have no usable GPS. So position is captured
server-side. Three providers are supported (see config):

- ``gpsd``   : read a live fix from a local gpsd daemon (production on the Pi).
- ``static`` : fixed coordinates from env — for dev and dockside testing.
- ``client`` : trust the browser's Geolocation reading (only where a device
               with real GPS/data is used).

Timestamp is always the server's UTC clock at the moment of submission and is
handled by the caller, not here.
"""
from __future__ import annotations

import json
import socket
from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class Position:
    lat: float | None
    lon: float | None
    source: str  # "gpsd" | "static" | "client" | "none"

    @property
    def has_fix(self) -> bool:
        return self.lat is not None and self.lon is not None


def capture_position(
    settings: Settings,
    client_lat: float | None = None,
    client_lon: float | None = None,
) -> Position:
    """Resolve the sample's position according to the configured provider,
    with an optional client fallback."""
    provider = settings.position_provider

    if provider == "client":
        if client_lat is not None and client_lon is not None:
            return Position(client_lat, client_lon, "client")
        return _fallback(settings, client_lat, client_lon)

    if provider == "static":
        if settings.static_lat is not None and settings.static_lon is not None:
            return Position(settings.static_lat, settings.static_lon, "static")
        return _fallback(settings, client_lat, client_lon)

    if provider == "gpsd":
        pos = _read_gpsd(settings.gpsd_host, settings.gpsd_port)
        if pos is not None:
            return pos
        return _fallback(settings, client_lat, client_lon)

    # Unknown provider name — behave like "no fix", but still allow fallback.
    return _fallback(settings, client_lat, client_lon)


def _fallback(
    settings: Settings, client_lat: float | None, client_lon: float | None
) -> Position:
    if (
        settings.allow_client_position_fallback
        and client_lat is not None
        and client_lon is not None
    ):
        return Position(client_lat, client_lon, "client")
    # No fix. The sample is still saved; sync/anchoring can flag missing GPS.
    return Position(None, None, "none")


def _read_gpsd(host: str, port: int, timeout: float = 3.0) -> Position | None:
    """Minimal gpsd JSON client: connect, WATCH, read one TPV report with a fix.

    Dependency-free (raw socket + gpsd's line JSON protocol) so nothing extra
    needs to be installed on the Pi. Returns None on any error / no fix.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(b'?WATCH={"enable":true,"json":true}\n')
            sock.settimeout(timeout)
            buffer = ""
            deadline_reads = 40  # bounded so we never block a request forever
            while deadline_reads > 0:
                deadline_reads -= 1
                try:
                    chunk = sock.recv(4096).decode("utf-8", errors="ignore")
                except socket.timeout:
                    return None
                if not chunk:
                    return None
                buffer += chunk
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        report = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if report.get("class") == "TPV":
                        lat = report.get("lat")
                        lon = report.get("lon")
                        if lat is not None and lon is not None:
                            return Position(float(lat), float(lon), "gpsd")
            return None
    except OSError:
        return None
