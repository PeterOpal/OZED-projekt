import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.models.document import Document, DocumentStatus
from app.models.summary import Summary
from app.schemas import DocumentOut, SummaryOut
from app.services import summarizer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["summaries"])


def _run_summaries(document_id: int) -> None:
    db = SessionLocal()
    try:
        document = db.get(Document, document_id)
        if document is None:
            return
        summarizer.summarise(db, document)
    except Exception:
        logger.exception("summary run crashed for document %s", document_id)
    finally:
        db.close()


@router.post(
    "/{document_id}/summaries", response_model=DocumentOut, status_code=202
)
def regenerate_summaries(
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    if not document.content:
        raise HTTPException(
            status_code=409, detail="document has no extracted text yet"
        )
    if document.status is DocumentStatus.summarising:
        raise HTTPException(
            status_code=409, detail="summarisation already running"
        )

    background_tasks.add_task(_run_summaries, document_id)
    return document


@router.get("/{document_id}/summaries", response_model=list[SummaryOut])
def list_summaries(document_id: int, db: Session = Depends(get_db)):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")

    return (
        db.query(Summary)
        .filter(Summary.document_id == document_id)
        .order_by(Summary.created_at.desc())
        .all()
    )
