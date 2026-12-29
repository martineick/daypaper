<div align="center">
  <img src="data/icons/io.github.martineick.daypaper.svg" width="128" height="128" alt="Daypaper logo">
  <h1>Daypaper</h1>
  <p>Use dynamic wallpapers from macOS on GNOME.</p>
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
- Choose how one image changes to the next: instantly, with a short fade, or
  continuously.
- Keep converted wallpapers and switch between them.

## Install

Daypaper needs GTK 4, libadwaita 1.8, PyGObject, Pillow and libheif with HEVC
support. On Fedora, HEVC support is in `libheif-freeworld` from
[RPM Fusion](https://rpmfusion.org/Configuration).

Building also needs Meson, gettext, the GLib development tools,
`desktop-file-validate` and `appstreamcli`.

    git clone https://github.com/martineick/daypaper.git
    cd daypaper
    meson setup build --prefix ~/.local
    meson install -C build

Then open Daypaper from the app grid. Uninstall with `ninja -C build uninstall`.

## How it works

- Images are converted to sRGB JPEGs in `~/.local/share/daypaper/wallpapers`, together with
  a GNOME slideshow. They are also listed in Settings → Appearance.
- Wallpapers that follow the sun use the main city of your time zone as the
  location. Your actual location is never requested.
- While a dynamic wallpaper is set, `daypaper-refresh.timer` recalculates its
  schedule each day, for the seasons and daylight saving. It turns itself off
  when you choose another wallpaper.

Run the tests with `meson test -C build`.

## License

Copyright © 2026 Martin Eick

Daypaper is free software: you can redistribute it and/or modify it under the
terms of the [GNU General Public License](LICENSE), version 3 or any later version.
It comes with no warranty.

This app was vibe coded with Claude Code.
