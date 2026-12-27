"""The hosted demo as one web server: the API under /api, and the built pages.

Docker Compose does not use this; there nginx serves the pages.
"""

import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db import engine
from app.main import app

STUCK_SECONDS = 120

site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
site.add_middleware(GZipMiddleware, minimum_size=1000)


@site.get("/healthz")
def healthz():
    """Fails if Postgres is away, or if replies wait because no worker runs."""
    try:
        with engine.connect() as conn:
            stuck = conn.execute(
                text("SELECT count(*) FROM replies WHERE status = 'pending' "
                     "AND next_attempt_at < now() - make_interval(secs => :s)"),
                {"s": STUCK_SECONDS},
            ).scalar_one()
    except OperationalError:
        raise HTTPException(503, "Postgres does not answer") from None
    if stuck:
        raise HTTPException(503, "The worker is not deciding replies")
    return {"status": "ok"}


site.mount("/api", app)
site.mount("/", StaticFiles(directory=os.environ.get("STATIC_DIR", "static"), html=True,
                            check_dir=False))
