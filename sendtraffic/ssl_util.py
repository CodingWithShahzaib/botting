"""TLS verification for ``requests`` (Windows-friendly default)."""

from __future__ import annotations

import sys

import certifi

if sys.platform == "win32":
    try:
        import pip_system_certs  # noqa: F401 — merges Windows trust store into certifi
    except ImportError:
        pass


def requests_verify(verify: bool | str) -> bool | str:
    """
    Map config to ``requests`` ``verify=`` argument.

    - ``True``: use the certifi CA bundle explicitly (avoids many Windows
      ``unable to get local issuer certificate`` failures).
    - ``False``: disable verification (insecure; debugging only).
    - ``str``: path to a PEM CA bundle (e.g. corporate root).
    """
    if verify is True:
        return certifi.where()
    return verify
