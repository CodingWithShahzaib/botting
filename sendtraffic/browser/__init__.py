"""Browser-based traffic (undetected Chrome). Authorized testing only."""

__all__ = ["BrowserTrafficGenerator"]


def __getattr__(name: str):
    if name == "BrowserTrafficGenerator":
        from sendtraffic.browser.generator import BrowserTrafficGenerator

        return BrowserTrafficGenerator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
