import logging
import time

from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import Document, DocumentStatus
from app.models.summary import Summary, SummaryKind
from app.prompts import document_summary, key_terms
from app.services import chunking, ollama_client
from app.utils import render

logger = logging.getLogger(__name__)

MAX_MERGE_PASSES = 4

class SummariserError(RuntimeError):
    pass

def summarise(db: Session, document: Document) -> list[Summary]:
    if not document.content or not document.content.strip():
        raise SummariserError("document has no extracted text")

    document.status = DocumentStatus.summarising
    document.error = None
    db.commit()

    logger.info(
        "summarising document %s: %d chars", document.id, len(document.content)
    )
    started = time.perf_counter()

    try:
        terms = _key_terms(document.content)
        full = _full_summary(document.content)
    except Exception as exc:
        logger.exception(
            "summarisation failed for document %s after %.1fs",
            document.id,
            time.perf_counter() - started,
        )
        document.status = DocumentStatus.failed
        document.error = str(exc)
        db.commit()
        return []

    rows = [
        Summary(
            document_id=document.id,
            kind=SummaryKind.concepts,
            content=terms.model_dump(mode="json"),
        ),
        Summary(
            document_id=document.id,
            kind=SummaryKind.full,
            content=full.model_dump(mode="json"),
        ),
    ]
    db.add_all(rows)
    document.status = DocumentStatus.ready
    db.commit()

    logger.info(
        "document %s ready in %.1fs: %d key terms, summary %d chars",
        document.id,
        time.perf_counter() - started,
        len(terms.items),
        len(full.summary),
    )
    return rows

def _key_terms(content: str) -> key_terms.KeyTerms:
    chunks = chunking.chunk_document(content, settings.llm_num_ctx)
    logger.info("key terms: %d chunk(s) from %d chars", len(chunks), len(content))

    items: list[key_terms.KeyTerm] = []
    for index, chunk in enumerate(chunks, start=1):
        started = time.perf_counter()
        result = ollama_client.generate_model(
            render(key_terms.PROMPT, content=chunk), key_terms.KeyTerms
        )
        items.extend(result.items)
        logger.info(
            "key terms chunk %d/%d: %d chars, %d items, %.1fs",
            index,
            len(chunks),
            len(chunk),
            len(result.items),
            time.perf_counter() - started,
        )

    if len(chunks) > 1:
        items = _merge_terms(items)

    return key_terms.KeyTerms(items=items)

def _merge_terms(items: list[key_terms.KeyTerm]) -> list[key_terms.KeyTerm]:
    # Batches are sized by the same char budget the chunker uses.
    budget = chunking.chunk_budget_chars(settings.llm_num_ctx)
    current = items
    logger.info("merging %d key terms", len(current))

    for pass_number in range(MAX_MERGE_PASSES):
        batches = _batch_items(current, budget)
        logger.debug(
            "merge pass %d: %d items in %d batch(es)",
            pass_number + 1,
            len(current),
            len(batches),
        )
        if len(batches) == 1:
            return _merge_batch(batches[0])

        merged: list[key_terms.KeyTerm] = []
        for batch in batches:
            merged.extend(_merge_batch(batch))
        if len(merged) >= len(current):
            break
        current = merged

    return _dedupe(current)

def _merge_batch(batch: list[key_terms.KeyTerm]) -> list[key_terms.KeyTerm]:
    if len(batch) < 2:
        return batch
    result = ollama_client.generate_model(
        render(key_terms.MERGE_PROMPT, items=batch), key_terms.KeyTerms
    )
    return result.items

def _batch_items(
    items: list[key_terms.KeyTerm], budget: int
) -> list[list[key_terms.KeyTerm]]:
    batches: list[list[key_terms.KeyTerm]] = []
    current: list[key_terms.KeyTerm] = []
    size = 0
    for item in items:
        length = len(item.label) + len(item.explanation) + 40
        if current and size + length > budget:
            batches.append(current)
            current, size = [item], length
        else:
            current.append(item)
            size += length
    if current:
        batches.append(current)
    return batches

def _dedupe(items: list[key_terms.KeyTerm]) -> list[key_terms.KeyTerm]:
    seen: set[str] = set()
    kept: list[key_terms.KeyTerm] = []
    for item in items:
        key = item.label.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept

def _full_summary(content: str) -> document_summary.DocumentSummary:
    chunks = chunking.chunk_document(content, settings.llm_num_ctx)
    logger.info("full summary: %d chunk(s) from %d chars", len(chunks), len(content))
    if len(chunks) == 1:
        return _summarise_chunk(chunks[0])

    parts = [_summarise_chunk(chunk).summary for chunk in chunks]
    # Summaries of summaries, until the text fits the window again.
    text = "\n\n".join(parts)
    budget = chunking.chunk_budget_chars(settings.llm_num_ctx)
    for pass_number in range(MAX_MERGE_PASSES):
        if len(text) <= budget:
            break
        logger.info(
            "combining summaries, pass %d: %d chars", pass_number + 1, len(text)
        )
        pieces = chunking.chunk_text(text, max_chars=budget)
        text = "\n\n".join(_summarise_chunk(piece).summary for piece in pieces)

    return document_summary.DocumentSummary(summary=text)

def _summarise_chunk(chunk: str) -> document_summary.DocumentSummary:
    return ollama_client.generate_model(
        render(document_summary.PROMPT, content=chunk),
        document_summary.DocumentSummary,
    )
