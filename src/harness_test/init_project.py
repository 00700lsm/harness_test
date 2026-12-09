"""Initialize the lightweight .harness_test directory without modifying application code."""
from __future__ import annotations

from pathlib import Path

from .core import CONFIG_DIR, assert_no_symlink, root_path
from .templates import INIT_FILES


def initialize(path: Path | None = None) -> tuple[Path, list[str]]:
    root = root_path(path)
    base = root / CONFIG_DIR
    if base.is_symlink():
        raise ValueError(f"{CONFIG_DIR} must not be a symlink")
    if base.exists() and not base.is_dir():
        raise ValueError(f"{CONFIG_DIR} exists and is not a directory")

    base.mkdir(parents=True, exist_ok=True)
    statuses: list[str] = []

    for relative, content in INIT_FILES.items():
        target = base / relative
        assert_no_symlink(root, target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            statuses.append(f"kept {target.relative_to(root).as_posix()}")
            continue
        target.write_text(content, encoding="utf-8", newline="\n")
        statuses.append(f"created {target.relative_to(root).as_posix()}")

    return root, statuses
