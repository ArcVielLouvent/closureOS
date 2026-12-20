"""Core OS file & configuration integrity checker (excludes Wine/Proton and user workspaces)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from .config import CardinalConfig, is_wine_proton_target


@dataclass
class IntegrityReport:
    checked: int
    corrupted: List[str]
    missing: List[str]

    @property
    def healthy(self) -> bool:
        return not self.corrupted and not self.missing


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class IntegrityChecker:
    """Verifies SHA-256 checksums of core Closure OS files against a golden manifest."""

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg

    def build_manifest(self, paths: List[Path]) -> Dict[str, str]:
        manifest: Dict[str, str] = {}
        for p in paths:
            if is_wine_proton_target(str(p)):
                continue
            if p.exists() and p.is_file():
                manifest[str(p)] = sha256_file(p)
        self.cfg.integrity_manifest.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"{digest}  {filepath}" for filepath, digest in sorted(manifest.items())]
        self.cfg.integrity_manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return manifest

    def verify(self) -> IntegrityReport:
        if not self.cfg.integrity_manifest.exists():
            return IntegrityReport(checked=0, corrupted=[], missing=[])

        checked = 0
        corrupted: List[str] = []
        missing: List[str] = []

        for line in self.cfg.integrity_manifest.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            expected, raw_path = parts[0], parts[1].strip()
            if is_wine_proton_target(raw_path):
                continue
            p = Path(raw_path)
            checked += 1
            if not p.exists():
                missing.append(raw_path)
            else:
                try:
                    actual = sha256_file(p)
                    if actual != expected:
                        corrupted.append(raw_path)
                except OSError:
                    corrupted.append(raw_path)

        return IntegrityReport(checked=checked, corrupted=corrupted, missing=missing)
