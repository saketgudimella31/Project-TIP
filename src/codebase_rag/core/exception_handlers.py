"""Sanitized local persistence failures, preserving FastAPI validation responses."""

import logging
import sqlite3

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def setup_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(sqlite3.Error)
    async def sqlite_error(request: Request, error: sqlite3.Error):
        logger.error("Local database operation failed: %s", type(error).__name__)
        return JSONResponse(
            {"detail": "Local SQLite storage is unavailable; check backend logs"},
            status_code=503,
        )