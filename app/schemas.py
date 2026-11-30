from datetime import datetime
from pydantic import BaseModel, ConfigDict
from app.models.document import DocumentStatus
from app.models.question_set import Difficulty
from app.models.summary import SummaryKind


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    content_type: str | None
    size_bytes: int
    status: DocumentStatus
    error: str | None
    created_at: datetime


class SummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    kind: SummaryKind
    content: dict
    created_at: datetime


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    question: str
    options: list[str]
    correct_answer: str
    difficulty: Difficulty
    created_at: datetime
