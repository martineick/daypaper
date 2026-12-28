# Daypaper

Use dynamic wallpapers from macOS on GNOME. Open a HEIC wallpaper, preview it at
any time of day, and set it as a wallpaper that changes through the day.

## Install

    meson setup build --prefix ~/.local
    meson install -C build

Uninstall with `ninja -C build uninstall`.

Needs GTK 4, libadwaita 1.8, PyGObject, Pillow and libheif with HEVC support
(`libheif-freeworld` from RPM Fusion on Fedora).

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

MIT. This app was vibe coded with Claude Code.
