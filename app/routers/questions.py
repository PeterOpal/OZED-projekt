import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.models.document import Document, DocumentStatus
from app.models.question_set import Question
from app.schemas import DocumentOut, QuestionOut
from app.services import question_gen

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["questions"])


def _run_questions(document_id: int, count: int) -> None:
    db = SessionLocal()
    try:
        document = db.get(Document, document_id)
        if document is None:
            return
        question_gen.generate_questions(db, document, count)
    except Exception:
        logger.exception(
            "question generation crashed for document %s", document_id
        )
    finally:
        db.close()


@router.post(
    "/{document_id}/questions", response_model=DocumentOut, status_code=202
)
def generate_questions(
    document_id: int,
    background_tasks: BackgroundTasks,
    count: int = Query(..., ge=1),
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    if not document.content:
        raise HTTPException(
            status_code=409, detail="document has no extracted text yet"
        )
    if document.status is DocumentStatus.generating_questions:
        raise HTTPException(
            status_code=409, detail="question generation already running"
        )

    background_tasks.add_task(_run_questions, document_id, count)
    return document


@router.get("/{document_id}/questions", response_model=list[QuestionOut])
def list_questions(document_id: int, db: Session = Depends(get_db)):
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")

    return (
        db.query(Question)
        .filter(Question.document_id == document_id)
        .order_by(Question.created_at.desc())
        .all()
    )
