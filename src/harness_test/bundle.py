"""Language-agnostic blind audit bundler (git diff + policies.md + --context)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .core import CONFIG_DIR, MANIFEST_FILE, has_git_head, is_git_repo, run_git
from .policies import read_policies_text

DEFAULT_MAX_DIFF_BYTES = 120_000

LOCKFILE_NAMES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "bun.lock",
        "bun.lockb",
        "uv.lock",
        "poetry.lock",
        "Pipfile.lock",
        "pdm.lock",
        "Cargo.lock",
        "go.sum",
        "Gemfile.lock",
        "composer.lock",
        "gradle.lockfile",
        "packages.lock.json",
        "flake.lock",
        "Podfile.lock",
        "pubspec.lock",
        "mix.lock",
        "npm-shrinkwrap.json",
        "shrinkwrap.yaml",
    }
)

LOCKFILE_SUFFIXES: tuple[str, ...] = (".lock", ".lockfile")

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tif",
        ".tiff",
        ".avif",
        ".heic",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".tgz",
        ".bz2",
        ".xz",
        ".7z",
        ".jar",
        ".war",
        ".ear",
        ".class",
        ".pyc",
        ".pyo",
        ".so",
        ".dylib",
        ".dll",
        ".exe",
        ".bin",
        ".wasm",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".mp3",
        ".mp4",
        ".mov",
        ".avi",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".parquet",
    }
)

GENERATED_DIRS: frozenset[str] = frozenset(
    {
        "node_modules",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        "__pycache__",
        ".venv",
        "venv",
        ".pytest_cache",
        "generated",
        "gen",
    }
)

GENERATED_SUFFIXES: tuple[str, ...] = (
    ".min.js",
    ".min.css",
    ".js.map",
    ".css.map",
    ".bundle.js",
    "_pb2.py",
    "_pb2_grpc.py",
    ".pb.go",
    ".g.dart",
    ".freezed.dart",
    ".generated.ts",
    ".generated.js",
    ".generated.cs",
    ".designer.cs",
    ".snap",
)

TOOL_METADATA_PATHS: frozenset[str] = frozenset(
    {
        f"{CONFIG_DIR}/{MANIFEST_FILE}",
        f"{CONFIG_DIR}/.gitignore",
    }
)


@dataclass
class ChangedFile:
    path: str
    status: str
    added: int | None = None
    removed: int | None = None
    is_untracked: bool = False
    is_binary: bool = False
    excluded_reason: str | None = None
    bundle_state: str = "included"


def classify_noise_path(rel_path: str) -> str | None:
    """Return exclusion reason if `rel_path` is lockfile/binary/generated/tool noise."""
    normalized = rel_path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/")
    parts = Path(normalized).parts
    name = parts[-1] if parts else normalized
    lower_name = name.lower()

    if normalized in TOOL_METADATA_PATHS or normalized.startswith(f"{CONFIG_DIR}/.venv/"):
        return "tool-metadata"
    if name in LOCKFILE_NAMES or lower_name.endswith(LOCKFILE_SUFFIXES):
        return "lockfile"
    if Path(lower_name).suffix in BINARY_EXTENSIONS:
        return "binary"
    if any(part in GENERATED_DIRS for part in parts[:-1]):
        return "generated"
    if lower_name.endswith(GENERATED_SUFFIXES):
        return "generated"
    return None


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample[:8192]


def _parse_name_status_z(output: str) -> list[tuple[str, str]]:
    tokens = [tok for tok in output.split("\0") if tok != ""]
    items: list[tuple[str, str]] = []
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if idx >= len(tokens):
            break
        if status.startswith(("R", "C")):
            # Rename or copy has two paths: old_path, new_path.
            if idx + 1 >= len(tokens):
                break
            new_path = tokens[idx + 1]
            idx += 2
            items.append((status[0], new_path))
        else:
            path = tokens[idx]
            idx += 1
            items.append((status[0], path))
    return items


def _parse_numstat_z(output: str) -> dict[str, tuple[int | None, int | None, bool]]:
    """Return mapping path -> (added, removed, is_binary)."""
    stats: dict[str, tuple[int | None, int | None, bool]] = {}
    tokens = output.split("\0")
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if not entry:
            continue
        parts = entry.split("\t", 2)
        if len(parts) < 3:
            continue
        added_raw, removed_raw, path_field = parts
        if path_field == "":
            # Rename format in numstat -z: "<add>\t<rem>\t\0<old>\0<new>\0"
            if idx + 1 >= len(tokens):
                break
            path_field = tokens[idx + 1]
            idx += 2
        if added_raw == "-" or removed_raw == "-":
            stats[path_field] = (None, None, True)
        else:
            try:
                stats[path_field] = (int(added_raw), int(removed_raw), False)
            except ValueError:
                stats[path_field] = (None, None, False)
    return stats


def _collect_tracked_changes(root: Path, diff_args: list[str]) -> list[ChangedFile]:
    ns = run_git(root, ["diff", "--name-status", "-z", *diff_args])
    num = run_git(root, ["diff", "--numstat", "-z", *diff_args])
    numstat_map = _parse_numstat_z(num.stdout)

    files: list[ChangedFile] = []
    for status, rel_path in _parse_name_status_z(ns.stdout):
        added, removed, is_bin = numstat_map.get(rel_path, (None, None, False))
        reason = classify_noise_path(rel_path)
        if reason is None and is_bin:
            reason = "binary"
        files.append(
            ChangedFile(
                path=rel_path,
                status=status,
                added=added,
                removed=removed,
                is_untracked=False,
                is_binary=is_bin,
                excluded_reason=reason,
                bundle_state=f"excluded ({reason})" if reason else "included",
            )
        )
    return files


def _collect_untracked_files(root: Path) -> list[ChangedFile]:
    res = run_git(root, ["ls-files", "--others", "--exclude-standard", "-z"])
    paths = [p for p in res.stdout.split("\0") if p]
    files: list[ChangedFile] = []
    for rel_path in sorted(paths):
        full = root / rel_path
        if not full.is_file() or full.is_symlink():
            continue
        reason = classify_noise_path(rel_path)
        is_bin = False
        added: int | None = None
        if reason is None:
            raw_bytes = full.read_bytes()
            if _is_binary_bytes(raw_bytes):
                is_bin = True
                reason = "binary"
            else:
                text = raw_bytes.decode("utf-8", errors="replace")
                added = len(text.splitlines())
        files.append(
            ChangedFile(
                path=rel_path,
                status="A (untracked)",
                added=added,
                removed=0 if added is not None else None,
                is_untracked=True,
                is_binary=is_bin,
                excluded_reason=reason,
                bundle_state=f"excluded ({reason})" if reason else "included",
            )
        )
    return files


def _render_untracked_diff(root: Path, rel_path: str) -> str:
    full = root / rel_path
    text = full.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    count = len(lines)
    header = [
        f"diff --git a/{rel_path} b/{rel_path}",
        "new file mode 100644",
        "--- /dev/null",
        f"+++ b/{rel_path}",
        f"@@ -0,0 +1,{count} @@" if count else "@@ -0,0 +0,0 @@",
    ]
    body = [f"+{line}" for line in lines]
    return "\n".join(header + body) + "\n"


def _load_context_files(root: Path, context_paths: list[str | Path] | None) -> list[tuple[str, str]]:
    if not context_paths:
        return []
    loaded: list[tuple[str, str]] = []
    seen: set[Path] = set()
    for raw in context_paths:
        candidate = Path(raw)
        resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if not resolved.exists():
            raise ValueError(f"Context file not found: {raw}")
        if not resolved.is_file():
            raise ValueError(f"Context path is not a regular file: {raw}")
        raw_bytes = resolved.read_bytes()
        if _is_binary_bytes(raw_bytes):
            raise ValueError(f"Context file appears to be binary: {raw}")
        try:
            label = resolved.relative_to(root).as_posix()
        except ValueError:
            label = resolved.as_posix()
        loaded.append((label, raw_bytes.decode("utf-8", errors="replace")))
    return loaded


def _format_changes(item: ChangedFile) -> str:
    if item.is_binary:
        return "binary"
    if item.added is None or item.removed is None:
        return "-"
    return f"+{item.added}/-{item.removed}"


def build_audit_bundle(
    root: Path,
    *,
    base: str | None = None,
    staged: bool = False,
    context_paths: list[str | Path] | None = None,
    max_diff_bytes: int = DEFAULT_MAX_DIFF_BYTES,
) -> str:
    """Build a blind security/policy audit bundle (zero prompt/chat history)."""
    root = Path(root).resolve()
    if not is_git_repo(root):
        raise ValueError(f"Not a git repository: {root}")
    if base and staged:
        raise ValueError("Cannot specify both --base and --staged")
    if max_diff_bytes <= 0:
        raise ValueError("--max-bytes must be a positive integer")

    has_head = has_git_head(root)
    if base:
        if not has_head:
            raise ValueError("Cannot diff against --base in a repository with no commits yet")
        mode_label = f"base:{base}...HEAD"
        diff_args = [f"{base}...HEAD"]
        changed = _collect_tracked_changes(root, diff_args)
    elif staged:
        mode_label = "staged"
        diff_args = ["--cached"]
        changed = _collect_tracked_changes(root, diff_args)
    else:
        mode_label = "working-tree"
        if has_head:
            diff_args = ["HEAD"]
            changed = _collect_tracked_changes(root, diff_args)
        else:
            diff_args = ["--cached"]
            changed = _collect_tracked_changes(root, diff_args)
        changed.extend(_collect_untracked_files(root))

    policies_text = read_policies_text(root)
    context_entries = _load_context_files(root, context_paths)

    diff_chunks: list[str] = []
    used_bytes = 0
    truncated = False
    omitted_files = 0
    omitted_bytes = 0

    for item in changed:
        if item.excluded_reason is not None:
            continue
        if item.is_untracked:
            chunk = _render_untracked_diff(root, item.path)
        else:
            res = run_git(root, ["diff", "--no-color", *diff_args, "--", item.path])
            chunk = res.stdout

        chunk_bytes = len(chunk.encode("utf-8"))
        if truncated:
            item.bundle_state = "omitted (size limit)"
            omitted_files += 1
            omitted_bytes += chunk_bytes
            continue

        remaining = max_diff_bytes - used_bytes
        if chunk_bytes <= remaining:
            diff_chunks.append(chunk)
            used_bytes += chunk_bytes
            item.bundle_state = "included"
        else:
            truncated = True
            omitted_files += 1
            if remaining > 0:
                encoded = chunk.encode("utf-8")[:remaining]
                partial = encoded.decode("utf-8", errors="ignore")
                if "\n" in partial:
                    partial = partial.rsplit("\n", 1)[0] + "\n"
                partial_bytes = len(partial.encode("utf-8"))
                if partial:
                    diff_chunks.append(partial)
                    used_bytes += partial_bytes
                omitted_bytes += max(0, chunk_bytes - partial_bytes)
                item.bundle_state = "truncated"
            else:
                omitted_bytes += chunk_bytes
                item.bundle_state = "omitted (size limit)"

    included_count = sum(1 for item in changed if item.excluded_reason is None)
    excluded_count = sum(1 for item in changed if item.excluded_reason is not None)

    sections: list[str] = [
        "# Blind Audit Bundle",
        "",
        f"- Mode: `{mode_label}`",
        f"- Truncated: `{'yes' if truncated else 'no'}`",
        f"- Candidate files: {included_count} (excluded noise: {excluded_count})",
        f"- Diff size budget: {used_bytes}/{max_diff_bytes} bytes",
        "",
        f"## Confirmed Policies ({CONFIG_DIR}/policies.md)",
        "",
        policies_text if policies_text else "(none)",
        "",
        "## Reference Context (Read-Only)",
        "",
    ]

    if not context_entries:
        sections.append("(none)")
        sections.append("")
    else:
        for label, content in context_entries:
            sections.append(f"### `{label}`")
            sections.append("```text")
            sections.append(content.rstrip("\n"))
            sections.append("```")
            sections.append("")

    sections.append("## Changed Files Summary")
    sections.append("")
    if not changed:
        sections.append("(no changes detected)")
        sections.append("")
    else:
        sections.append("| Status | Path | Changes | Bundle |")
        sections.append("| --- | --- | --- | --- |")
        for item in changed:
            sections.append(
                f"| {item.status} | `{item.path}` | {_format_changes(item)} | {item.bundle_state} |"
            )
        sections.append("")

    sections.append("## Diff")
    sections.append("")
    combined_diff = "".join(diff_chunks).rstrip("\n")
    if not combined_diff:
        sections.append("(empty diff)")
    else:
        sections.append("```diff")
        sections.append(combined_diff)
        sections.append("```")

    if truncated:
        sections.append("")
        sections.append(
            f"[TRUNCATED: diff exceeded {max_diff_bytes} bytes "
            f"({omitted_files} file(s) truncated/omitted, ~{omitted_bytes} bytes omitted). "
            "Review the Changed Files Summary above and narrow scope with --base or --staged if needed.]"
        )

    return "\n".join(sections) + "\n"
