"""QR code generation and optional label printing.

The QR encodes the sample UUID (the physical vial's identity). PNG generation
is always available; printing to a portable label printer is optional and
lazily imported, because ``python-escpos`` and the USB backend are the most
likely things to misbehave on real hardware.

⚠ HARDWARE RISK — the ESC/POS parameters below (vendor/product id, profile,
media width) MUST be validated against the actual printer model as soon as it
arrives. Treat this as a placeholder wiring, not a finished driver.
"""
from __future__ import annotations

import io

import qrcode


def qr_png(data: str, box_size: int = 8, border: int = 2) -> bytes:
    """Return a PNG of the QR code encoding ``data`` (the UUID)."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def print_label(uuid: str, sample_type: str) -> None:
    """Print a QR label for the sample. No-op unless a printer is configured.

    Failure to print never raises to the caller's request path — the sample is
    already saved; a missing label is recoverable, a lost sample is not.
    """
    from .config import settings

    if settings.printer_type == "none":
        return

    try:
        printer = _open_printer(settings)
    except Exception as exc:  # noqa: BLE001 - hardware/import errors are expected
        # Surface via logs; do not break submission.
        print(f"[qr] printer unavailable: {exc}")
        return

    try:
        printer.set(align="center")
        printer.qr(uuid, size=8)
        printer.text(f"{sample_type}\n")
        printer.text(f"{uuid}\n")
        printer.cut()
    except Exception as exc:  # noqa: BLE001
        print(f"[qr] print failed: {exc}")
    finally:
        try:
            printer.close()
        except Exception:  # noqa: BLE001
            pass


def _open_printer(settings):
    """Lazily construct an ESC/POS printer from config. Imported here so the
    app runs without python-escpos when PRINTER_TYPE=none."""
    if settings.printer_type == "usb":
        from escpos.printer import Usb

        vendor = int(settings.printer_usb_vendor, 16)
        product = int(settings.printer_usb_product, 16)
        return Usb(vendor, product)

    if settings.printer_type == "network":
        from escpos.printer import Network

        return Network(settings.printer_host)

    raise ValueError(f"unsupported printer_type: {settings.printer_type}")
