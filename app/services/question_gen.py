import logging
import time

from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import Document, DocumentStatus
from app.models.question_set import Question
from app.prompts import questions
from app.services import chunking, ollama_client
from app.utils import render

logger = logging.getLogger(__name__)


class QuestionGenError(RuntimeError):
    pass


def generate_questions(db: Session, document: Document, count: int) -> list[Question]:
    if count <= 0:
        raise QuestionGenError("count must be positive")
    if not document.content or not document.content.strip():
        raise QuestionGenError("document has no extracted text")

    document.status = DocumentStatus.generating_questions
    document.error = None
    db.commit()

    logger.info(
        "generating %d questions for document %s: %d chars",
        count, document.id, len(document.content),
    )
    started = time.perf_counter()

    try:
        generated = _generate(document.content, count)
    except Exception as exc:
        logger.exception(
            "question generation failed for document %s after %.1fs",
            document.id, time.perf_counter() - started,
        )
        document.status = DocumentStatus.failed
        document.error = str(exc)
        db.commit()
        return []

    db.query(Question).filter(Question.document_id == document.id).delete()
    rows = [
        Question(
            document_id=document.id,
            question=item.question,
            options=item.options,
            correct_answer=item.correct_answer,
            difficulty=item.difficulty,
        )
        for item in generated
    ]
    db.add_all(rows)
    document.status = DocumentStatus.ready
    db.commit()

    logger.info(
        "document %s ready: %d questions in %.1fs",
        document.id, len(rows), time.perf_counter() - started,
    )
    return rows


def _generate(content: str, count: int) -> list[questions.Question]:
    chunks = chunking.chunk_document(content, settings.llm_num_ctx)
    logger.info("questions: %d chunk(s) from %d chars", len(chunks), len(content))

    shares = _share_counts(count, len(chunks))
    generated: list[questions.Question] = []
    for index, chunk in enumerate(chunks):
        share = shares[index]
        if share <= 0:
            continue
        started = time.perf_counter()
        result = ollama_client.generate_model(
            render(questions.PROMPT, count=share, content=chunk),
            questions.QuestionList,
        )
        generated.extend(result.questions)
        logger.info(
            "questions chunk %d/%d: %d asked, %d got, %.1fs",
            index + 1, len(chunks), share, len(result.questions),
            time.perf_counter() - started,
        )

    return _dedupe(generated)[:count]


def _share_counts(count: int, chunks: int) -> list[int]:
    base, remainder = divmod(count, chunks)
    return [base + (1 if index < remainder else 0) for index in range(chunks)]


def _dedupe(items: list[questions.Question]) -> list[questions.Question]:
    seen: set[str] = set()
    kept: list[questions.Question] = []
    for item in items:
        key = item.question.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept
