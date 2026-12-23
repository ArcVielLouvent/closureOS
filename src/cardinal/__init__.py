"""
Cardinal SAO — Full-Spectrum Autonomous Self-Healing Supervisor for Closure OS.

Architecture:
  1. Full-OS Coverage: Continuously observes and self-heals the ENTIRE operating system:
     - Core OS kernel pressure (PSI), systemd core units, Arch packages, and SHA-256 core file integrity
     - Kernel & hardware drivers (udev subsystem verification, safe module reload, GPU/Wi-Fi/BT fault recovery)
     - Server OS workloads & network/security units (sshd, nftables, fail2ban, closure-services.slice)
     - Desktop UI shell components (Quickshell: Dock, HUD, Companion, Launcher; swaybg; dunst; SysMon)
     - Native Linux applications & background services (cgroups v2 containment + recovery)
     - Proton / Windows isolated prefixes (stale lock/shader cache repair, scoped wineserver
       cleanup, and isolated prefix recovery without impacting the host OS or other prefixes)
  2. Unsaved-Data Whitelist Safety: Protects interactive editors (VS Code, vim, LibreOffice, etc.)
     from destructive force-kills, applying gentle containment/cache recovery instead.
"""

__version__ = "2.1.0"
__policy__ = "FULL_SPECTRUM_SELF_HEALING_OS_DRIVERS_UI_APPS_PROTON"
