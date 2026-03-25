"""User-Agent pool persistence."""

from __future__ import annotations

import json
import os

from fake_useragent import UserAgent


def load_or_create_user_agent_pool(
    path: str,
    pool_size: int,
    ua: UserAgent | None = None,
) -> list[str]:
    ua = ua or UserAgent()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and all(isinstance(x, str) for x in data):
            return data
    pool = [ua.random for _ in range(pool_size)]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pool, f, indent=0)
    return pool


def persist_user_agents(path: str, agents: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(agents, f, indent=0)
