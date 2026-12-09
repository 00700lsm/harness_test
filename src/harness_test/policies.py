"""Confirmed domain & security policy ledger (.harness_test/policies.md)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import assert_no_symlink, policies_path

BULLET_DATED_RE = re.compile(r"^-\s+\[(?P<date>\d{4}-\d{2}-\d{2})\]\s+(?P<text>.+?)\s*$")
BULLET_PLAIN_RE = re.compile(r"^-\s+(?P<text>.+?)\s*$")
MAX_POLICY_LINES = 2


def _normalize_policy_content(content: str) -> list[str]:
    lines = [line.strip() for line in content.replace("\r\n", "\n").splitlines() if line.strip()]
    if not lines:
        raise ValueError("Policy content must be non-empty")
    if len(lines) > MAX_POLICY_LINES:
        raise ValueError(
            f"Policy entry must be 1-{MAX_POLICY_LINES} concise lines (got {len(lines)}). "
            "Record only confirmed domain/security rules, not procedural notes."
        )
    return lines


def read_policies_text(root: Path) -> str:
    """Return raw policies.md text (empty string if missing or blank)."""
    path = policies_path(root)
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").strip()


def list_policies(root: Path) -> list[dict[str, Any]]:
    """Parse recorded policy entries from .harness_test/policies.md."""
    path = policies_path(root)
    if not path.is_file():
        return []
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return []

    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        dated = BULLET_DATED_RE.match(stripped)
        if dated:
            if current is not None:
                entries.append(current)
            current = {
                "index": len(entries) + 1,
                "date": dated.group("date"),
                "content": dated.group("text").strip(),
            }
            continue
        plain = BULLET_PLAIN_RE.match(stripped)
        if plain:
            if current is not None:
                entries.append(current)
            current = {
                "index": len(entries) + 1,
                "date": None,
                "content": plain.group("text").strip(),
            }
            continue
        if current is not None and (line.startswith("  ") or line.startswith("\t")):
            current["content"] = f"{current['content']}\n{stripped}"
    if current is not None:
        entries.append(current)
    return entries


def add_policy(root: Path, content: str, *, date_str: str | None = None) -> dict[str, Any]:
    """Append a 1-2 line confirmed domain/security policy to .harness_test/policies.md."""
    lines = _normalize_policy_content(content)
    date_label = (date_str or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_label):
        raise ValueError(f"Invalid date format {date_label!r}; expected YYYY-MM-DD")

    path = policies_path(root)
    assert_no_symlink(root, path)
    path.parent.mkdir(parents=True, exist_ok=True)

    formatted_lines = [f"- [{date_label}] {lines[0]}"]
    for extra in lines[1:]:
        formatted_lines.append(f"  {extra}")
    entry_block = "\n".join(formatted_lines) + "\n"

    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if existing.strip():
        updated = existing.rstrip("\n") + "\n" + entry_block
    else:
        updated = entry_block
    path.write_text(updated, encoding="utf-8", newline="\n")

    entries = list_policies(root)
    return {
        "index": len(entries),
        "date": date_label,
        "content": "\n".join(lines),
        "path": path.relative_to(root).as_posix(),
    }
