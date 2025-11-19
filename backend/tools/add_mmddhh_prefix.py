"""
Rename markdown files by inserting a MMDDHH prefix derived from modification time.

Usage
-----
python3 tools/add_mmddhh_prefix.py [--root PATH] [--dry-run] [--prefix OVERRIDE]

The script walks the target directory (recursively) and renames every *.md file
that does not already start with a 6-digit prefix. By default the prefix is the
file's last-modified timestamp formatted as %m%d%H (local time). Use --prefix to
override with a static value, or --dry-run to preview changes.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from datetime import datetime

PREFIX_PATTERN = re.compile(r"^\d{6}_")


def build_prefix(timestamp: float | None = None) -> str:
    """Return the MMDDHH prefix for the provided timestamp (defaults to now)."""
    if timestamp is None:
        dt_obj = datetime.now()
    else:
        dt_obj = datetime.fromtimestamp(timestamp)
    return dt_obj.strftime("%m%d%H")


def rename_markdown_files(
    root: Path,
    prefix_override: str | None = None,
    dry_run: bool = False,
) -> list[tuple[Path, Path]]:
    """
    Rename markdown files under ``root`` by prepending ``prefix``.

    Returns a list of (source, destination) tuples for reporting.
    """
    updates: list[tuple[Path, Path]] = []
    for path in sorted(root.rglob("*.md")):
        if not path.is_file():
            continue
        if PREFIX_PATTERN.match(path.name):
            continue
        if prefix_override is not None:
            prefix = prefix_override
        else:
            prefix = build_prefix(path.stat().st_mtime)
        target = path.with_name(f"{prefix}_{path.name}")
        if target.exists():
            # Avoid clobbering an existing file; skip and report.
            print(f"[SKIP] {target} already exists")
            continue
        updates.append((path, target))
        if not dry_run:
            path.rename(target)
    return updates


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepend MMDDHH prefixes to markdown files.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Directory to scan recursively (default: current working directory).",
    )
    parser.add_argument(
        "--prefix",
        type=str,
        default=None,
        help="Optional prefix override (defaults to current local time formatted as MMDDHH).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned renames without applying them.",
    )
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.exists():
        raise SystemExit(f"Root directory not found: {root}")

    if args.prefix and not re.fullmatch(r"\d{6}", args.prefix):
        raise SystemExit(f"Prefix must be 6 digits (MMDDHH). Received: {args.prefix}")

    operations = rename_markdown_files(root, args.prefix, dry_run=args.dry_run)
    if not operations:
        print("No markdown files required renaming.")
        return

    for src, dst in operations:
        action = "DRY-RUN" if args.dry_run else "RENAMED"
        print(f"[{action}] {src} -> {dst}")


if __name__ == "__main__":
    main()
