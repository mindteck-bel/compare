"""Document Compare — FastAPI entrypoint."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="Document Compare",
    description=(
        "Upload two documents, extract text (with OCR when needed), "
        "and review a detailed diff with substantive vs OCR-noise classification."
    ),
    version="1.0.0",
)

app.include_router(router, prefix="/api")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
