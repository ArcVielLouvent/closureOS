#!/usr/bin/env python3
"""The version of the release being built: the one in VERSION, or the next free patch number.

    release_version.py                 reads the tags of origin with git
    release_version.py --tags FILE     reads tag names (or `git ls-remote --tags` lines) from FILE
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def next_version(base: str, tags: Iterable[str]) -> str:
    match = SEMVER.match(base.strip())
    if not match:
        raise ValueError(f"VERSION must be MAJOR.MINOR.PATCH, not {base!r}")
    major, minor, patch = (int(part) for part in match.groups())
    # only clean release tags count; the old v1.0.0-<date>-<commit> ones do not
    taken = [int(m.group(1)) for line in tags
             if (m := re.search(rf"(?:^|/)v{major}\.{minor}\.(\d+)(?:\^\{{\}})?$", line.strip()))]
    if taken and max(taken) >= patch:
        patch = max(taken) + 1
    return f"{major}.{minor}.{patch}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tags", type=Path, help="file with existing tags instead of asking origin")
    args = parser.parse_args()
    if args.tags:
        tags = args.tags.read_text(encoding="utf-8").splitlines()
    else:
        tags = subprocess.run(["git", "ls-remote", "--tags", "origin"], cwd=ROOT, check=True, capture_output=True,
                              text=True).stdout.splitlines()
    print(next_version((ROOT / "VERSION").read_text(encoding="utf-8"), tags))
    return 0


if __name__ == "__main__":
    sys.exit(main())
