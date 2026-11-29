import json
import logging
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

class OllamaError(RuntimeError):
    pass

def _request(prompt: str, format_value: str | dict | None = None) -> str:
    payload = {
        "model": settings.llm_model,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {"num_ctx": settings.llm_num_ctx},
    }
    if format_value is not None:
        payload["format"] = format_value

    logger.debug(
        "ollama request: model=%s chars=%d",
        settings.llm_model,
        len(prompt),
    )
    started = time.perf_counter()

    try:
        with httpx.Client(
            base_url=settings.ollama_url, timeout=settings.llm_timeout
        ) as client:
            response = client.post("/api/generate", json=payload)
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPStatusError as exc:
        logger.error(
            "ollama http %s in %.1fs: %s",
            exc.response.status_code,
            time.perf_counter() - started,
            exc.response.text[:500],
        )
        raise OllamaError(f"Ollama request failed: {exc}") from exc
    except httpx.HTTPError as exc:
        logger.error(
            "ollama request failed after %.1fs: %s",
            time.perf_counter() - started,
            exc,
        )
        raise OllamaError(f"Ollama request failed: {exc}") from exc
    except ValueError as exc:
        raise OllamaError("Ollama returned an unreadable response") from exc

    took = time.perf_counter() - started

    if not isinstance(body, dict):
        logger.error("ollama reply was not an object: %r", body)
        raise OllamaError("Ollama returned an unreadable response")

    if not body.get("response"):
        logger.error("ollama empty response in %.1fs (%s)", took, _describe(body))
        detail = "text went into thinking" if body.get("thinking") else "no text at all"
        raise OllamaError(f"Ollama returned an empty response ({detail}; {_describe(body)})")

    logger.info(
        "ollama ok in %.1fs: prompt_tokens=%s/%d answer_tokens=%s answer_chars=%d",
        took,
        body.get("prompt_eval_count"),
        settings.llm_num_ctx,
        body.get("eval_count"),
        len(body["response"]),
    )
    return body["response"]


def _describe(body: dict) -> str:
    return (
        f"done_reason={body.get('done_reason')} "
        f"prompt_tokens={body.get('prompt_eval_count')}/{settings.llm_num_ctx} "
        f"answer_tokens={body.get('eval_count')} "
        f"thinking_chars={len(body.get('thinking') or '')}"
    )


def generate(prompt: str) -> str:
    return _request(prompt)


def generate_json(prompt: str) -> dict:
    text = _request(prompt, "json")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        logger.warning("model returned invalid JSON: %s", text[:200])
        raise OllamaError(f"model did not return valid JSON: {text[:200]}") from exc

    if not isinstance(parsed, dict):
        raise OllamaError("model returned JSON that is not an object")

    return parsed


def generate_model(prompt: str, model: type[T]) -> T:
    schema = model.model_json_schema()
    # The schema goes into the prompt too: it names the keys the model must fill.
    grounded = (
        f"{prompt}\n\nReturn one JSON object with exactly these fields:\n"
        f"{json.dumps(schema, indent=2)}"
    )
    text = _request(grounded, schema)

    try:
        return model.model_validate_json(text)
    except ValidationError as exc:
        logger.warning("model output did not match %s: %s", model.__name__, exc)
        raise OllamaError(
            f"model output did not match {model.__name__}: {exc}"
        ) from exc
