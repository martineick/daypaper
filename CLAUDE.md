# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Daypaper is a GTK 4 / libadwaita app in Python that converts macOS dynamic wallpapers (HEIC) and changes the desktop picture through the day. It runs in Flatpak and must stay independent of any one desktop.

## Commands

    meson setup build --prefix ~/.local     # once
    meson install -C build                  # install; needed to run the app
    meson test -C build                     # all tests
    meson test -C build engine -v           # only the engine tests
    flatpak-builder --user --install --force-clean build-flatpak build-aux/flatpak/io.github.martineick.daypaper.yml

Run a single test, after `meson compile -C build` has created the `package` symlink:

    DAYPAPER_PATH=build/tests/package python3 tests/test_engine.py Slideshow.test_merge

- The app can't be run from the source tree: the launcher (`src/daypaper.in`) loads the modules, GResource bundle and GSettings schema from the install prefix. Reinstall after each change, then run `~/.local/bin/daypaper`.
- `src/` is imported as a package named `daypaper`; the tests get this through the symlink in `build/tests/package`.
- The tests in `Files` that build HEIC files are skipped if libheif has no HEVC encoder, so check for skips before relying on a pass. `window.py`, `preferences.py`, `mix.py`, `worker.py` and `main.py` have no automated tests of their own.
- `tests/test_portal.py` runs against `tests/fake_portal.py` and must run under `dbus-run-session`, never on the real session bus, where it would talk to the user's desktop. Use `meson test`.
- No linter is configured.

New Python modules must be added to `sources` in `meson.build`, UI files to `data/io.github.martineick.daypaper.gresource.xml`, and files with translatable strings to `po/POTFILES`.

## Architecture

**Two processes.** All HEIC decoding happens in a subprocess (`python -m daypaper.convert`), because it uses a lot of memory and parses untrusted files. `worker.py` starts it from the interface and passes on its events, which are JSON lines on stdout ending in `done` or `error`. Don't decode in the interface process, and don't print anything else to stdout in the converter. The `code` of an error (from `HeifError` or `convert.main`) is mapped to user-facing text by `error_text` in `window.py`, so a new code needs an entry there.

**From file to desktop:**

1. `heif.py` (ctypes binding for libheif) decodes images to sRGB and extracts XMP.
2. `metadata.py` parses Apple's `apple_desktop` XMP plists into a `Schedule`. Its `kind` (clock, solar, appearance, even, single) drives behaviour everywhere else. Unusable metadata falls back to `even`.
3. `day.py` turns a schedule into today's `[seconds since midnight, image]` entries and picks the image for a time (`image_now`). Solar schedules go through `solar.py`, which takes the location from the system time zone.
4. `library.py` stores each wallpaper in `daypaper/wallpapers/<id>/` in the user's data folder (JPEGs and `info.json`). Conversion writes to a `.partial-*` folder that is renamed into place when finished. `info.json` files from 1.0 have extra keys, which are ignored.
5. `blend.py` finds the picture to show. In the last 15 minutes before a change (`day.mix_at`) that is a mix of two images, made by the converter's `blend` command in a subprocess and kept in `daypaper/blends/`. It moves in steps of 3 minutes (`day.STEP`), as each one starts a process; only playing the day in the preview uses finer ones. Only clock and solar wallpapers mix. If mixing fails, the plain image is used. The preview mixes with `mix.py` instead, using the same `mix_at`.
   The list of wallpapers shows the same through `Window._update_thumbnails`, each minute while it is visible, from small versions of all images (`thumbnail-NN.jpg`). Those missing in older wallpapers are made by the converter's `thumbnails` command when first needed; until then `thumbnail.jpg` is shown.
   The converter shrinks before converting colours and decodes two images at a time (`_decode_all`); more costs much memory for little speed. Previews are kept in the cache folder by `previews.py`, and a preview carries on where an earlier one stopped. Wallpapers in the list open in the same preview page (`Window._item` instead of `_file`), with small images made by `preview-stored`, as the stored ones can be too large to load all at once.
6. `conversion.py` runs one conversion for the application, not the window, so it survives closing it. How it went is told by a toast, or by a notification if the window is closed or not in use (`Application._notify`); a D-Bus service file lets a click on that start the application. The image for the current time is made first and given to the desktop through `Controller.begin`, which copies it to `daypaper/blends/` and leaves `current` empty, so that the background process keeps out until `Controller.apply`. What was in use goes to `earlier`, which the next start of the application (`Controller.restore`) or of the background process brings back after a crash or logout. Cancelling or failing calls `give_back`, and a choice made meanwhile wins (`is_latest`).
7. `wallpaper.py` sets the first picture while the window is open, so that the permission question appears there, then hands over to the background process.

**Background process.** `daypaper --background` runs `background.py`, a separate `Gio.Application` started through a D-Bus service file (so that it outlives the window) and at login through the Background portal. The two processes share GSettings (`current` is the wallpaper in use, `earlier` the one a running conversion replaced, and the choices from Preferences) and the file `daypaper/shown`, the picture last given to the desktop. That is a file because both write it, and with the keyfile backend saving one setting can undo the other process's change to another. So the background process must not write settings, except to restore `earlier` when it starts and the application isn't running. Both must find the picture through `blend.prepare`, or they would disagree about `shown`. Each minute it compares the clock with the schedule, which handles suspend, daylight saving and time zone changes without special cases. Call `solar.follow_zone` before reading the local time: in Flatpak, `/etc/localtime` keeps the zone from when the sandbox started. After starting it leaves the picture alone for `_SETTLE` seconds, so that the desktop doesn't change while it is still appearing at login. It quits when nothing needs changing. It must not import GTK; the launcher checks for `--background` before GTK is loaded, and a test guards this.

## Look

The interface is ordinary libadwaita, and must look untouched on GNOME. On KDE (`XDG_CURRENT_DESKTOP`), `kde.py` dresses it up: it reads the user's `kdeglobals` colours and font through the Settings portal, turns them into libadwaita's CSS variables, and loads `data/kde.css` for the shapes and `data/breeze` as the icon theme. Colours belong in `kde.py`, shapes in `kde.css`. An incomplete colour scheme falls back to Breeze as a whole, since mixing the two could make text unreadable.

Test it without KDE by giving `tests/fake_portal.py` a `kde=FILE.colors` argument (the KDE Flatpak runtime has Breeze's in `share/color-schemes`) and setting `XDG_CURRENT_DESKTOP=KDE`, in an isolated `dbus-run-session`. SIGUSR1 switches to the next scheme.

Breakpoint handlers run during GTK's layout, where size changes are ignored, so they must defer them (see `Window._set_narrow`). Crossing a breakpoint also hides the window's content for a moment, which ends animations tied to widgets in it.

## Location

`solar.chosen_place` reads the place from the settings, or returns None for the time zone's city. Only the window asks the location portal, and only when Automatic is chosen; the background process must never ask. `location` is one key for both numbers, so that the background process never sees half a change. A chosen city (`cities.py` and `data/cities`, made from GeoNames by `build-aux/cities.py`, where no two cities share their rounded coordinates) is stored there as its coordinates too, and Preferences finds the city again from them. The list is sorted by time zone: the computer's own is read at once, and larger cities elsewhere when there is time, as they are many.

## Portal constraints

- All contact with the desktop goes through `portal.py`. Don't use `org.gnome.desktop.*` settings directly: a missing schema aborts the process on other desktops, and the sandbox hides them.
- The wallpaper portal takes one plain picture, for light and dark alike. GNOME slideshow XML doesn't work through it.
- KDE requires `set-on`, although it is documented as optional, and uses the file in place, so a picture must stay where it is while in use.
- So deleting the wallpaper in use goes through `Controller.delete`, which first gives the desktop a copy. If that is refused, the wallpaper stays. `Controller.stop` gives a copy too, as the wallpaper can be deleted later, when it is no longer known what the desktop shows.
- `_request` has no time limit, as the user may be answering a question. It gives up only when the portal leaves the bus.
- An app can't read which wallpaper is set. That is why the current wallpaper's page has a Stop button.
- Unsandboxed apps must register their ID before any other portal call, so `Portal` uses its own D-Bus connection.

## Flatpak

To release: update the version in `meson.build` and the release notes in the metainfo, commit, push and tag, then run `build-aux/flatpak/publish.sh OUTPUT-FOLDER` (add `--dry-run` to only build). It publishes the signed update source to the `gh-pages` branch, which installed copies update from, and makes `daypaper.flatpak`, which must be attached to the GitHub release under exactly that name. Publishing reaches every user, so only do it when asked. The signing key is outside the project and must never be committed.

The manifest in `build-aux/flatpak` is for testing and GitHub bundles only. Flathub rejects AI-generated or AI-assisted manifests, and AI may not open or write its pull requests, so don't produce anything meant for a Flathub submission. Keep the permissions as they are: no file, network or settings access.
