"""V20-numbers2 (lead, 2026-11-22): docs/method.md numbers its sections once each, in
order, so a "section N" or "method §N" reference names one section. It had two "## 24."
and two "## 25." headings."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_method_sections_are_numbered_once_each_in_order() -> None:
    text = (ROOT / "docs/method.md").read_text(encoding="utf-8")
    numbers = [int(m) for m in re.findall(r"^## (\d+)\. ", text, flags=re.M)]
    assert numbers == list(range(1, len(numbers) + 1))
