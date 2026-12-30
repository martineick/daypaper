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
that changes through the day. That is all Daypaper does, and it is meant to stay small.

<p align="center">
  <img src="docs/screenshots/preview-day.png" width="19%" alt="Previewing a wallpaper in the morning, in light style">
  <img src="docs/screenshots/preview-evening.png" width="19%" alt="Previewing the same wallpaper in the evening, in dark style">
  <img src="docs/screenshots/preparing.png" width="19%" alt="A new wallpaper in the list while its images are prepared">
  <img src="docs/screenshots/library.png" width="19%" alt="The list of converted wallpapers">
  <img src="docs/screenshots/preferences.png" width="19%" alt="Preferences for fading and location">
</p>

- Follows the clock, the sun, or light and dark style, as the wallpaper was made to.
- Fades gently from one image to the next.
- Keeps your wallpapers, so you can switch between them.

## Install

1. [Download Daypaper](https://github.com/martineick/daypaper/releases/latest/download/daypaper.flatpak).
2. Open the file and press **Install** in your software app.
3. Open Daypaper from your app menu.

If the file doesn't open, use a terminal:

    flatpak install --user ~/Downloads/daypaper.flatpak

You need [Flatpak](https://flatpak.org/setup/), which most distributions include.
Daypaper updates together with your other Flatpak apps.

## Find wallpapers

[Dynamic Wallpaper Club](https://www.dynamicwallpaper.club/) has many, made by its
users. HEIC wallpapers copied from a Mac work too.

## Good to know

- The picture keeps changing after you close the window, and after you log in again.
- Before you choose another wallpaper elsewhere, open the current one in Daypaper and
  press **Stop Changing**, or it will be changed back.
- Wallpapers that follow the sun use your time zone's main city. You can choose another
  place in Preferences.

## Supported desktops

Your desktop must support the
[wallpaper portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Wallpaper.html).
Daypaper is developed on GNOME. KDE Plasma has only been tested in simulation so far, so
[tell me how it works](https://github.com/martineick/daypaper/issues) if you use it.

## Build it yourself

With Flatpak:

    git clone https://github.com/martineick/daypaper.git
    cd daypaper
    flatpak-builder --user --install --install-deps-from=flathub --force-clean \
      build-flatpak build-aux/flatpak/io.github.martineick.daypaper.yml

Or with Meson:

    meson setup build --prefix ~/.local
    meson install -C build
    meson test -C build

This needs GTK 4, libadwaita 1.8, PyGObject, Pillow, gettext, the GLib development tools,
`desktop-file-validate`, `appstreamcli`, `dbus-run-session`, and libheif 1.19 or newer
with HEVC support. On Fedora, that is `libheif-freeworld` from
[RPM Fusion](https://rpmfusion.org/Configuration).

## Credits and license

The idea, design direction, research, feedback and testing are by Martin Eick. The code
is written by Claude, with Claude Code.

Daypaper is free software under the [GNU GPL](LICENSE), version 3 or later. The icons
used on KDE Plasma come from [Breeze](data/breeze/README), under the LGPL 3 or later.
The list of cities comes from [GeoNames](data/cities/README), under CC BY 4.0.

The photos in the screenshots are Lake Kenesjärvi
[by day](https://commons.wikimedia.org/wiki/File:Lake_Kenesj%C3%A4rvi_in_summer_day.jpg) and
[by night](https://commons.wikimedia.org/wiki/File:Lake_Kenesj%C3%A4rvi_in_summer_night.JPG),
by Maasaak, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). They are
cropped, and the screenshots that show them are shared under the same license.
