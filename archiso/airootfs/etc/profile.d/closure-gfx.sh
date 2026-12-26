# Closure OS — "safe graphics" boot (nomodeset): no GPU driver, so the desktop renders in software.
if grep -qw nomodeset /proc/cmdline 2>/dev/null; then
    export WLR_RENDERER=pixman LIBGL_ALWAYS_SOFTWARE=1
fi
