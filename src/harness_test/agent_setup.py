"""Install and safely update project-local coding-agent adapters and isolated CLI."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from . import __version__
from .core import CONFIG_DIR, MANIFEST_FILE, assert_no_symlink, digest_text
from .templates import (
    AGENT_BLOCK,
    AUDIT_SKILL,
    AUDIT_SKILL_NAME,
    BEGIN,
    CLAUDE_BLOCK,
    COPILOT_BLOCK,
    CURSOR_RULE,
    DESIGN_SKILL,
    DESIGN_SKILL_NAME,
    END,
    GEMINI_BLOCK,
    MANAGED_CONFIG_FILES,
)

REPO_SPEC = "git+https://github.com/00700lsm/harness_test.git"
MANIFEST = Path(f"{CONFIG_DIR}/{MANIFEST_FILE}")
PROFILES = {"generic", "codex", "opencode", "claude", "cursor", "gemini", "copilot"}


def _safe_target(root: Path, relative: str) -> Path:
    target = root / relative
    assert_no_symlink(root, target)
    return target


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=".harness_test-", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _load_manifest(root: Path) -> dict[str, Any]:
    path = _safe_target(root, MANIFEST.as_posix())
    if not path.exists():
        return {"schema_version": 1, "version": None, "profiles": [], "files": {}, "blocks": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read agent installation manifest: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 1
        or not isinstance(data.get("files"), dict)
        or not isinstance(data.get("blocks"), dict)
        or not isinstance(data.get("profiles", []), list)
    ):
        raise ValueError(f"Invalid {MANIFEST.as_posix()} format")
    for mapping in (data["files"], data["blocks"]):
        for key, value in mapping.items():
            if (
                not isinstance(key, str)
                or not isinstance(value, str)
                or len(value) != 64
                or any(c not in "0123456789abcdef" for c in value)
            ):
                raise ValueError("Invalid hash in agent installation manifest")
    data.setdefault("profiles", [])
    return data


def _extract_block(content: str) -> str | None:
    start, end = content.find(BEGIN), content.find(END)
    if start < 0 and end < 0:
        return None
    if start < 0 or end < start or content.find(BEGIN, start + len(BEGIN)) >= 0:
        raise ValueError("Malformed harness_test managed block")
    if content.find(END, end + len(END)) >= 0:
        raise ValueError("Duplicate harness_test managed block")
    return content[start : end + len(END)]


def _merge_block(existing: str, block: str) -> str:
    current = _extract_block(existing)
    if current is None:
        separator = "" if not existing or existing.endswith("\n") else "\n"
        return existing + separator + "\n" + block + "\n"
    return existing.replace(current, block, 1)


def _skill_tree() -> dict[str, str]:
    return {
        f".agents/skills/{DESIGN_SKILL_NAME}/SKILL.md": DESIGN_SKILL,
        f".agents/skills/{AUDIT_SKILL_NAME}/SKILL.md": AUDIT_SKILL,
    }


def _desired(profiles: set[str]) -> tuple[dict[str, str], dict[str, str]]:
    files = {f"{CONFIG_DIR}/{path}": content for path, content in MANAGED_CONFIG_FILES.items()}
    skill_files = _skill_tree()
    files.update(skill_files)
    if "claude" in profiles:
        files.update({path.replace(".agents/skills/", ".claude/skills/"): content for path, content in skill_files.items()})
    if "cursor" in profiles:
        files[".cursor/rules/harness_test.mdc"] = CURSOR_RULE
        files.update({path.replace(".agents/skills/", ".cursor/skills/"): content for path, content in skill_files.items()})
    if "copilot" in profiles:
        files.update({path.replace(".agents/skills/", ".github/skills/"): content for path, content in skill_files.items()})
    blocks = {"AGENTS.md": AGENT_BLOCK}
    if "claude" in profiles:
        blocks["CLAUDE.md"] = CLAUDE_BLOCK
    if "gemini" in profiles:
        blocks["GEMINI.md"] = GEMINI_BLOCK
    if "copilot" in profiles:
        blocks[".github/copilot-instructions.md"] = COPILOT_BLOCK
    return files, blocks


def _resolve_profiles(value: str | list[str] | None) -> set[str]:
    if value is None or value == "all":
        return set(PROFILES)
    if isinstance(value, str):
        values = {part.strip().lower() for part in value.split(",") if part.strip()}
    else:
        values = {str(part).strip().lower() for part in value}
    unknown = values - PROFILES
    if unknown:
        raise ValueError("Unknown agent profile(s): " + ", ".join(sorted(unknown)))
    return values


def install_agents(root: Path, profiles: str | list[str] | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Install/update managed project adapters without overwriting user edits."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}")
    selected = _resolve_profiles(profiles)
    state = _load_manifest(root)
    files, blocks = _desired(selected)
    actions: list[dict[str, str]] = []
    next_files = dict(state["files"])
    next_blocks = dict(state["blocks"])
    writes: dict[str, str] = {}

    for relative, desired in files.items():
        target = _safe_target(root, relative)
        wanted = digest_text(desired)
        if target.exists():
            if not target.is_file():
                actions.append({"path": relative, "action": "CONFLICT", "reason": "target is not a regular file"})
                continue
            actual = digest_text(target.read_text(encoding="utf-8"))
            expected = state["files"].get(relative)
            if actual == wanted:
                actions.append({"path": relative, "action": "CURRENT", "reason": "already current"})
                next_files[relative] = wanted
            elif expected is not None and actual == expected:
                actions.append({"path": relative, "action": "UPDATE", "reason": "matches previously installed version"})
                writes[relative] = desired
                next_files[relative] = wanted
            elif expected is None:
                actions.append({"path": relative, "action": "CONFLICT", "reason": "pre-existing file is not a known template"})
            else:
                actions.append({"path": relative, "action": "CONFLICT", "reason": "user-edited managed file preserved"})
        else:
            if relative in state["files"]:
                actions.append({"path": relative, "action": "ABSENT", "reason": "previously managed file was removed; deletion preserved"})
            else:
                actions.append({"path": relative, "action": "INSTALL", "reason": "new managed file"})
                writes[relative] = desired
                next_files[relative] = wanted

    for relative, desired_block in blocks.items():
        target = _safe_target(root, relative)
        wanted = digest_text(desired_block)
        if target.exists():
            if not target.is_file():
                actions.append({"path": relative, "action": "CONFLICT", "reason": "target is not a regular file"})
                continue
            content = target.read_text(encoding="utf-8")
            try:
                current_block = _extract_block(content)
            except ValueError as exc:
                actions.append({"path": relative, "action": "CONFLICT", "reason": str(exc)})
                continue
            if current_block is None:
                if relative in state["blocks"]:
                    actions.append({"path": relative, "action": "ABSENT", "reason": "previously managed block was removed; deletion preserved"})
                else:
                    updated = _merge_block(content, desired_block)
                    actions.append({"path": relative, "action": "INSTALL", "reason": "managed block appended; existing content preserved"})
                    writes[relative] = updated
                    next_blocks[relative] = wanted
            elif digest_text(current_block) == wanted:
                actions.append({"path": relative, "action": "CURRENT", "reason": "managed block already current"})
                next_blocks[relative] = wanted
            elif next_blocks.get(relative) == digest_text(current_block):
                actions.append({"path": relative, "action": "UPDATE", "reason": "managed block matches previous version"})
                writes[relative] = _merge_block(content, desired_block)
                next_blocks[relative] = wanted
            else:
                actions.append({"path": relative, "action": "CONFLICT", "reason": "managed block was edited; preserved"})
        else:
            if relative in state["blocks"]:
                actions.append({"path": relative, "action": "ABSENT", "reason": "previously managed instruction file was removed; deletion preserved"})
            else:
                actions.append({"path": relative, "action": "INSTALL", "reason": "new instruction file"})
                writes[relative] = desired_block + "\n"
                next_blocks[relative] = wanted

    if not dry_run:
        for relative, content in writes.items():
            _atomic_write(_safe_target(root, relative), content)
        state.update(
            {
                "schema_version": 1,
                "version": __version__,
                "profiles": sorted(selected),
                "files": next_files,
                "blocks": next_blocks,
            }
        )
        manifest_path = _safe_target(root, MANIFEST.as_posix())
        _atomic_write(manifest_path, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    return {
        "dry_run": dry_run,
        "profiles": sorted(selected),
        "actions": actions,
        "installed": sum(item["action"] in {"INSTALL", "UPDATE"} for item in actions),
        "conflicts": sum(item["action"] == "CONFLICT" for item in actions),
        "version": __version__,
    }


def update_agents(root: Path, profiles: str | list[str] | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Update previously selected profiles, defaulting to the manifest."""
    root = Path(root).resolve()
    if not (root / CONFIG_DIR).is_dir():
        raise ValueError(
            f"harness_test is not initialized in this project ({CONFIG_DIR}/ missing); run `harness_test init` first"
        )
    state = _load_manifest(root)
    selected = profiles if profiles is not None else state.get("profiles") or "all"
    return install_agents(root, selected, dry_run=dry_run)


def _local_cli_paths(root: Path) -> tuple[Path, Path, Path]:
    venv_dir = _safe_target(root, f"{CONFIG_DIR}/.venv")
    if os.name == "nt":
        return venv_dir, venv_dir / "Scripts" / "python.exe", venv_dir / "Scripts" / "harness_test.exe"
    return venv_dir, venv_dir / "bin" / "python", venv_dir / "bin" / "harness_test"


def _default_cli_source() -> str:
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "pyproject.toml").is_file() and (candidate / "src" / "harness_test").is_dir():
        return str(candidate)
    return os.environ.get("HARNESS_TEST_REPO_SPEC", REPO_SPEC)


def install_local_cli(root: Path, *, source: str | None = None, dry_run: bool = False) -> dict[str, Any]:
    """Install or update the project-isolated CLI under .harness_test/.venv."""
    root = Path(root).resolve()
    venv_dir, venv_python, venv_cli = _local_cli_paths(root)
    action = "UPDATE" if venv_cli.exists() else "INSTALL"
    rel_bin = venv_cli.relative_to(root).as_posix()
    install_source = source or _default_cli_source()
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "action": action,
            "path": rel_bin,
            "reason": f"would sync project-local CLI from {install_source}",
        }
    uv_bin = shutil.which("uv")
    if not uv_bin:
        return {
            "ok": False,
            "dry_run": False,
            "action": "SKIP",
            "path": rel_bin,
            "reason": f"uv not found on PATH; skipped {CONFIG_DIR}/.venv setup",
        }
    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    if not venv_python.exists():
        created = subprocess.run([uv_bin, "venv", str(venv_dir)], capture_output=True, text=True)
        if created.returncode != 0:
            return {
                "ok": False,
                "dry_run": False,
                "action": "WARN",
                "path": rel_bin,
                "reason": (created.stderr or created.stdout).strip() or f"failed to create {CONFIG_DIR}/.venv",
            }
    base_cmd = [uv_bin, "pip", "install", "--python", str(venv_python), "--reinstall-package", "harness_test"]
    installed = subprocess.run([*base_cmd, "--offline", install_source], capture_output=True, text=True)
    if installed.returncode != 0:
        installed = subprocess.run([*base_cmd, install_source], capture_output=True, text=True)
    if installed.returncode != 0:
        return {
            "ok": False,
            "dry_run": False,
            "action": "WARN",
            "path": rel_bin,
            "reason": (installed.stderr or installed.stdout).strip() or "failed to install local CLI",
        }
    return {
        "ok": True,
        "dry_run": False,
        "action": action,
        "path": rel_bin,
        "reason": f"project-local CLI ready ({__version__})",
    }
