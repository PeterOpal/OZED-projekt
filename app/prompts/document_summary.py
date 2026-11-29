from pydantic import BaseModel


class DocumentSummary(BaseModel):
    summary: str


PROMPT = """Summarise the document below.

Write one flowing summary in plain paragraphs, covering its main points in the order they appear.
Keep it as short as the content allows, and do not add anything that is not in the document.

Document:
{{CONTENT}}"""

