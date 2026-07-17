"""Entrypoint: start the Polar Pod server.

    python run.py

Serves the field form on http://<pi-ip>:8000 over the ship's wifi. Any phone
or tablet on the same network reaches it in a browser — no app to install.
"""
from __future__ import annotations

import uvicorn

from app.config import settings

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)
