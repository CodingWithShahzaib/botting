"""Human-like mouse, typing, scroll, and composite browsing actions."""

from __future__ import annotations

import logging
import math
import random
import time
from typing import Any, Callable

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By

from sendtraffic.browser.url_helpers import is_internal_link, resolve_link_href
from sendtraffic.config import Config

logger = logging.getLogger(__name__)


def human_like_mouse_movement(driver: Any, element: Any, behavior: dict[str, Any]) -> None:
    actions = ActionChains(driver)
    location = element.location
    size = element.size

    x_offset = random.randint(0, max(0, size["width"] - 1))
    y_offset = random.randint(0, max(0, size["height"] - 1))
    target_x = location["x"] + x_offset
    target_y = location["y"] + y_offset

    start_x = random.randint(0, 1920)
    start_y = random.randint(0, 1080)

    distance = math.hypot(target_x - start_x, target_y - start_y)
    speed = max(behavior["mouse_speed"], 0.1)
    steps = max(3, int(distance / (speed * 10)))

    cur_x, cur_y = start_x, start_y
    for i in range(steps):
        x = start_x + (target_x - start_x) * (i / max(steps - 1, 1)) + random.uniform(
            -20, 20
        )
        y = start_y + (target_y - start_y) * (i / max(steps - 1, 1)) + random.uniform(
            -20, 20
        )
        actions.move_by_offset(x - cur_x, y - cur_y)
        actions.pause(random.uniform(0.01, 0.05))
        cur_x, cur_y = x, y

    actions.pause(random.uniform(0.1, 0.5))
    actions.click()
    actions.perform()


def move_hover_and_click(driver: Any, element: Any, config: Config) -> None:
    """Hover then click (or optional double/right) with less jitter than full path."""
    actions = ActionChains(driver)
    actions.move_to_element(element)
    actions.pause(random.uniform(0.2, 0.8))
    if config.browser_allow_right_click and random.random() < 0.05:
        actions.context_click(element)
    elif config.browser_allow_double_click and random.random() < 0.08:
        actions.double_click(element)
    else:
        actions.click(element)
    actions.perform()


def move_and_activate_link(
    driver: Any,
    element: Any,
    behavior: dict[str, Any],
    config: Config,
) -> None:
    if random.random() < 0.45:
        human_like_mouse_movement(driver, element, behavior)
    else:
        move_hover_and_click(driver, element, config)


def human_like_typing(element: Any, text: str, behavior: dict[str, Any]) -> None:
    lo = behavior["typing_speed"] * 0.8
    hi = behavior["typing_speed"] * 1.2
    for char in text:
        element.send_keys(char)
        time.sleep(random.uniform(lo, hi))


def percentile_scroll(driver: Any) -> None:
    """Scroll to ~25%, ~50%, ~75% of document height with pauses."""
    for frac in (0.25, 0.5, 0.75):
        driver.execute_script(
            "const h = Math.max(document.body.scrollHeight, "
            "document.documentElement.scrollHeight) || 0;"
            f"window.scrollTo(0, Math.floor(h * {frac}));"
        )
        time.sleep(random.uniform(0.8, 2.2))


def random_scroll(driver: Any, behavior: dict[str, Any], config: Config) -> None:
    if config.browser_scroll_style == "percentiles":
        percentile_scroll(driver)
        if random.random() < 0.25:
            driver.execute_script("window.scrollTo(0, 0);")
            time.sleep(random.uniform(0.5, 1.2))
        return

    sb = behavior["scroll_behavior"]
    if sb == "smooth":
        scroll_height = driver.execute_script("return document.body.scrollHeight")
        scroll_steps = random.randint(3, 10)
        for _ in range(scroll_steps):
            scroll_to = random.randint(0, max(0, int(scroll_height)))
            driver.execute_script(f"window.scrollTo(0, {scroll_to});")
            time.sleep(random.uniform(0.5, 1.5))
    elif sb == "page-by-page":
        pages = random.randint(1, 3)
        for _ in range(pages):
            driver.execute_script("window.scrollBy(0, window.innerHeight);")
            time.sleep(random.uniform(1.0, 2.5))

    if random.random() < 0.3:
        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(random.uniform(0.5, 1.5))


def _collect_internal_links(driver: Any, page_url: str, config: Config) -> list[Any]:
    links: list[Any] = []
    for el in driver.find_elements(By.TAG_NAME, "a"):
        try:
            href = el.get_attribute("href") or ""
            if not href or href.startswith("#"):
                continue
            resolved = resolve_link_href(page_url, href)
            if resolved.startswith("http") and is_internal_link(
                resolved, page_url, config.browser_internal_links_only
            ):
                if el.is_displayed():
                    links.append(el)
        except Exception:
            continue
    return links


def dispatch_lightweight_dom_events(driver: Any) -> None:
    driver.execute_script(
        """
        window.dispatchEvent(new Event('resize'));
        window.dispatchEvent(new Event('scroll'));
        document.dispatchEvent(new MouseEvent('mousemove', {
          clientX: Math.floor(Math.random() * 200) + 20,
          clientY: Math.floor(Math.random() * 200) + 20,
          bubbles: true
        }));
        """
    )


def random_browsing_behavior(
    driver: Any,
    pick_behavior: Callable[[], dict[str, Any]],
    config: Config,
) -> None:
    behavior = pick_behavior()
    page_url = driver.current_url or config.target_url

    if random.random() < 0.55:
        candidates = _collect_internal_links(driver, page_url, config)
        if not candidates and not config.browser_internal_links_only:
            candidates = [
                el
                for el in driver.find_elements(By.TAG_NAME, "a")
                if el.is_displayed()
            ]
        if candidates:
            link = random.choice(candidates)
            try:
                move_and_activate_link(driver, link, pick_behavior(), config)
                time.sleep(random.uniform(0.5, 2.0))
                if random.random() < 0.35:
                    driver.back()
                    time.sleep(random.uniform(1.0, 3.0))
            except Exception as e:
                logger.debug("link interaction: %s", e)

    if config.browser_allow_form_interaction and random.random() < 0.25:
        inputs = driver.find_elements(By.TAG_NAME, "input")
        visible = [i for i in inputs if i.is_displayed()]
        if visible:
            field = random.choice(visible)
            try:
                move_and_activate_link(driver, field, pick_behavior(), config)
                human_like_typing(
                    field,
                    "test" + str(random.randint(1000, 9999)),
                    pick_behavior(),
                )
                time.sleep(random.uniform(0.5, 1.5))
            except Exception as e:
                logger.debug("input interaction: %s", e)

    if config.browser_allow_media_interaction and random.random() < 0.2:
        try:
            vids = [v for v in driver.find_elements(By.TAG_NAME, "video") if v.is_displayed()]
            if vids:
                v = random.choice(vids)
                driver.execute_script(
                    "try { arguments[0].paused ? arguments[0].play() "
                    ": arguments[0].pause(); } catch(e) {}",
                    v,
                )
                time.sleep(random.uniform(0.5, 1.5))
        except Exception as e:
            logger.debug("media interaction: %s", e)

    if config.browser_dispatch_dom_events and random.random() < 0.25:
        try:
            dispatch_lightweight_dom_events(driver)
        except Exception as e:
            logger.debug("dom events: %s", e)

    if random.random() < 0.72:
        random_scroll(driver, pick_behavior(), config)

    think = behavior["think_time"]
    time.sleep(random.uniform(think * 0.5, think * 1.5))
