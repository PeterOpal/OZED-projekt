"""Server-rendered web UI (Jinja2 + HTMX) on top of the JSON API.

Pages live under /ui. Actions reuse the API route functions so the rules
(supported formats, 409 while busy, ...) stay in one place.
"""

from urllib.parse import quote

import nh3
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import BASE_DIR
from app.db import get_db
from app.models.document import Document, DocumentStatus
from app.models.question_set import Question
from app.models.space import Space
from app.models.summary import Summary, SummaryKind
from app.routers import documents as documents_api
from app.routers import questions as questions_api
from app.routers import spaces as spaces_api
from app.routers import summaries as summaries_api
from app.schemas import SpaceCreate

router = APIRouter(prefix="/ui", include_in_schema=False)
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")

BUSY = {
    DocumentStatus.uploaded,
    DocumentStatus.extracting,
    DocumentStatus.extracted,
    DocumentStatus.summarising,
    DocumentStatus.generating_questions,
}

STATUS_LABELS = {
    DocumentStatus.uploaded: "Čaká na spracovanie",
    DocumentStatus.extracting: "Extrahuje sa text",
    DocumentStatus.extracted: "Text extrahovaný",
    DocumentStatus.summarising: "Generuje sa zhrnutie",
    DocumentStatus.generating_questions: "Generujú sa otázky",
    DocumentStatus.ready: "Hotovo",
    DocumentStatus.failed: "Zlyhalo",
    DocumentStatus.unprocessable: "Nedá sa spracovať",
}

# Slovak messages for the API errors a user can run into from the UI.
ERROR_MESSAGES = {
    "space still has documents": "Space obsahuje dokumenty. Najprv ich zmažte.",
    "document is still being processed": "Dokument sa ešte spracúva.",
    "document has no extracted text yet": "Dokument zatiaľ nemá extrahovaný text.",
    "summarisation already running": "Zhrnutie sa už generuje.",
    "question generation already running": "Otázky sa už generujú.",
}

templates.env.globals["STATUS_LABELS"] = STATUS_LABELS


def _message(exc: HTTPException) -> str:
    detail = str(exc.detail)
    if detail in ERROR_MESSAGES:
        return ERROR_MESSAGES[detail]
    if detail.startswith("unsupported file type"):
        return f"Nepodporovaný formát súboru: {detail.split(': ', 1)[-1]}"
    if detail.startswith("file too large"):
        return f"Súbor je príliš veľký: {detail.split(': ', 1)[-1]}"
    if detail.startswith("empty file"):
        return f"Súbor je prázdny: {detail.split(': ', 1)[-1]}"
    return detail


def _redirect(path: str, error: str | None = None) -> RedirectResponse:
    if error:
        path = f"{path}?error={quote(error)}"
    return RedirectResponse(path, status_code=303)


def _get_document(db: Session, document_id: int) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    return document


def _card_context(db: Session, document: Document, **extra) -> dict:
    latest: dict[SummaryKind, Summary] = {}
    for summary in (
        db.query(Summary)
        .filter(Summary.document_id == document.id)
        .order_by(Summary.created_at.desc())
    ):
        latest.setdefault(summary.kind, summary)

    full = latest.get(SummaryKind.full)
    concepts = latest.get(SummaryKind.concepts)
    question_count = (
        db.query(func.count(Question.id))
        .filter(Question.document_id == document.id)
        .scalar()
    )
    return {
        "doc": document,
        "busy": document.status in BUSY or extra.get("pending", False),
        # The model writes HTML; strip anything outside the safe tag set.
        "summary_html": nh3.clean(full.content.get("summary", "")) if full else "",
        "concepts": concepts.content.get("items", []) if concepts else [],
        "question_count": question_count,
        **extra,
    }


def _card(request: Request, db: Session, document: Document, **extra) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/document.html", _card_context(db, document, **extra)
    )


# --- spaces -----------------------------------------------------------------


@router.get("", response_class=HTMLResponse)
def spaces_page(request: Request, error: str | None = None, db: Session = Depends(get_db)):
    counts = dict(
        db.query(Document.space_id, func.count(Document.id))
        .group_by(Document.space_id)
        .all()
    )
    spaces = spaces_api.list_spaces(db)
    return templates.TemplateResponse(
        request,
        "spaces.html",
        {"spaces": spaces, "counts": counts, "error": error},
    )


@router.post("/spaces")
def create_space(name: str = Form(...), db: Session = Depends(get_db)):
    name = name.strip()
    if not name:
        return _redirect("/ui", "Zadajte názov space.")
    space = spaces_api.create_space(SpaceCreate(name=name[:120]), db)
    return RedirectResponse(f"/ui/spaces/{space.id}", status_code=303)


@router.post("/spaces/{space_id}/delete")
def delete_space(space_id: int, db: Session = Depends(get_db)):
    try:
        spaces_api.delete_space(space_id, db)
    except HTTPException as exc:
        return _redirect("/ui", _message(exc))
    return RedirectResponse("/ui", status_code=303)


@router.get("/spaces/{space_id}", response_class=HTMLResponse)
def space_page(
    request: Request,
    space_id: int,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    space = spaces_api.get_space(space_id, db)
    docs = documents_api.list_documents(space_id, db)
    cards = [_card_context(db, doc) for doc in docs]
    return templates.TemplateResponse(
        request, "space.html", {"space": space, "cards": cards, "error": error}
    )


@router.post("/spaces/{space_id}/upload")
def upload(
    space_id: int,
    background_tasks: BackgroundTasks,
    files: list[UploadFile | str] = File(default=[]),
    db: Session = Depends(get_db),
):
    # A file input with nothing selected still sends one part with an empty
    # filename, which arrives as a plain string instead of an UploadFile.
    files = [f for f in files if not isinstance(f, str) and f.filename]
    target = f"/ui/spaces/{space_id}"
    if not files:
        return _redirect(target, "Vyberte aspoň jeden súbor.")
    try:
        documents_api.upload_documents(background_tasks, files, space_id, db)
    except HTTPException as exc:
        return _redirect(target, _message(exc))
    # FastAPI attaches background_tasks to this response, so processing starts.
    return RedirectResponse(target, status_code=303)


# --- documents (HTMX partials) ----------------------------------------------


@router.get("/documents/{document_id}/card", response_class=HTMLResponse)
def document_card(request: Request, document_id: int, db: Session = Depends(get_db)):
    return _card(request, db, _get_document(db, document_id))


@router.get("/documents/{document_id}/status", response_class=HTMLResponse)
def document_status(request: Request, document_id: int, db: Session = Depends(get_db)):
    """Polled while a document is busy. Once it is done, tell the card to reload."""
    document = _get_document(db, document_id)
    busy = document.status in BUSY
    response = templates.TemplateResponse(
        request, "partials/badge.html", {"doc": document, "busy": busy}
    )
    if not busy:
        response.headers["HX-Trigger"] = f"doc-done-{document.id}"
    return response


def _action(request: Request, db: Session, document_id: int, call) -> HTMLResponse:
    document = _get_document(db, document_id)
    try:
        call(document)
    except HTTPException as exc:
        return _card(request, db, document, action_error=_message(exc))
    # The background task has not started yet, so show the card as busy.
    return _card(request, db, document, pending=True)


@router.post("/documents/{document_id}/reprocess", response_class=HTMLResponse)
def reprocess(
    request: Request,
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return _action(
        request, db, document_id,
        lambda d: documents_api.reprocess_document(d.id, background_tasks, db),
    )


@router.post("/documents/{document_id}/summaries", response_class=HTMLResponse)
def regenerate_summaries(
    request: Request,
    document_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return _action(
        request, db, document_id,
        lambda d: summaries_api.regenerate_summaries(d.id, background_tasks, db),
    )


@router.post("/documents/{document_id}/questions", response_class=HTMLResponse)
def regenerate_questions(
    request: Request,
    document_id: int,
    background_tasks: BackgroundTasks,
    count: int = Form(15, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return _action(
        request, db, document_id,
        lambda d: questions_api.generate_questions(d.id, background_tasks, count, db),
    )


@router.post("/documents/{document_id}/delete", response_class=HTMLResponse)
def delete_document(document_id: int, db: Session = Depends(get_db)):
    documents_api.delete_document(document_id, db)
    return HTMLResponse("")  # HTMX swaps the card for nothing
