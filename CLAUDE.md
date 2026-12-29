# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Daypaper is a GTK 4 / libadwaita app in Python that converts macOS dynamic wallpapers (HEIC) into GNOME slideshows.

## Commands

    meson setup build --prefix ~/.local     # once
    meson install -C build                  # install; needed to run the app
    meson test -C build                     # all tests
    meson test -C build engine -v           # only the Python tests

Run a single test, after `meson compile -C build` has created the `package` symlink:

    DAYPAPER_PATH=build/tests/package python3 tests/test_engine.py Slideshow.test_merge

- The app can't be run from the source tree: the launcher (`src/daypaper.in`) loads the modules, GResource bundle and GSettings schema from the install prefix. Reinstall after each change, then run `~/.local/bin/daypaper`.
- `src/` is imported as a package named `daypaper`; the tests get this through the symlink in `build/tests/package`.
- The tests in `Files` that build HEIC files are skipped if libheif has no HEVC encoder, so check for skips before relying on a pass. `window.py`, `wallpaper.py`, `worker.py` and `main.py` have no automated tests.
- No linter is configured.

New Python modules must be added to `sources` in `meson.build`, UI files to `data/io.github.martineick.daypaper.gresource.xml`, and files with translatable strings to `po/POTFILES`.

## Architecture

**Two processes.** All HEIC decoding happens in a subprocess (`python -m daypaper.convert`), because it uses a lot of memory and parses untrusted files. `worker.py` starts it from the interface and passes on its events, which are JSON lines on stdout ending in `done` or `error`. Don't decode in the interface process, and don't print anything else to stdout in the converter. The `code` of an error (from `HeifError` or `convert.main`) is mapped to user-facing text by `_error_text` in `window.py`, so a new code needs an entry there.

**From file to desktop:**

1. `heif.py` (ctypes binding for libheif) decodes images to sRGB and extracts XMP.
2. `metadata.py` parses Apple's `apple_desktop` XMP plists into a `Schedule`. Its `kind` (clock, solar, appearance, even, single) drives behaviour everywhere else. Unusable metadata falls back to `even`.
3. `slideshow.py` turns a schedule into today's `[seconds since midnight, image]` entries and renders GNOME's slideshow XML. Solar schedules go through `solar.py`, which takes the location from the system time zone.
4. `library.py` stores each wallpaper in `~/.local/share/daypaper/wallpapers/<id>/` (JPEGs, `info.json`, slideshow) and lists it in GNOME Settings through `~/.local/share/gnome-background-properties/`. Conversion writes to a `.partial-*` folder that is renamed into place when finished.
5. `wallpaper.py` points the `org.gnome.desktop.background` settings at the files and enables the refresh timer.

**Daily refresh.** `daypaper-refresh.timer` runs `daypaper --refresh`, which recalculates the active wallpaper's slideshow without opening a window, and disables the timer if no dynamic Daypaper wallpaper is in use.

## GNOME constraints

- GNOME Shell caches slideshows by path and never rereads them. Every changed slideshow therefore gets a new content-hashed file name, and `Wallpaper.refresh(activate)` must switch the settings to it before the old file is deleted.
- GNOME counts elapsed seconds from `<starttime>`, so daylight saving shifts the schedule. `slideshow.start_epoch` compensates; the slides must always add up to exactly 86400 seconds.
