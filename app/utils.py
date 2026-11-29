import json
from datetime import datetime, timezone

from pydantic import BaseModel

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def render(template: str, **values: object) -> str:
    for key, value in values.items():
        template = template.replace("{{" + key.upper() + "}}", _as_text(value))
    return template


def _as_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list, tuple, BaseModel)):
        return json.dumps(_plain(value), ensure_ascii=False, indent=1)
    return str(value)


def _plain(value: object) -> object:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value
