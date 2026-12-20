"""
Cardinal SAO — Autonomous Event-Driven System Supervisor for Closure OS.

Locked Architectural Invariants:
  1. Core OS Focus Only: monitors kernel events, PSI, systemd core units, and core file integrity.
  2. Autonomous Background Self-Healing: executes recovery helpers asynchronously on main OS faults.
  3. Zero Wine/Proton Runtime Interference: NEVER repairs, resets, modifies, or auto-recovers
     Wine/Proton prefixes or Windows runtime processes; only applies passive cgroups v2 containment
     when an application fault threatens core OS stability.
"""

__version__ = "1.0.0"
__policy__ = "LOCKED_CORE_ONLY_NO_WINE_INTERFERENCE"
