from pydantic import BaseModel

from app.models.question_set import Difficulty


class Question(BaseModel):
    question: str
    answer: str
    difficulty: Difficulty


class QuestionList(BaseModel):
    questions: list[Question]


PROMPT = """Write {{COUNT}} questions about the document below, for learning and repetition.

For every question give:
- question: one clear question, answerable from the text alone
- answer: the short answer, in one or two sentences
- difficulty: easy, medium or hard

Mix the difficulty across the set and do not cover the same point twice.
Do not ask about anything that is not in the document.

Document:
{{CONTENT}}"""