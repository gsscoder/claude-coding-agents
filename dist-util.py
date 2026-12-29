#!/usr/bin/env python3
"""Build slopless-kit distribution zips."""

import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
TOP_DIRS = ("agents", "skills")


def version_suffix() -> str:
    """Return the tag on HEAD, or 'latest' when none is present."""
    try:
        tag = subprocess.run(
            ["git", "describe", "--tags", "--exact-match", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return tag or "latest"
    except (FileNotFoundError, subprocess.CalledProcessError):
        return "latest"


def zip_arcname(root_name: str, path: Path) -> str:
    """Map a repo path to its zip path: drop the tool folder of an agent, the
    category and any 'specialists' segment, keeping everything below it."""
    rel = path.relative_to(ROOT / root_name)
    if root_name == "agents":
        rel = rel.relative_to("claude")
    parts = list(rel.parts[1:] or rel.parts)
    if parts[0] == "specialists":
        parts = parts[1:]
    return str(Path(root_name, *parts))


def pack() -> int:
    DIST_DIR.mkdir(exist_ok=True)
    archive = DIST_DIR / f"slopless-kit-{version_suffix()}.zip"

    seen = {}
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for root_name in TOP_DIRS:
            for path in sorted((ROOT / root_name).rglob("*")):
                if not path.is_file():
                    continue
                arcname = zip_arcname(root_name, path)
                previous = seen.get(arcname)
                if previous is not None:
                    sys.exit(f"error: zip collision at {arcname}: {previous} and {path}")
                seen[arcname] = path
                zf.write(path, arcname)

    print(archive.resolve())
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="dist-util", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("pack", help="package agents/ and skills/ into dist/")

    parser.parse_args()
    return pack()


if __name__ == "__main__":
    raise SystemExit(main())
