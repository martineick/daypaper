<div align="center">
  <img src="data/icons/io.github.martineick.daypaper.svg" width="128" height="128" alt="Daypaper logo">
  <h1>Daypaper</h1>
  <p>Use dynamic wallpapers from macOS on Linux.</p>
  <p>
    <a href="https://github.com/martineick/daypaper/releases/latest/download/daypaper.flatpak"><img src="docs/download.svg" width="240" height="56" alt="Download Flatpak"></a>
    <br>
    <sub>For Intel and AMD computers · <a href="#install">How to install</a></sub>
  </p>
</div>

Open a HEIC wallpaper, preview it at any time of day, and set it as a wallpaper
that changes through the day.

<p align="center">
  <img src="docs/screenshots/preview-day.png" width="19%" alt="Previewing a wallpaper in the morning, in light style">
  <img src="docs/screenshots/preview-evening.png" width="19%" alt="Previewing the same wallpaper in the evening, in dark style">
  <img src="docs/screenshots/preparing.png" width="19%" alt="A new wallpaper in the list while its images are prepared">
  <img src="docs/screenshots/library.png" width="19%" alt="The list of converted wallpapers">
  <img src="docs/screenshots/preferences.png" width="19%" alt="Preferences for fading and location">
</p>

## Features

- Preview how a wallpaper looks at any time of day, or play it day after day in a loop.
- See on the timeline when each image takes over.
- Set a wallpaper right away, while Daypaper prepares the other images.
- Fade gently from one image to the next, over the last 15 minutes before a change.
- Follow the clock, the sun, or light and dark style, just as the wallpaper was
  made to.
- Keep converted wallpapers, open them to see their day, and switch between them.
- Fits in on your desktop: an Adwaita look on GNOME, and your own colours, font and
  Breeze style on KDE Plasma.

## Find wallpapers

[Dynamic Wallpaper Club](https://www.dynamicwallpaper.club/) has many wallpapers made
by its users. It isn't connected to Daypaper, and the wallpapers belong to the people
who made them. HEIC wallpapers copied from a Mac work too.

## Supported desktops

Daypaper changes the wallpaper through the desktop's
[wallpaper portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Wallpaper.html).
On desktops without the portal, Daypaper can't set wallpapers.

It is developed on GNOME. On KDE Plasma it takes on your colours, font and Breeze
style, but it has only been tested with a simulated KDE desktop so far. If you use
Plasma, [tell me how it works](https://github.com/martineick/daypaper/issues).

<p align="center">
  <img src="docs/screenshots/kde-style.png" width="66%" alt="Preview of the style used on KDE Plasma, light and dark">
</p>

## Install

1. [Download Daypaper](https://github.com/martineick/daypaper/releases/latest/download/daypaper.flatpak).
2. Open the downloaded file. Your software app, such as GNOME Software or
   Discover, shows Daypaper with an **Install** button.
3. Open Daypaper from your app menu.

If the file doesn't open, install it from a terminal instead:

    flatpak install --user ~/Downloads/daypaper.flatpak

You need Flatpak, which most distributions include. If yours doesn't, see
[flatpak.org/setup](https://flatpak.org/setup/). The first install also downloads
the GNOME runtime from Flathub, which can take a few minutes. HEIC support is
included.

Daypaper then updates together with your other Flatpak apps, through your software app
or `flatpak update`. If you have version 1.2 or older, uninstall it once and
install the new file to start getting updates. Choose to keep the app's data, and your
wallpapers will still be there. In a terminal:

    flatpak uninstall --user io.github.martineick.daypaper
    flatpak install --user ~/Downloads/daypaper.flatpak

## Build it yourself

### Flatpak

This should also work on ARM computers, though it hasn't been tested there:

    git clone https://github.com/martineick/daypaper.git
    cd daypaper
    flatpak-builder --user --install --install-deps-from=flathub --force-clean \
      build-flatpak build-aux/flatpak/io.github.martineick.daypaper.yml

### From source

Daypaper needs GTK 4, libadwaita 1.8, PyGObject, Pillow and libheif 1.19 or newer
with HEVC support. On Fedora, HEVC support is in `libheif-freeworld` from
[RPM Fusion](https://rpmfusion.org/Configuration).

Building also needs Meson, gettext, the GLib development tools,
`desktop-file-validate`, `appstreamcli` and `dbus-run-session`.

    meson setup build --prefix ~/.local
    meson install -C build

Uninstall with `ninja -C build uninstall`.

## How it works

- Images are converted to sRGB JPEGs and kept in Daypaper's data folder. The one for
  the current time comes first, so your desktop changes within a few seconds. You can
  close the window while the rest is prepared.
- Small previews of the last 8 files you opened are kept in the cache folder, so they
  open at once the next time.
- What counts is how a wallpaper is scheduled, not how many images it has. Two images
  for light and dark follow your desktop's style. Images with a time or a position of
  the sun change then. Images without either are spread evenly over the day.
- While a wallpaper is in use, a small background process changes the picture at
  the right times. It also starts when you log in. Your desktop asks for
  permission the first time.
- Daypaper can't tell when you choose another wallpaper elsewhere. Press **Stop**
  next to the current wallpaper first, or it will be changed back at the next time
  of day.
- Before a change, Daypaper mixes the two images and updates the picture once a
  minute. Wallpapers that don't say when their images belong switch directly. You
  can turn fading off in Preferences.
- Wallpapers that follow the sun use the main city of your time zone as the
  location. In Preferences you can enter coordinates instead, or choose
  **Automatic**. Only then does Daypaper ask your desktop for your location. It is
  rounded to about 10 km and stays on your computer.

Run the tests with `meson test -C build`.

## License

Copyright © 2026 Martin Eick

Daypaper is free software: you can redistribute it and/or modify it under the
terms of the [GNU General Public License](LICENSE), version 3 or any later version.
It comes with no warranty.

The icons used on KDE Plasma come from [Breeze](data/breeze/README), by Uri Herrera and
others, under the LGPL 3 or later.

This app was vibe coded with Claude Code.
