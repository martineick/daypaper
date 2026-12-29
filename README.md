<div align="center">
  <img src="data/icons/io.github.martineick.daypaper.svg" width="128" height="128" alt="Daypaper logo">
  <h1>Daypaper</h1>
  <p>Use dynamic wallpapers from macOS on Linux.</p>
</div>

Open a HEIC wallpaper, preview it at any time of day, and set it as a wallpaper
that changes through the day.

<p align="center">
  <img src="docs/screenshots/preview-day.png" width="32%" alt="Previewing a wallpaper in the morning, in light style">
  <img src="docs/screenshots/preview-evening.png" width="32%" alt="Previewing the same wallpaper in the evening, in dark style">
  <img src="docs/screenshots/library.png" width="32%" alt="The list of converted wallpapers">
</p>

## Features

- Preview how a wallpaper looks at any time of day.
- Follow the clock, the sun, or light and dark style, just as the wallpaper was
  made to.
- Keep converted wallpapers and switch between them.

## Supported desktops

Daypaper changes the wallpaper through the desktop's
[wallpaper portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Wallpaper.html).
It is developed on GNOME. KDE Plasma has the portal too, but Daypaper hasn't been
tested there yet. On desktops without the portal, Daypaper can't set wallpapers.

## Install

### Flatpak

Build and install it with `flatpak-builder`:

    git clone https://github.com/martineick/daypaper.git
    cd daypaper
    flatpak-builder --user --install --install-deps-from=flathub --force-clean \
      build-flatpak build-aux/flatpak/io.github.martineick.daypaper.yml

HEIC support is included.

### From source

Daypaper needs GTK 4, libadwaita 1.8, PyGObject, Pillow and libheif with HEVC
support. On Fedora, HEVC support is in `libheif-freeworld` from
[RPM Fusion](https://rpmfusion.org/Configuration).

Building also needs Meson, gettext, the GLib development tools,
`desktop-file-validate`, `appstreamcli` and `dbus-run-session`.

    meson setup build --prefix ~/.local
    meson install -C build

Uninstall with `ninja -C build uninstall`.

## How it works

- Images are converted to sRGB JPEGs and kept in Daypaper's data folder.
- While a wallpaper is in use, a small background process changes the picture at
  the right times. It also starts when you log in. Your desktop asks for
  permission the first time.
- Daypaper can't tell when you choose another wallpaper elsewhere. Press the stop
  button next to the current wallpaper first, or it will be changed back at the
  next time of day.
- Wallpapers that follow the sun use the main city of your time zone as the
  location. Your actual location is never requested.

Run the tests with `meson test -C build`.

## License

Copyright © 2026 Martin Eick

Daypaper is free software: you can redistribute it and/or modify it under the
terms of the [GNU General Public License](LICENSE), version 3 or any later version.
It comes with no warranty.

This app was vibe coded with Claude Code.
