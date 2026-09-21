"""Parse clamscan / runner output into structured results."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from api.models import InfectedFile

_FOUND_RE = re.compile(r"^(?P<path>.+): (?P<sig>\S+) FOUND\s*$")
_INFECTED_RE = re.compile(r"Infected files:\s*(\d+)")
_SCANNED_RE = re.compile(r"Scanned files:\s*(\d+)")


@dataclass
class ParsedScanOutput:
    infected_count: int = 0
    scanned_count: int = 0
    infected_files: list[InfectedFile] = field(default_factory=list)
    scan_status: Literal["ok", "infected", "error"] = "ok"


def parse_clamscan_output(text: str, exit_code: int) -> ParsedScanOutput:
    infected_files: list[InfectedFile] = []
    infected_count = 0
    scanned_count = 0

    for line in text.splitlines():
        m = _FOUND_RE.match(line)
        if m:
            infected_files.append(
                InfectedFile(path=m.group("path"), signature=m.group("sig"))
            )
        m_inf = _INFECTED_RE.search(line)
        if m_inf:
            infected_count = int(m_inf.group(1))
        m_scan = _SCANNED_RE.search(line)
        if m_scan:
            scanned_count = int(m_scan.group(1))

    if infected_count == 0 and infected_files:
        infected_count = len(infected_files)
    if exit_code == 1 and infected_count == 0:
        infected_count = max(1, len(infected_files))

    if exit_code == 2:
        status: Literal["ok", "infected", "error"] = "error"
    elif infected_count > 0 or exit_code == 1:
        status = "infected"
    else:
        status = "ok"

    return ParsedScanOutput(
        infected_count=infected_count,
        scanned_count=scanned_count,
        infected_files=infected_files,
        scan_status=status,
    )
