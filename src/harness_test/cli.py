"""CLI entrypoint for harness_test (2-Point design & blind security audit tool)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .agent_setup import install_agents, install_local_cli, update_agents
from .bundle import DEFAULT_MAX_DIFF_BYTES, build_audit_bundle
from .core import CONFIG_DIR, POLICIES_FILE, root_path
from .init_project import initialize
from .policies import add_policy, list_policies


def _print_install_result(result: dict) -> None:
    for item in result["actions"]:
        if item["action"] != "CURRENT":
            print(f"[{item['action']}] {item['path']}: {item['reason']}")
    print(
        f"{'계획' if result['dry_run'] else '적용'} 완료: "
        f"{result['installed']}개 설치/갱신, {result['conflicts']}개 충돌"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness_test",
        description="harness_test — Zero-intervention 2-Point design & blind security audit tool",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    # init
    init_cmd = commands.add_parser("init", help=f"Initialize {CONFIG_DIR}/ and coding-agent adapters in a project")
    init_cmd.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    init_cmd.add_argument("--here", action="store_true", help="Initialize current working directory")
    init_cmd.add_argument(
        "--agents",
        default="all",
        help="Comma-separated profiles: generic,codex,opencode,claude,cursor,gemini,copilot (default: all)",
    )
    init_cmd.add_argument(
        "--no-local-cli",
        action="store_true",
        help=f"Skip creating {CONFIG_DIR}/.venv project-local CLI",
    )

    # update
    update_cmd = commands.add_parser("update", help=f"Safely update managed adapters and {CONFIG_DIR}/.venv CLI")
    update_cmd.add_argument("--root", type=Path, default=Path.cwd(), help="Target project root")
    update_cmd.add_argument("--agents", help="Override installed agent profiles (comma-separated)")
    update_cmd.add_argument("--dry-run", action="store_true", help="Preview without writing files")
    update_cmd.add_argument(
        "--no-local-cli",
        action="store_true",
        help=f"Skip updating {CONFIG_DIR}/.venv project-local CLI",
    )

    # bundle
    bundle_cmd = commands.add_parser(
        "bundle",
        help="Emit a blind audit bundle (git diff + policies.md + optional --context files) to stdout",
    )
    bundle_cmd.add_argument("--base", help="Diff range <git_ref>...HEAD")
    bundle_cmd.add_argument("--staged", action="store_true", help="Diff staged changes only (git diff --cached)")
    bundle_cmd.add_argument(
        "--context",
        action="append",
        dest="context",
        default=[],
        help="Read-only reference context file (e.g. DDL schema, AccessPolicy); repeatable",
    )
    bundle_cmd.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_DIFF_BYTES,
        help=f"Maximum diff payload bytes before truncation (default: {DEFAULT_MAX_DIFF_BYTES})",
    )
    bundle_cmd.add_argument("--root", type=Path, default=Path.cwd(), help="Target git repository root")

    # policy
    policy_cmd = commands.add_parser("policy", help=f"Manage confirmed domain/security policies ({CONFIG_DIR}/{POLICIES_FILE})")
    policy_actions = policy_cmd.add_subparsers(dest="action", required=True)

    policy_add = policy_actions.add_parser("add", help="Append a 1-2 line confirmed domain/security policy")
    policy_add.add_argument("content", help="Confirmed domain/security policy text (1-2 concise lines)")
    policy_add.add_argument("--date", help="Optional YYYY-MM-DD override")
    policy_add.add_argument("--root", type=Path, default=Path.cwd(), help="Target project root")

    policy_list = policy_actions.add_parser("list", help="List recorded policies")
    policy_list.add_argument("--root", type=Path, default=Path.cwd(), help="Target project root")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            target = Path.cwd() if args.here else args.path
            root, statuses = initialize(target)
            for status in statuses:
                print(status)
            result = install_agents(root, args.agents)
            _print_install_result(result)
            if not args.no_local_cli:
                cli_result = install_local_cli(root)
                print(f"[{cli_result['action']}] {cli_result['path']}: {cli_result['reason']}")
            print(f"Initialized harness_test v{__version__} in: {root}")
            print("The target application does not gain a harness_test runtime dependency.")
            return 1 if result["conflicts"] else 0

        if args.command == "update":
            root = root_path(args.root)
            result = update_agents(root, args.agents, dry_run=args.dry_run)
            _print_install_result(result)
            if not args.no_local_cli:
                cli_result = install_local_cli(root, dry_run=args.dry_run)
                print(f"[{cli_result['action']}] {cli_result['path']}: {cli_result['reason']}")
            return 1 if result["conflicts"] else 0

        if args.command == "bundle":
            root = root_path(args.root)
            output = build_audit_bundle(
                root,
                base=args.base,
                staged=args.staged,
                context_paths=args.context,
                max_diff_bytes=args.max_bytes,
            )
            print(output, end="")
            return 0

        if args.command == "policy":
            root = root_path(args.root)
            if args.action == "add":
                entry = add_policy(root, args.content, date_str=args.date)
                print(f"Recorded policy #{entry['index']:03d} in {entry['path']}")
                return 0
            entries = list_policies(root)
            if not entries:
                print(f"기록된 정책이 없습니다 ({CONFIG_DIR}/{POLICIES_FILE}).")
                return 0
            for item in entries:
                prefix = f"[{item['date']}] " if item["date"] else ""
                lines = item["content"].splitlines()
                print(f"#{item['index']:03d} {prefix}{lines[0]}")
                for extra in lines[1:]:
                    print(f"     {extra}")
            return 0

    except (ValueError, OSError, UnicodeError) as exc:
        print(f"harness_test: {exc}", file=sys.stderr)
        return 1
    return 2
