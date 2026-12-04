"""HTTP API routes."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from app.compare.diff import compare_documents, filter_hunks
from app.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES, UPLOAD_DIR
from app.export.report import to_html_report, to_json_report
from app.extractors.registry import (
    FileTooLargeError,
    UnsupportedFormatError,
    extract_file,
    list_formats,
)

router = APIRouter()

# In-memory session store for last compare (single-user / demo scale).
_SESSIONS: dict[str, object] = {}


@router.get("/health")
def health():
    return {"ok": True, "service": "document-compare"}


@router.get("/formats")
def formats():
    return {
        "formats": list_formats(),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
    }


async def _save_upload(upload: UploadFile) -> tuple[Path, str]:
    if not upload.filename:
        raise HTTPException(400, "Missing filename")
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            400,
            f"Unsupported format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )
    data = await upload.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            413,
            f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit",
        )
    if not data:
        raise HTTPException(400, "Empty file")
    dest = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    dest.write_bytes(data)
    return dest, upload.filename


@router.post("/compare")
async def compare(
    left: UploadFile = File(..., description="Left / baseline document"),
    right: UploadFile = File(..., description="Right / revised document"),
):
    left_path = right_path = None
    try:
        left_path, left_name = await _save_upload(left)
        right_path, right_name = await _save_upload(right)
        try:
            left_doc = extract_file(left_path, filename=left_name)
            right_doc = extract_file(right_path, filename=right_name)
        except UnsupportedFormatError as exc:
            raise HTTPException(400, str(exc)) from exc
        except FileTooLargeError as exc:
            raise HTTPException(413, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(422, f"Extraction failed: {exc}") from exc

        result = compare_documents(left_doc, right_doc)
        session_id = uuid.uuid4().hex
        _SESSIONS[session_id] = result
        return {
            "session_id": session_id,
            "left": left_doc.model_dump(),
            "right": right_doc.model_dump(),
            "stats": result.stats.model_dump(),
            "hunks": [h.model_dump(mode="json") for h in result.hunks],
            "unified": result.unified,
        }
    finally:
        for p in (left_path, right_path):
            if p is not None:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass


@router.get("/compare/{session_id}/export.json")
def export_json(session_id: str, filter: str = "all"):
    result = _SESSIONS.get(session_id)
    if result is None:
        raise HTTPException(404, "Session not found — run compare again")
    filtered = result.model_copy(deep=True)
    filtered.hunks = filter_hunks(result.hunks, filter)
    return PlainTextResponse(
        to_json_report(filtered),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="compare-{session_id[:8]}.json"'
        },
    )


@router.get("/compare/{session_id}/export.html")
def export_html(session_id: str, filter: str = "all"):
    result = _SESSIONS.get(session_id)
    if result is None:
        raise HTTPException(404, "Session not found — run compare again")
    filtered = result.model_copy(deep=True)
    filtered.hunks = filter_hunks(result.hunks, filter)
    return HTMLResponse(
        to_html_report(filtered),
        headers={
            "Content-Disposition": f'attachment; filename="compare-{session_id[:8]}.html"'
        },
    )
