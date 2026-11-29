"""Split text into chunks that fit the model's context window."""

from __future__ import annotations

import re

CHARS_PER_TOKEN = 4
PROMPT_RESERVE_TOKENS = 512
OUTPUT_RESERVE_TOKENS = 1024
OVERLAP_TOKENS = 128

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_TRAILING_SPACES = re.compile(r"[ \t]+$", re.MULTILINE)
_EXCESS_NEWLINES = re.compile(r"\n{3,}")


class ChunkingError(ValueError):
    pass

def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _TRAILING_SPACES.sub("", text)
    text = _EXCESS_NEWLINES.sub("\n\n", text)
    return text.strip()

def chunk_budget_chars(
    num_ctx: int,
    *,
    prompt_tokens: int = PROMPT_RESERVE_TOKENS,
    output_tokens: int = OUTPUT_RESERVE_TOKENS,
    chars_per_token: int = CHARS_PER_TOKEN,
) -> int:
    if num_ctx <= 0:
        raise ChunkingError(f"num_ctx must be positive, got {num_ctx}")
    usable = num_ctx - prompt_tokens - output_tokens
    if usable <= 0:
        raise ChunkingError(
            f"num_ctx {num_ctx} leaves no room: {prompt_tokens} prompt + "
            f"{output_tokens} output tokens reserved"
        )
    return usable * chars_per_token


def chunk_overlap_chars(
    max_chars: int,
    *,
    overlap_tokens: int = OVERLAP_TOKENS,
    chars_per_token: int = CHARS_PER_TOKEN,
) -> int:
    if max_chars <= 0:
        raise ChunkingError(f"max_chars must be positive, got {max_chars}")
    return min(overlap_tokens * chars_per_token, max_chars // 4)


def needs_chunking(text: str, *, max_chars: int) -> bool:
    if max_chars <= 0:
        raise ChunkingError(f"max_chars must be positive, got {max_chars}")
    return len(normalize(text)) > max_chars


def chunk_text(text: str, *, max_chars: int, overlap_chars: int = 0) -> list[str]:
    if max_chars <= 0:
        raise ChunkingError(f"max_chars must be positive, got {max_chars}")
    if overlap_chars < 0:
        raise ChunkingError(f"overlap_chars must not be negative, got {overlap_chars}")
    if overlap_chars >= max_chars:
        raise ChunkingError(
            f"overlap_chars {overlap_chars} must be smaller than max_chars {max_chars}"
        )

    body = normalize(text)
    if not body:
        return []
    if len(body) <= max_chars:
        return [body]

    # Leave room for the overlap prefix and its separator inside every chunk.
    unit_budget = max_chars - overlap_chars - 2
    if unit_budget <= 0:
        raise ChunkingError(
            f"max_chars {max_chars} is too small for an overlap of {overlap_chars}"
        )
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for unit in _units(body, unit_budget):
        addition = len(unit) + (2 if current else 0)
        if current and size + addition > unit_budget:
            finished = "\n\n".join(current)
            chunks.append(finished)
            tail = _tail(finished, overlap_chars)
            current = [tail, unit] if tail else [unit]
            size = len(tail) + 2 + len(unit) if tail else len(unit)
        else:
            current.append(unit)
            size += addition
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_document(
    text: str,
    num_ctx: int,
    *,
    prompt_tokens: int = PROMPT_RESERVE_TOKENS,
    output_tokens: int = OUTPUT_RESERVE_TOKENS,
) -> list[str]:
    max_chars = chunk_budget_chars(
        num_ctx, prompt_tokens=prompt_tokens, output_tokens=output_tokens
    )
    return chunk_text(
        text, max_chars=max_chars, overlap_chars=chunk_overlap_chars(max_chars)
    )


def _units(text: str, budget: int) -> list[str]:
    units: list[str] = []
    for paragraph in _PARAGRAPH_BREAK.split(text):
        paragraph = paragraph.strip()
        if paragraph:
            units.extend(_split_block(paragraph, budget))
    return units


def _split_block(block: str, budget: int) -> list[str]:
    if len(block) <= budget:
        return [block]

    pieces: list[str] = []
    buffer = ""
    for sentence in _SENTENCE_END.split(block):
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > budget:
            if buffer:
                pieces.append(buffer)
                buffer = ""
            pieces.extend(_hard_wrap(sentence, budget))
        elif buffer and len(buffer) + 1 + len(sentence) <= budget:
            buffer = f"{buffer} {sentence}"
        else:
            if buffer:
                pieces.append(buffer)
            buffer = sentence
    if buffer:
        pieces.append(buffer)
    return pieces


def _hard_wrap(text: str, budget: int) -> list[str]:
    # Cut on the last space before the limit; mid-word only when there is none.
    pieces: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + budget, length)
        if end < length:
            space = text.rfind(" ", start, end)
            if space > start:
                end = space
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        start = end
        while start < length and text[start] == " ":
            start += 1
    return pieces


def _tail(text: str, overlap_chars: int) -> str:
    if overlap_chars <= 0 or not text:
        return ""
    tail = text[-overlap_chars:]
    space = tail.find(" ")
    if space != -1:
        tail = tail[space + 1 :]
    return tail.strip()
