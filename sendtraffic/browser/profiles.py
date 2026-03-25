"""Behavior profiles for mouse, typing, scroll, and session timing."""

from __future__ import annotations

import random
from typing import Any


def generate_browser_behavior_profiles(count: int = 50) -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    for _ in range(count):
        profiles.append(
            {
                "typing_speed": random.uniform(0.05, 0.3),
                "mouse_speed": random.uniform(0.5, 2.0),
                "click_accuracy": random.uniform(0.8, 1.0),
                "scroll_behavior": random.choice(["smooth", "page-by-page", "none"]),
                "session_duration": random.randint(30, 600),
                "think_time": random.uniform(0.5, 3.0),
            }
        )
    return profiles
