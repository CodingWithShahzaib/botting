"""Load/save ``Config`` as JSON (CLI and GUI presets)."""

from __future__ import annotations

import json
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from sendtraffic.config import Config

SCHEMA_VERSION = 1

_TUPLE_FIELDS = frozenset(
    {
        "delay_range_sec",
        "pre_request_delay_sec",
        "browser_delay_range_sec",
        "browser_initial_pause_range_sec",
        "browser_reading_time_sec",
        "browser_extra_latency_ms",
    }
)


def _jsonable_config_dict(c: Config) -> dict[str, Any]:
    return asdict(c)


def config_to_jsonable(c: Config) -> dict[str, Any]:
    """Wrap config for on-disk format (version + payload)."""
    return {"schema_version": SCHEMA_VERSION, "config": _jsonable_config_dict(c)}


def config_from_jsonable(data: dict[str, Any]) -> Config:
    """
    Parse preset JSON. Accepts either ``{\"schema_version\": 1, \"config\": {...}}``
    or a bare config object (same keys as ``Config``).
    """
    inner = data.get("config", data) if "schema_version" in data else data
    if not isinstance(inner, dict):
        raise ValueError("Preset must be a JSON object")

    names = {f.name for f in fields(Config)}
    raw: dict[str, Any] = {}
    for k, v in inner.items():
        if k not in names:
            continue
        if k in _TUPLE_FIELDS and isinstance(v, list):
            raw[k] = tuple(v)
        else:
            raw[k] = v

    if "transport" in raw and raw["transport"] not in ("requests", "browser"):
        raise ValueError(f"Invalid transport: {raw['transport']!r}")
    if "browser_scroll_style" in raw and raw["browser_scroll_style"] not in (
        "profile",
        "percentiles",
    ):
        raise ValueError(f"Invalid browser_scroll_style: {raw['browser_scroll_style']!r}")

    return Config(**{k: raw[k] for k in names if k in raw})


def load_preset_path(path: str | Path) -> Config:
    p = Path(path)
    with p.open(encoding="utf-8") as f:
        data = json.load(f)
    return config_from_jsonable(data)


def save_preset_path(path: str | Path, c: Config) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        json.dump(config_to_jsonable(c), f, indent=2)
        f.write("\n")
