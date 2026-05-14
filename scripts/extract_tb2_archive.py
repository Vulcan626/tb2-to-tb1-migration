#!/usr/bin/env python3
"""Extract a TB2 archive into a workspace-local tmp directory."""

from __future__ import annotations

import argparse
import tarfile
from pathlib import Path


SKIP_NAMES = {".DS_Store", "__MACOSX"}
SKIP_PREFIXES = ("._",)


def should_skip(path: Path) -> bool:
    return any(part in SKIP_NAMES or part.startswith(SKIP_PREFIXES) for part in path.parts)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract a Harbor/TB2 tar.gz into a workspace-local tmp directory."
    )
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("tmp/tb2_extracted"),
        help="Directory to extract into. Uses the current workspace tmp by default.",
    )
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    archive = args.archive
    output_dir = args.output_dir

    if not archive.is_file():
        raise SystemExit(f"[ERROR] Archive not found: {archive}")

    if output_dir.exists():
        if not args.overwrite:
            raise SystemExit(
                f"[ERROR] Output directory already exists: {output_dir}. Use --overwrite."
            )
        for child in output_dir.iterdir():
            if child.is_dir():
                import shutil

                shutil.rmtree(child)
            else:
                child.unlink()
    output_dir.mkdir(parents=True, exist_ok=True)

    with tarfile.open(archive, "r:gz") as tar:
        members = [member for member in tar.getmembers() if not should_skip(Path(member.name))]
        tar.extractall(output_dir, members=members)

    roots = sorted({Path(member.name).parts[0] for member in members if member.name})
    print("------ TB2 Archive Extraction ------")
    print(f"[INFO] archive={archive}")
    print(f"[INFO] output_dir={output_dir}")
    print(f"[INFO] top_level_roots={roots}")
    if len(roots) == 1:
        print(f"[COMPLETED] extracted_root={output_dir / roots[0]}")
    else:
        print("[COMPLETED] extracted multiple top-level roots")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
