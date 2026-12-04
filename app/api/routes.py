"""HTTP API routes."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from app.api.session_store import CompareSession, get_session, put_session
from app.compare.diff import compare_documents, filter_hunks
from app.compare.models import CompareResult
from app.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES, UPLOAD_DIR
from app.export.annotate import annotate_copy
from app.export.pdf_mistakes import build_mistakes_pdf
from app.export.report import to_html_report, to_json_report
from app.extractors.registry import (
    FileTooLargeError,
    UnsupportedFormatError,
    extract_file,
    list_formats,
)

router = APIRouter()


def _parse_bool(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _require_result(session_id: str) -> CompareResult:
    session = get_session(session_id)
    if session is None:
        raise HTTPException(404, "Session not found — run compare again")
    return session.result


@router.get("/health")
def health():
    return {"ok": True, "service": "document-compare"}


@router.get("/formats")
def formats():
    return {
        "formats": list_formats(),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
        "annotated_copies": ["pdf"],
        "annotated_copies_planned": ["docx"],
    }


async def _read_upload(upload: UploadFile) -> tuple[bytes, str, str]:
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
    return data, upload.filename, suffix


@router.post("/compare")
async def compare(
    left: UploadFile = File(..., description="Left / baseline document"),
    right: UploadFile = File(..., description="Right / revised document"),
    text_only: str = Form(
        "false",
        description="If true, skip OCR/image pages and embedded images; native text only",
    ),
):
    skip_images = _parse_bool(text_only)
    left_path = right_path = None
    try:
        left_bytes, left_name, left_suffix = await _read_upload(left)
        right_bytes, right_name, right_suffix = await _read_upload(right)

        # Write temp copies for extractors (never mutate upload buffers used for annotation).
        left_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{left_suffix}"
        right_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{right_suffix}"
        left_path.write_bytes(left_bytes)
        right_path.write_bytes(right_bytes)

        try:
            left_doc = extract_file(left_path, filename=left_name, text_only=skip_images)
            right_doc = extract_file(right_path, filename=right_name, text_only=skip_images)
        except UnsupportedFormatError as exc:
            raise HTTPException(400, str(exc)) from exc
        except FileTooLargeError as exc:
            raise HTTPException(413, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(422, f"Extraction failed: {exc}") from exc

        result = compare_documents(left_doc, right_doc)
        session_id = uuid.uuid4().hex
        put_session(
            session_id,
            CompareSession(
                result=result,
                left_bytes=left_bytes,
                right_bytes=right_bytes,
                left_name=left_name,
                right_name=right_name,
                left_suffix=left_suffix,
                right_suffix=right_suffix,
                text_only=skip_images,
            ),
        )
        return {
            "session_id": session_id,
            "text_only": skip_images,
            "annotated_copies": {
                "left_supported": left_suffix == ".pdf",
                "right_supported": right_suffix == ".pdf",
                "formats": ["pdf"],
                "planned": ["docx"],
            },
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
    result = _require_result(session_id)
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
    result = _require_result(session_id)
    filtered = result.model_copy(deep=True)
    filtered.hunks = filter_hunks(result.hunks, filter)
    return HTMLResponse(
        to_html_report(filtered),
        headers={
            "Content-Disposition": f'attachment; filename="compare-{session_id[:8]}.html"'
        },
    )


@router.get("/compare/{session_id}/export.mistakes.pdf")
def export_mistakes_pdf(session_id: str, filter: str = "all"):
    """Download a page/section-grouped PDF of mistakes and misspelling-style pairs."""
    result = _require_result(session_id)
    filtered = result.model_copy(deep=True)
    filtered.hunks = filter_hunks(result.hunks, filter)
    pdf_bytes = build_mistakes_pdf(filtered)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="mistakes-{session_id[:8]}.pdf"'
            )
        },
    )


@router.get("/compare/{session_id}/annotated/{side}")
def export_annotated_copy(session_id: str, side: str, filter: str = "all"):
    """
    Download an annotated *copy* of the left or right upload.
    Originals are never overwritten — annotation runs on in-memory copies.
    """
    if side not in {"left", "right"}:
        raise HTTPException(400, "side must be 'left' or 'right'")
    session = get_session(session_id)
    if session is None:
        raise HTTPException(404, "Session not found — run compare again")

    if side == "left":
        source = session.left_bytes
        name = session.left_name
        suffix = session.left_suffix
    else:
        source = session.right_bytes
        name = session.right_name
        suffix = session.right_suffix

    # Annotate a copy of the stored bytes (source buffer stays intact).
    outcome = annotate_copy(
        bytes(source),
        suffix,
        session.result,
        side,  # type: ignore[arg-type]
        filter_mode=filter,
        original_name=name,
    )
    if not outcome.supported:
        raise HTTPException(
            501,
            outcome.message or f"Annotated copies not available for {suffix}",
        )

    media = "application/pdf" if outcome.format == "pdf" else "application/octet-stream"
    return Response(
        content=outcome.data,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{outcome.filename}"',
            "X-Compare-Annotations": str(outcome.annotations),
            "X-Compare-Fallback-Notes": str(outcome.fallback_notes),
            "X-Compare-Annotate-Message": outcome.message[:200],
        },
    )
