# Closure OS stability and portability report

1 passed, 2 failed, 0 observed only. KVM: True

| Scenario | Check | Result | Detail |
|---|---|---|---|
| install | USB SSD visible to the live system | PASS |  |
| install | installer finishes (started from a BIOS session) | FAIL | SH, mkinitcpio, PRTS-Crimson GRUB theme)... Could not reach the Closure OS release (HTTP Error 404: Not Found). The tested Arch snapshot stays where it is; nothing is pulled ahead of testing. :: Proceed with installation? [Y/n] Generating locales... en_US.UTF-8... done Generation complete. Created s |
| install | installation | FAIL | installation failed Traceback (most recent call last): File "/home/runner/work/closureOS/closureOS/tests/stability/qemu_stability.py", line 462, in main base = install(Path(args.iso).resolve(), work, art) ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ File "/home/runner/work/closureOS/closureOS/tests/ |
