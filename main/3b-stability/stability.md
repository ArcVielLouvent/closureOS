# Closure OS stability and portability report

198 passed, 0 failed, 6 observed only. KVM: True

| Scenario | Check | Result | Detail |
|---|---|---|---|
| install | USB SSD visible to the live system | PASS |  |
| install | installer finishes (started from a BIOS session) | PASS |  |
| install | test console added to the installed disk | PASS |  |
| uefi-usb | boots from the installed disk | PASS |  |
| uefi-usb | systemd finished booting | PASS |  |
| uefi-usb | no failed units | PASS |  |
| uefi-usb | display manager active | PASS |  |
| uefi-usb | NetworkManager active | PASS |  |
| uefi-usb | network card detected | PASS |  |
| uefi-usb | Cardinal daemon answers | PASS |  |
| uefi-usb | GPU probe runs | PASS |  |
| uefi-usb | no firmware load failures | PASS |  |
| uefi-usb | AMD Radeon firmware installed | PASS |  |
| uefi-usb | Vulkan driver present: radeon | PASS |  |
| uefi-usb | Vulkan driver present: intel | PASS |  |
| uefi-usb | Vulkan driver present: nouveau | PASS |  |
| uefi-usb | Vulkan driver present: lvp | PASS |  |
| uefi-usb | fallback UEFI loader on disk | PASS |  |
| uefi-usb | live-session passwordless sudo removed | PASS |  |
| uefi-usb | root is btrfs with rollback snapshots | PASS |  |
| uefi-usb | pacman keyring can verify packages | PASS |  |
| uefi-usb | only NetworkManager configures the network | PASS |  |
| uefi-usb | boot does not wait for a network time server | PASS |  |
| uefi-usb | closing the lid suspends | PASS |  |
| uefi-usb | kernel has no panic/oops/lockup | PASS |  |
| uefi-usb | labwc session running | PASS |  |
| uefi-usb | shell running | PASS |  |
| uefi-usb | wallpaper process running | PASS |  |
| uefi-usb | shell still running after 20 s | PASS |  |
| uefi-usb | idle desktop RAM below 1800 MB | PASS |  |
| uefi-usb | shell restarts after being killed | PASS |  |
| uefi-usb | kernel has no panic/oops/lockup | PASS |  |
| uefi-usb | clean shutdown | PASS |  |
| bios-usb-lowram | boots from the installed disk | PASS |  |
| bios-usb-lowram | systemd finished booting | PASS |  |
| bios-usb-lowram | no failed units | PASS |  |
| bios-usb-lowram | display manager active | PASS |  |
| bios-usb-lowram | NetworkManager active | PASS |  |
| bios-usb-lowram | network card detected | PASS |  |
| bios-usb-lowram | Cardinal daemon answers | PASS |  |
| bios-usb-lowram | GPU probe runs | PASS |  |
| bios-usb-lowram | no firmware load failures | PASS |  |
| bios-usb-lowram | AMD Radeon firmware installed | PASS |  |
| bios-usb-lowram | Vulkan driver present: radeon | PASS |  |
| bios-usb-lowram | Vulkan driver present: intel | PASS |  |
| bios-usb-lowram | Vulkan driver present: nouveau | PASS |  |
| bios-usb-lowram | Vulkan driver present: lvp | PASS |  |
| bios-usb-lowram | fallback UEFI loader on disk | PASS |  |
| bios-usb-lowram | live-session passwordless sudo removed | PASS |  |
| bios-usb-lowram | root is btrfs with rollback snapshots | PASS |  |
| bios-usb-lowram | pacman keyring can verify packages | PASS |  |
| bios-usb-lowram | only NetworkManager configures the network | PASS |  |
| bios-usb-lowram | boot does not wait for a network time server | PASS |  |
| bios-usb-lowram | closing the lid suspends | PASS |  |
| bios-usb-lowram | kernel has no panic/oops/lockup | PASS |  |
| bios-usb-lowram | labwc session running | PASS |  |
| bios-usb-lowram | shell running | PASS |  |
| bios-usb-lowram | wallpaper process running | PASS |  |
| bios-usb-lowram | shell still running after 20 s | PASS |  |
| bios-usb-lowram | idle desktop RAM below 1800 MB | PASS |  |
| bios-usb-lowram | shell restarts after being killed | PASS |  |
| bios-usb-lowram | kernel has no panic/oops/lockup | PASS |  |
| bios-usb-lowram | clean shutdown | PASS |  |
| uefi-sata | boots from the installed disk | PASS |  |
| uefi-sata | systemd finished booting | PASS |  |
| uefi-sata | no failed units | PASS |  |
| uefi-sata | display manager active | PASS |  |
| uefi-sata | NetworkManager active | PASS |  |
| uefi-sata | network card detected | PASS |  |
| uefi-sata | Cardinal daemon answers | PASS |  |
| uefi-sata | GPU probe runs | PASS |  |
| uefi-sata | no firmware load failures | PASS |  |
| uefi-sata | AMD Radeon firmware installed | PASS |  |
| uefi-sata | Vulkan driver present: radeon | PASS |  |
| uefi-sata | Vulkan driver present: intel | PASS |  |
| uefi-sata | Vulkan driver present: nouveau | PASS |  |
| uefi-sata | Vulkan driver present: lvp | PASS |  |
| uefi-sata | fallback UEFI loader on disk | PASS |  |
| uefi-sata | live-session passwordless sudo removed | PASS |  |
| uefi-sata | root is btrfs with rollback snapshots | PASS |  |
| uefi-sata | pacman keyring can verify packages | PASS |  |
| uefi-sata | only NetworkManager configures the network | PASS |  |
| uefi-sata | boot does not wait for a network time server | PASS |  |
| uefi-sata | closing the lid suspends | PASS |  |
| uefi-sata | kernel has no panic/oops/lockup | PASS |  |
| uefi-sata | labwc session running | PASS |  |
| uefi-sata | shell running | PASS |  |
| uefi-sata | wallpaper process running | PASS |  |
| uefi-sata | shell still running after 20 s | PASS |  |
| uefi-sata | idle desktop RAM below 1800 MB | PASS |  |
| uefi-sata | shell restarts after being killed | PASS |  |
| uefi-sata | kernel has no panic/oops/lockup | PASS |  |
| uefi-sata | clean shutdown | PASS |  |
| bios-nvme-oldcpu | boots from the installed disk | PASS |  |
| bios-nvme-oldcpu | systemd finished booting | PASS |  |
| bios-nvme-oldcpu | no failed units | PASS |  |
| bios-nvme-oldcpu | display manager active | PASS |  |
| bios-nvme-oldcpu | NetworkManager active | PASS |  |
| bios-nvme-oldcpu | network card detected | PASS |  |
| bios-nvme-oldcpu | Cardinal daemon answers | PASS |  |
| bios-nvme-oldcpu | GPU probe runs | PASS |  |
| bios-nvme-oldcpu | no firmware load failures | PASS |  |
| bios-nvme-oldcpu | AMD Radeon firmware installed | PASS |  |
| bios-nvme-oldcpu | Vulkan driver present: radeon | PASS |  |
| bios-nvme-oldcpu | Vulkan driver present: intel | PASS |  |
| bios-nvme-oldcpu | Vulkan driver present: nouveau | PASS |  |
| bios-nvme-oldcpu | Vulkan driver present: lvp | PASS |  |
| bios-nvme-oldcpu | fallback UEFI loader on disk | PASS |  |
| bios-nvme-oldcpu | live-session passwordless sudo removed | PASS |  |
| bios-nvme-oldcpu | root is btrfs with rollback snapshots | PASS |  |
| bios-nvme-oldcpu | pacman keyring can verify packages | PASS |  |
| bios-nvme-oldcpu | only NetworkManager configures the network | PASS |  |
| bios-nvme-oldcpu | boot does not wait for a network time server | PASS |  |
| bios-nvme-oldcpu | closing the lid suspends | PASS |  |
| bios-nvme-oldcpu | kernel has no panic/oops/lockup | PASS |  |
| bios-nvme-oldcpu | labwc session running | WARN |  |
| bios-nvme-oldcpu | shell running | WARN |  |
| bios-nvme-oldcpu | wallpaper process running | WARN |  |
| bios-nvme-oldcpu | shell still running after 20 s | WARN |  |
| bios-nvme-oldcpu | idle desktop RAM below 1800 MB | PASS |  |
| bios-nvme-oldcpu | shell restarts after being killed | WARN |  |
| bios-nvme-oldcpu | kernel has no panic/oops/lockup | PASS |  |
| bios-nvme-oldcpu | clean shutdown | PASS |  |
| safe-graphics | recovery boot entry works | PASS |  |
| safe-graphics | labwc session running | PASS |  |
| safe-graphics | shell running | PASS |  |
| safe-graphics | wallpaper process running | PASS |  |
| safe-graphics | shell still running after 20 s | PASS |  |
| safe-graphics | idle desktop RAM below 1800 MB | PASS |  |
| safe-graphics | shell restarts after being killed | PASS |  |
| safe-graphics | kernel has no panic/oops/lockup | PASS |  |
| old-radeon-lts | recovery boot entry works | PASS |  |
| old-radeon-lts | labwc session running | PASS |  |
| old-radeon-lts | shell running | PASS |  |
| old-radeon-lts | wallpaper process running | PASS |  |
| old-radeon-lts | shell still running after 20 s | PASS |  |
| old-radeon-lts | idle desktop RAM below 1800 MB | PASS |  |
| old-radeon-lts | shell restarts after being killed | PASS |  |
| old-radeon-lts | kernel has no panic/oops/lockup | PASS |  |
| powercut | cut #1: boots again and synced data intact | PASS |  |
| powercut | cut #2: boots again and synced data intact | PASS |  |
| powercut | cut #3: boots again and synced data intact | PASS |  |
| powercut | btrfs scrub finds no errors | PASS |  |
| powercut | btrfs device error counters are zero | PASS |  |
| powercut | kernel has no panic/oops/lockup | PASS |  |
| rollback | rollback command succeeds after a broken update | PASS |  |
| rollback | reboot brings the removed program back | PASS |  |
| rollback | systemd finished booting | PASS |  |
| rollback | no failed units | PASS |  |
| rollback | display manager active | PASS |  |
| rollback | NetworkManager active | PASS |  |
| rollback | network card detected | PASS |  |
| rollback | Cardinal daemon answers | PASS |  |
| rollback | GPU probe runs | PASS |  |
| rollback | no firmware load failures | PASS |  |
| rollback | AMD Radeon firmware installed | PASS |  |
| rollback | Vulkan driver present: radeon | PASS |  |
| rollback | Vulkan driver present: intel | PASS |  |
| rollback | Vulkan driver present: nouveau | PASS |  |
| rollback | Vulkan driver present: lvp | PASS |  |
| rollback | fallback UEFI loader on disk | PASS |  |
| rollback | live-session passwordless sudo removed | PASS |  |
| rollback | root is btrfs with rollback snapshots | PASS |  |
| rollback | pacman keyring can verify packages | PASS |  |
| rollback | only NetworkManager configures the network | PASS |  |
| rollback | boot does not wait for a network time server | PASS |  |
| rollback | closing the lid suspends | PASS |  |
| rollback | kernel has no panic/oops/lockup | PASS |  |
| faults | serial console attached for the shutdown trace | PASS |  |
| faults | 2000 parallel requests, no deadlock | PASS |  |
| faults | 2000 parallel requests, no errors | PASS |  |
| faults | Cardinal alive afterwards | PASS |  |
| faults | stress-ng 600s completes | PASS |  |
| faults | Cardinal alive after load | PASS |  |
| faults | display manager alive after load | PASS |  |
| faults | kernel has no panic/oops/lockup | PASS |  |
| faults | memory exhaustion returns control | PASS |  |
| faults | Cardinal alive after out-of-memory | PASS |  |
| faults | display manager alive after out-of-memory | PASS |  |
| faults | kernel has no panic/oops/lockup | PASS |  |
| faults | filesystem is full | PASS |  |
| faults | Cardinal answers on a full disk | PASS |  |
| faults | space recovered | PASS |  |
| faults | writes work again | PASS |  |
| faults | daemon survives 90199 malformed requests | PASS |  |
| faults | random invalid syscalls do not harm the system | PASS |  |
| faults | kernel has no panic/oops/lockup | PASS |  |
| faults | network flood completes | PASS |  |
| faults | NetworkManager alive after flood | PASS |  |
| faults | kernel has no panic/oops/lockup | PASS |  |
| faults | bad sector is reported as an I/O error, not a hang | PASS |  |
| faults | USB stick detected when plugged (#1) | PASS |  |
| faults | USB stick yanked while writing (#1) | PASS |  |
| faults | USB stick detected when plugged (#2) | PASS |  |
| faults | USB stick yanked while writing (#2) | PASS |  |
| faults | USB stick detected when plugged (#3) | PASS |  |
| faults | USB stick yanked while writing (#3) | PASS |  |
| faults | suspend and resume #1 | PASS |  |
| faults | suspend and resume #2 | PASS |  |
| faults | suspend and resume #3 | PASS |  |
| faults | suspend and resume #4 | PASS |  |
| faults | suspend and resume #5 | PASS |  |
| faults | firmware restores the power-management registers after resume | WARN | registers lost in cycles [1, 2, 3, 4, 5]; the harness wrote them back, as real firmware would |
| faults | clean shutdown after all faults | PASS |  |
