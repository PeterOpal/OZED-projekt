from typing import Literal

from pydantic import BaseModel, Field

from app.models.question_set import Difficulty


class Question(BaseModel):
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_answer: Literal["A", "B", "C", "D"]
    difficulty: Difficulty


class QuestionList(BaseModel):
    questions: list[Question]


PROMPT = """Write up to {{COUNT}} multiple-choice questions about the document below, for learning and repetition.

For every question give:
- question: one clear question, answerable from the text alone
- options: exactly four answer choices, in the order A, B, C, D
- correct_answer: the letter of the one correct option (A, B, C or D)
- difficulty: easy, medium or hard

Vary which letter is correct across the set, and do not cover the same point twice.
Do not ask about anything that is not in the document. If there is not enough material for {{COUNT}}, write fewer questions instead of inventing.
Write the questions and options in Slovak, but keep English technical terms, names and abbreviations as they are — do not translate them.

Document:
{{CONTENT}}"""