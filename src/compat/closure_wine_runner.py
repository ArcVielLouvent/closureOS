#!/usr/bin/env python3
"""
Backward-compatible shim forwarding to Closure OS Proton-First Runner (`closure_proton_runner.py`).
"""

from __future__ import annotations

import sys

from closure_proton_runner import main

if __name__ == "__main__":
    sys.exit(main())
