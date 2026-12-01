from pydantic import BaseModel


class DocumentSummary(BaseModel):
    summary: str


PROMPT = """Write a detailed study summary of the document below, in Slovak.

Cover the main points in the order they appear, with the important facts, arguments, definitions and examples.
Write complete, self-contained sentences a student can study from; do not leave points out or compress them.
Write in Slovak, but keep English technical terms, names and abbreviations as they are — do not translate them.
Do not add anything that is not in the document.

Format the summary as HTML, using only basic tags:
- <h2> and <h3> for section headings
- <p> for paragraphs
- <ul>, <ol> and <li> for lists
- <strong>, <em> and <code> for emphasis

Return only the body content — no <html>, <head> or <body> tags, and no Markdown.

Document:
{{CONTENT}}"""

