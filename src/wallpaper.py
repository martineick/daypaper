"""Puts a wallpaper in use and hands it over to the background process."""

import os
import sys
from datetime import datetime
from gettext import gettext as _

from gi.repository import Gio, GLib

from . import background, blend, library, portal, solar

NOT_KEPT = 'not-kept'  # set, but the desktop won't start Daypaper at login
FAILED = 'failed'      # the picture couldn't be read


class Controller:
    def __init__(self, app_id, settings, desktop):
        self._app_id = app_id
        self._settings = settings
        self._portal = desktop
        self._latest = 0

    def is_active(self, wallpaper):
        return self._settings.get_string('current') == wallpaper.id

    def apply(self, wallpaper, callback):
        """Set a wallpaper. `callback` receives a portal result, NOT_KEPT,
        FAILED, or None if something else was chosen meanwhile.

        The first picture is set from here, so that the desktop asks for
        permission while the window is open.
        """
        self._latest += 1
        attempt = self._latest

        def on_ready(path):
            if attempt != self._latest:
                callback(None)
                return
            try:
                self._portal.set_wallpaper(path, lambda result: on_set(path, result))
            except OSError:
                callback(FAILED)

        def on_set(path, result):
            if result == portal.SUCCESS:
                blend.save_shown(path)
            if attempt != self._latest:
                callback(None)
                return
            if result != portal.SUCCESS:
                callback(result)
                return
            changed_before = bool(self._settings.get_string('current') or
                                  self._settings.get_string('earlier'))
            self._settings.set_string('current', wallpaper.id)
            self._settings.set_string('earlier', '')
            Gio.Settings.sync()
            if wallpaper.schedule.changes:
                self._start()
                self._portal.request_background(
                    [os.path.abspath(sys.argv[0]), '--background'],
                    _('Change the wallpaper through the day'), on_answer)
            else:
                if changed_before:
                    self._forget()
                callback(result)

        def on_answer(kept):
            if attempt != self._latest:
                callback(None)
            else:
                callback(portal.SUCCESS if kept == portal.SUCCESS else NOT_KEPT)

        solar.follow_zone()
        blend.prepare(wallpaper, self._settings, datetime.now(), self._portal.is_dark(), on_ready)

    def begin(self, path, callback):
        """Set the first picture of a wallpaper that isn't finished.

        Returns a number for is_latest() and give_back(). Until the wallpaper is
        applied, nothing is in use, so the background process doesn't interfere.
        What was in use is kept in the settings, in case this process is interrupted.
        """
        self._latest += 1
        attempt = self._latest

        def on_set(result):
            if result == portal.SUCCESS:
                current = self._settings.get_string('current')
                if attempt == self._latest and current:
                    self._settings.set_string('earlier', current)
                    self._settings.set_string('current', '')
                    Gio.Settings.sync()
                blend.save_shown(copy)
            callback(result)

        try:
            copy = blend.keep(path)
            self._portal.set_wallpaper(copy, on_set)
        except OSError:
            callback(FAILED)
        return attempt

    def is_latest(self, attempt):
        """Whether nothing else was chosen since begin()."""
        return attempt == self._latest

    def give_back(self, attempt):
        """Return to the wallpaper from before begin(), unless another was chosen."""
        if self.is_latest(attempt):
            earlier = library.find(self._settings.get_string('earlier'))
            if earlier:
                self.apply(earlier, lambda _result: None)  # forgets it when that worked
            else:
                self._settings.set_string('earlier', '')

    def restore(self):
        """Undo a begin() that was interrupted. Only for when the application starts."""
        if self._settings.get_string('current'):
            self._settings.set_string('earlier', '')
        elif self._settings.get_string('earlier'):
            self.give_back(self._latest)

    def delete(self, wallpaper, callback):
        """Delete a wallpaper. If it is in use, the desktop gets a copy of its picture.

        `callback` receives a portal result or FAILED. Unless that is SUCCESS, nothing
        has changed: the wallpaper is still there, and in use.
        """
        def finish():
            wallpaper.delete()
            callback(portal.SUCCESS)

        def on_ready(path):
            if not os.path.exists(path):
                self.stop()  # there is nothing to keep
                finish()
                return

            def on_set(result):
                if result != portal.SUCCESS:
                    callback(result)
                    return
                if self.is_latest(attempt):
                    self.stop()
                finish()
            attempt = self.begin(path, on_set)

        shown = blend.last_shown()
        if not self.is_active(wallpaper):
            finish()
        elif os.path.exists(shown):
            on_ready(shown)
        else:
            solar.follow_zone()
            blend.prepare(wallpaper, self._settings, datetime.now(), self._portal.is_dark(),
                          on_ready)

    def stop(self, callback=lambda _result: None):
        """Leave the desktop as it is from now on.

        It gets a copy of its picture, as KDE uses the file in place and the wallpaper
        can be deleted later. `callback` receives a portal result or FAILED for that;
        the wallpaper is stopped either way.
        """
        self._latest += 1
        used, shown = library.find(self._settings.get_string('current')), blend.last_shown()
        self._settings.set_string('current', '')
        self._settings.set_string('earlier', '')
        Gio.Settings.sync()
        self._forget()
        if not used or os.path.dirname(shown) != used.folder:
            callback(portal.SUCCESS)  # nothing in use, or a mix, which stays where it is
            return

        def on_set(result):
            if result == portal.SUCCESS:
                blend.save_shown(copy)
            callback(result)

        try:
            copy = blend.keep(shown)
            self._portal.set_wallpaper(copy, on_set)
        except OSError:
            callback(FAILED)

    def _forget(self):
        self._portal.request_background(None, '', lambda _result: None)

    def _start(self):
        name = background.application_id(self._app_id)
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
            name, '/' + name.replace('.', '/'), 'org.freedesktop.Application', 'Activate',
            GLib.Variant('(a{sv})', ({},)), None, Gio.DBusCallFlags.NONE, -1, None, None)
