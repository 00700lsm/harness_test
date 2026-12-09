"""Shared path, hashing, JSON, and git utilities for harness_test."""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CONFIG_DIR = ".harness_test"
POLICIES_FILE = "policies.md"
MANIFEST_FILE = "agent-install.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def root_path(path: Path | None = None) -> Path:
    result = (path or Path.cwd()).resolve()
    if not result.is_dir():
        raise ValueError(f"Project directory does not exist: {result}")
    return result


def config_dir(root: Path) -> Path:
    return root / CONFIG_DIR


def policies_path(root: Path) -> Path:
    return config_dir(root) / POLICIES_FILE


def digest_text(content: str) -> str:
    """Return deterministic SHA-256 hex digest with normalized LF line endings."""
    return hashlib.sha256(content.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def assert_no_symlink(root: Path, target: Path) -> None:
    """Refuse to traverse or write through any symlink under root."""
    rel = target.relative_to(root)
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Refusing to write through symlink: {rel.as_posix()}")


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"Required file not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def run_git(root: Path, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run a git command rooted at `root` and return its CompletedProcess."""
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            check=check,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:
        raise ValueError("git executable not found on PATH") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise ValueError(f"git {' '.join(args)} failed: {detail or f'exit {exc.returncode}'}") from exc


def is_git_repo(root: Path) -> bool:
    result = run_git(root, ["rev-parse", "--is-inside-work-tree"], check=False)
    return result.returncode == 0 and result.stdout.strip() == "true"


def has_git_head(root: Path) -> bool:
    result = run_git(root, ["rev-parse", "--verify", "HEAD"], check=False)
    return result.returncode == 0


def current_git_sha(root: Path) -> str | None:
    result = run_git(root, ["rev-parse", "HEAD"], check=False)
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None
