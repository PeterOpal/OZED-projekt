from pydantic import BaseModel


class KeyTerm(BaseModel):
    label: str
    explanation: str


class KeyTerms(BaseModel):
    items: list[KeyTerm]


PROMPT = """Extract the key concepts, technical terms and definitions from the document below.

For every item give:
- label: the term, concept or definition being explained, kept short
- explanation: what it means, in one to three sentences, using the document's own wording where possible

Cover the main ideas of the whole text, not only its beginning.
Do not invent items that are not in the text.

Document:
{{CONTENT}}"""


MERGE_PROMPT = """The items below were extracted from different parts of the same document.

Merge them into one list:
- one entry per distinct concept, no repeats
- entries about the same thing become a single label and explanation
- keep the document's own wording and add nothing new

Items:
{{ITEMS}}"""
