import logging
import time
import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, get_db
from app.models.document import Document, DocumentStatus
from app.models.space import Space
from app.schemas import DocumentOut
from app.services import chunking, extraction, question_gen, summarizer

router = APIRouter(prefix="/documents", tags=["documents"])

logger = logging.getLogger(__name__)


def _process_document(document_id: int) -> None:
    """Extract text, then summarise. Runs after the response is sent."""
    db = SessionLocal()
    try:
        document = db.get(Document, document_id)
        if document is None:
            return

        document.status = DocumentStatus.extracting
        db.commit()

        started = time.perf_counter()
        logger.info("extracting document %s (%s)", document.id, document.filename)
        try:
            document.content = extraction.extract_text(Path(document.storage_path))
            document.status = DocumentStatus.extracted
            db.commit()
            logger.info(
                "document %s extracted in %.1fs: %d chars",
                document.id,
                time.perf_counter() - started,
                len(document.content or ""),
            )
        except Exception as exc:
            logger.exception("extraction failed for document %s", document.id)
            document.status = DocumentStatus.failed
            document.error = str(exc)
            db.commit()
            return

        text = (document.content or "").strip()
        min_chars = settings.min_text_tokens * chunking.CHARS_PER_TOKEN
        if len(text) <= min_chars:
            logger.warning(
                "document %s has too little text: %d chars", document.id, len(text)
            )
            document.status = DocumentStatus.unprocessable
            document.error = (
                f"text too short: {len(text)} chars, need more than {min_chars}"
                if text
                else "no text could be extracted"
            )
            db.commit()
            return

        if not summarizer.summarise(db, document):
            return
        question_gen.generate_questions(db, document, settings.questions_count)
    finally:
        db.close()


def _store_upload(file: UploadFile) -> tuple[Path, int]:
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "").suffix.lower()
    target = settings.uploads_dir / f"{uuid.uuid4().hex}{suffix}"

    size = 0
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    with target.open("wb") as buffer:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                target.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"file too large: {file.filename} ({size / 1024 / 1024:.1f} MB > {settings.max_upload_size_mb} MB)",
                )
            buffer.write(chunk)

    return target, size


@router.post("", response_model=list[DocumentOut], status_code=202)
def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    space_id: int = Query(...),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="no files uploaded")

    if db.get(Space, space_id) is None:
        raise HTTPException(status_code=404, detail="space not found")

    for file in files:
        if not extraction.is_supported(file.filename or ""):
            raise HTTPException(
                status_code=415,
                detail=f"unsupported file type: {file.filename}",
            )

    saved: list[tuple[UploadFile, Path, int]] = []
    for file in files:
        path, size = _store_upload(file)
        saved.append((file, path, size))
        if size == 0:
            for _, saved_path, _ in saved:
                saved_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=400, detail=f"empty file: {file.filename}"
            )

    stored: list[Document] = []
    for file, path, size in saved:
        document = Document(
            space_id=space_id,
            filename=file.filename or path.name,
            content_type=file.content_type,
            size_bytes=size,
            storage_path=str(path),
            status=DocumentStatus.uploaded,
        )
        db.add(document)
        stored.append(document)

    db.commit()
    for document in stored:
        db.refresh(document)
        background_tasks.add_task(_process_document, document.id)

    return stored


_BUSY = {
    DocumentStatus.uploaded,
    DocumentStatus.extracting,
    DocumentStatus.summarising,
    DocumentStatus.generating_questions,
}


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=202)
def reprocess_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    if document.status in _BUSY:
        raise HTTPException(status_code=409, detail="document is still being processed")

    background_tasks.add_task(_process_document, document_id)
    return document


@router.get("", response_model=list[DocumentOut])
def list_documents(
    space_id: int | None = Query(None), db: Session = Depends(get_db)
):
    query = db.query(Document)
    if space_id is not None:
        query = query.filter(Document.space_id == space_id)
    return query.order_by(Document.created_at.desc()).all()


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, db: Session = Depends(get_db)):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    return document


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: int, db: Session = Depends(get_db)):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")

    Path(document.storage_path).unlink(missing_ok=True)
    db.delete(document)
    db.commit()
