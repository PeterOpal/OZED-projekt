import logging
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, get_db
from app.models.document import Document, DocumentStatus
from app.schemas import DocumentOut
from app.services import extraction, question_gen, summarizer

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

        summarizer.summarise(db, document)
        question_gen.generate_questions(db, document, settings.questions_count)
    finally:
        db.close()


def _store_upload(file: UploadFile) -> tuple[Path, int]:
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "").suffix.lower()
    target = settings.uploads_dir / f"{uuid.uuid4().hex}{suffix}"

    size = 0
    with target.open("wb") as buffer:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            buffer.write(chunk)

    return target, size


@router.post("", response_model=list[DocumentOut], status_code=202)
def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="no files uploaded")

    for file in files:
        if not extraction.is_supported(file.filename or ""):
            raise HTTPException(
                status_code=415,
                detail=f"unsupported file type: {file.filename}",
            )

    stored: list[Document] = []
    for file in files:
        path, size = _store_upload(file)
        document = Document(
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


@router.get("", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    return db.query(Document).order_by(Document.created_at.desc()).all()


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
