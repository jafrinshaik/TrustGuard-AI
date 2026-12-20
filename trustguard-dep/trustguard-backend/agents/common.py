from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

ID_RE = re.compile(r"\b(?:TXN|EXC|MGR|POL|CUST|CASE|SIM)-[A-Z0-9][A-Z0-9\-]*\b")


def find_ids(text: str) -> set[str]:
    return {m.group(0).rstrip("-") for m in ID_RE.finditer(text.upper())}


def iso(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value
