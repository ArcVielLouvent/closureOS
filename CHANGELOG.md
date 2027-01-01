# Closure OS changelog

Versions follow MAJOR.MINOR.PATCH. The number in `VERSION` names the release; if that tag already exists, CI
takes the next free patch number. An installed system gets every release with `sudo closure-update`.

## 1.1.0

Boot and installation
- New boot animation made from the Closure video, following how far the boot really is.
- New boot menu that waits for a choice (no countdown), finds Windows and other Linux systems, and shows one of
  three artworks at random on every start. The USB stick has the same menu and can start an installed Closure OS.
- The installer checks what it wrote to the disk, adds a "Closure OS" entry to the firmware, asks for the time
  zone and keeps the clock right next to Windows.
- External SSD in a USB enclosure: the "USB fix" entry works on enclosures that need the older driver, and a
  portable disk gets its boot loader written again when the system is updated.

Desktop
- Cardinal reports only what it really repaired; the work mode setting changes the system and shows its state.
- Long notifications wrap inside their box.
- Installing a `.jar`, or an app that has a Linux version, no longer goes through Wine.
- Closure is on the desktop again (her artwork was missing from the build).
- Smaller bar and dock on 1366x768; maximized windows use the screen, and the dock steps aside for them.
- The idle desktop uses far less processor: fewer redraws, and no more endless repainting on machines that
  draw without a graphics driver.

Apps
- Control Hub searches Arch, Flathub and a list of Windows programs together, marked LINUX or WINDOWS.
- Every Windows program gets its own prefix, with fonts and common runtimes added on first use.
- The update installs Wine, winetricks and Flatpak if they are missing, so it downloads more than usual.

## 1.0.0

First installable release.
