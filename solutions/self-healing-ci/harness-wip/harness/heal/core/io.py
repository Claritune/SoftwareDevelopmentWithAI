"""Deterministic file I/O for contract models (sorted keys, stable newlines)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import TypeVar

import yaml
from pydantic import BaseModel, TypeAdapter

M = TypeVar("M", bound=BaseModel)


def _dump(obj: object) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _plain(model: BaseModel) -> object:
    """JSON-ready dict without computed fields: they are derived again on read
    (contracts forbid extra keys, and a stored `verified` must never be trusted)."""
    return model.model_dump(mode="json", exclude_computed_fields=True)


def write_model(path: Path, model: BaseModel) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(_plain(model)), encoding="utf-8")
    return path


def read_model(path: Path, cls: type[M]) -> M:
    return cls.model_validate_json(path.read_text(encoding="utf-8"))


def write_models(path: Path, models: Iterable[BaseModel]) -> Path:
    """A JSON array of models (e.g. stages.json)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump([_plain(m) for m in models]), encoding="utf-8")
    return path


def read_models(path: Path, cls: type[M]) -> list[M]:
    return TypeAdapter(list[cls]).validate_json(path.read_text(encoding="utf-8"))  # type: ignore[valid-type]


def write_jsonl(path: Path, models: Iterable[BaseModel]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for m in models:
            fh.write(json.dumps(_plain(m), sort_keys=True, ensure_ascii=False) + "\n")
    return path


def read_jsonl(path: Path, cls: type[M]) -> list[M]:
    out: list[M] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(cls.model_validate_json(line))
    return out


def write_json(path: Path, obj: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(obj), encoding="utf-8")
    return path


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def write_yaml(path: Path, obj: object, header: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(obj, sort_keys=True, allow_unicode=True)
    path.write_text(header + body, encoding="utf-8")
    return path


def read_yaml(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8"))
