#!/usr/bin/env python3
"""
Backward-compatible shim forwarding to Closure OS Integrated Proton Subsystem Runner (`closure_proton_runner.py`).
"""

from __future__ import annotations

import sys

try:
    from .closure_proton_runner import detect_runtime_capabilities, main
except ImportError:
    from closure_proton_runner import detect_runtime_capabilities, main

__all__ = ["detect_runtime_capabilities", "main"]

if __name__ == "__main__":
    sys.exit(main())
