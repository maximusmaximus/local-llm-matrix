#!/usr/bin/env python3
"""
build_site.py — Assemble clean, minimal static GitHub Pages artifact directory.

Copies only public runtime assets (`index.html`, `assets/`, `data/`, `schema/`,
`llms.txt`, and `.nojekyll`) into `--out` so CI/tests/workflows are never shipped
to GitHub Pages.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PUBLIC_FILES = ["index.html", "llms.txt"]
PUBLIC_DIRS = ["assets", "data", "schema"]


def build_site(root: Path, out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for rel in PUBLIC_FILES:
        src = root / rel
        if not src.is_file():
            raise FileNotFoundError(f"Required public file missing: {src}")
        shutil.copy2(src, out_dir / rel)

    for rel in PUBLIC_DIRS:
        src = root / rel
        if not src.is_dir():
            raise FileNotFoundError(f"Required public directory missing: {src}")
        shutil.copytree(src, out_dir / rel)

    # Disable Jekyll processing on GitHub Pages so files/dirs serve verbatim.
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages artifact directory.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root directory")
    parser.add_argument("--out", type=Path, default=Path("_site"), help="Output directory")
    args = parser.parse_args()

    build_site(args.root.resolve(), args.out.resolve())
    file_count = sum(1 for p in args.out.resolve().rglob("*") if p.is_file())
    print(f"BUILT SITE: {file_count} files -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
