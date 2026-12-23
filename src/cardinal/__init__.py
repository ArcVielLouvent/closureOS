"""
Cardinal SAO — Full-Spectrum Autonomous Self-Healing Supervisor for Closure OS.

Architecture:
  1. Full-OS Coverage: Continuously observes and self-heals the ENTIRE operating system:
     - Core OS kernel pressure (PSI), systemd core units, and SHA-256 core file integrity
     - Server OS workloads & network/security units (SSH, nftables, fail2ban, closure-services.slice)
     - Desktop UI shell components (Quickshell: Dock, HUD, Companion, Launcher; swaybg; dunst)
     - Native Linux applications & background services (cgroups v2 containment + recovery)
     - Wine/Proton: ZERO interference — no auto-recovery or prefix reset; only cgroups v2
         containment so an application failure cannot spread to the host OS
  2. Unsaved-Data Whitelist Safety: Protects interactive editors (VS Code, vim, LibreOffice, etc.)
     from destructive force-kills, applying gentle containment/cache recovery instead.
"""

__version__ = "2.0.0"
__policy__ = "SELF_HEALING_OS_UI_APPS_PROTON_CONTAINMENT_ONLY"
