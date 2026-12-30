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

- Follows the clock, the sun, or light and dark style, just as the wallpaper was made to.
- Previews any time of day, and plays the whole day.
- Fades gently from one image to the next.
- Keeps your wallpapers, so you can switch between them.
- Fits in on GNOME, and on KDE Plasma with your own colours and font.

## Why Daypaper?

Other tools bring macOS wallpapers to Linux too. Most run in a terminal and leave you to
set up the rest. Daypaper is a complete app: open a file, see the whole day, and set it.

| | Daypaper | [timewall][1] | [heic-to-dynamic-<br>gnome-wallpaper][2] | [HEIC for Linux][3] | [Plasma Dynamic<br>Wallpaper][4] |
| --- | --- | --- | --- | --- | --- |
| Graphical app | Yes | No | No | Yes | No |
| Preview any time of day | Yes | No, runs through the images on your desktop | No | No | No |
| Follows the clock | Yes | Yes | Yes | No | Yes |
| Follows the sun where you are | Yes | Yes | No, fixed times | Yes | By dawn, noon and dusk |
| Follows light and dark style | Yes | Yes | No | No | No |
| Fades between images | Yes | No | Yes | No | No |
| Desktops | GNOME, others with a wallpaper portal | Most | GNOME | GNOME | KDE Plasma |

[1]: https://github.com/bcyran/timewall
[2]: https://github.com/fia0/heic-to-dynamic-gnome-wallpaper
[3]: https://github.com/sudo-net/heic_for_linux
[4]: https://github.com/dude297/plasma-dynamic-wallpaper

**When another one suits you better:**

- **timewall** if you prefer the terminal, or your desktop has no wallpaper portal.
- **heic-to-dynamic-gnome-wallpaper** if you want a wallpaper GNOME runs by itself, with
  nothing in the background. Wallpapers that follow the sun then ignore your location and
  the season.
- **HEIC for Linux** if you want GNOME to switch between light and dark style with the sun.
- **Plasma Dynamic Wallpaper** if you want a tool made and tested for KDE Plasma.

## Install

1. [Download Daypaper](https://github.com/martineick/daypaper/releases/latest/download/daypaper.flatpak).
2. Open the file and press **Install** in your software app.
3. Open Daypaper from your app menu.

If the file doesn't open, use a terminal:

    flatpak install --user ~/Downloads/daypaper.flatpak

You need [Flatpak](https://flatpak.org/setup/), which most distributions include.
Daypaper updates together with your other Flatpak apps.

## Find wallpapers

**Try this one first:**
[Monument Valley.heic](https://github.com/martineick/daypaper/raw/main/docs/Monument%20Valley.heic)
(8 MB) is the wallpaper in the screenshots, with eight images from night to night. Download
it, then open it in Daypaper.

[Dynamic Wallpaper Club](https://www.dynamicwallpaper.club/) has many, made by its
users. HEIC wallpapers copied from a Mac work too.

## How it works

1. **Open a HEIC file.** It holds several images and a schedule that says when each one
   belongs. Without a schedule, the images are spread evenly over the day.
2. **Set it as wallpaper.** Daypaper converts the images to JPEG, sized for your display
   or in full. The one for right now comes first, so your desktop changes within seconds.
3. **Close the window.** The picture keeps changing in the background, also after you log
   in again.

Before you choose another wallpaper elsewhere, open the current one in Daypaper and press
**Stop Changing**, or it will be changed back.

For the sun's position it uses your time zone's main city, or another city or location you
choose in Preferences.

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

## Status

Daypaper is small and meant to stay that way. It gets fixes and yearly runtime updates,
but few new features.

## Credits and license

The idea, design direction, research, feedback and testing are by Martin Eick. The code
is written by Claude, with Claude Code.

Daypaper is free software under the [GNU GPL](LICENSE), version 3 or later. The icons
used on KDE Plasma come from [Breeze](data/breeze/README), under the LGPL 3 or later.
The list of cities comes from [GeoNames](data/cities/README), under CC BY 4.0.

The example wallpaper, which is also in the screenshots, is made from
[Mittens Time Lapse](https://commons.wikimedia.org/wiki/File:Mittens_Time_Lapse.webm) by
John Fowler, under [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Its colours
were changed for different times of day, and it is shared under the same license.
