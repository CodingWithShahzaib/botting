"""Parse the free-proxy-list.net HTML proxy table (no network I/O)."""

from __future__ import annotations

from dataclasses import dataclass

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class ProxyRow:
    ip: str
    port: str
    code: str
    country: str
    anonymity: str
    google: str
    https: str
    last_checked: str

    def as_host_port(self) -> str:
        return f"{self.ip}:{self.port}"


def parse_proxy_table(html: str) -> list[ProxyRow]:
    """
    Table lives in ``div.table-responsive.fpl-list`` (see site HTML / browser snapshot).
    Columns: IP, Port, Code, Country, Anonymity, Google, Https, Last Checked.
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("div.table-responsive.fpl-list table")
    if table is None:
        raise ValueError(
            "Could not find proxy table (div.table-responsive.fpl-list table). "
            "The site layout may have changed."
        )
    tbody = table.find("tbody")
    if tbody is None:
        raise ValueError("Proxy table has no tbody")

    rows: list[ProxyRow] = []
    for tr in tbody.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 8:
            continue
        texts = [c.get_text(strip=True) for c in cells[:8]]
        rows.append(
            ProxyRow(
                ip=texts[0],
                port=texts[1],
                code=texts[2],
                country=texts[3],
                anonymity=texts[4],
                google=texts[5],
                https=texts[6],
                last_checked=texts[7],
            )
        )
    return rows


def filter_free_proxy_rows(
    rows: list[ProxyRow],
    *,
    https_only: bool,
    elite_only: bool,
    country: str | None,
) -> list[ProxyRow]:
    out = rows
    if https_only:
        out = [r for r in out if r.https.lower() == "yes"]
    if elite_only:
        out = [r for r in out if "elite" in r.anonymity.lower()]
    if country:
        cc = country.strip().upper()
        out = [r for r in out if r.code.upper() == cc]
    return out
