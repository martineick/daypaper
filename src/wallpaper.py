"""Puts a wallpaper in use and hands it over to the background process."""

import os
import sys
from datetime import datetime
from gettext import gettext as _

from gi.repository import Gio, GLib

from . import background, blend, library, portal

NOT_KEPT = 'not-kept'  # set, but the desktop won't start Daypaper at login
FAILED = 'failed'      # the picture couldn't be read


class Controller:
    def __init__(self, app_id, settings, desktop):
        self._app_id = app_id
        self._settings = settings
        self._portal = desktop
        self._latest = 0
        self._earlier = ''  # what was in use before begin()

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
            if result != portal.SUCCESS or attempt != self._latest:
                callback(result)
                return
            changed_before = bool(self._settings.get_string('current') or self._earlier)
            self._earlier = ''
            self._settings.set_string('shown', path)
            self._settings.set_string('current', wallpaper.id)
            Gio.Settings.sync()
            if wallpaper.schedule.changes:
                self._start()
                self._portal.request_background(
                    [os.path.abspath(sys.argv[0]), '--background'],
                    _('Change the wallpaper through the day'),
                    lambda kept: callback(result if kept == portal.SUCCESS else NOT_KEPT))
            else:
                if changed_before:
                    self._forget()
                callback(result)

        blend.prepare(wallpaper, self._settings, datetime.now(), self._portal.is_dark(), on_ready)

    def begin(self, path, callback):
        """Set the first picture of a wallpaper that isn't finished.

        Returns a number for is_latest() and give_back(). Until the wallpaper is
        applied, nothing is in use, so the background process doesn't interfere.
        """
        self._latest += 1
        attempt = self._latest

        def on_set(result):
            if result == portal.SUCCESS and attempt == self._latest:
                self._earlier = self._settings.get_string('current') or self._earlier
                self._clear()
            callback(result)

        try:
            self._portal.set_wallpaper(blend.keep(path), on_set)
        except OSError:
            callback(FAILED)
        return attempt

    def is_latest(self, attempt):
        """Whether nothing else was chosen since begin()."""
        return attempt == self._latest

    def give_back(self, attempt):
        """Return to the wallpaper from before begin(), unless another was chosen."""
        if self.is_latest(attempt):
            earlier, self._earlier = library.find(self._earlier), ''
            if earlier:
                self.apply(earlier, lambda _result: None)

    def _clear(self):
        self._settings.set_string('current', '')
        self._settings.set_string('shown', '')
        Gio.Settings.sync()

    def stop(self):
        """Leave the desktop as it is from now on."""
        self._latest += 1
        self._earlier = ''
        self._clear()
        self._forget()

    def _forget(self):
        self._portal.request_background(None, '', lambda _result: None)

    def _start(self):
        name = background.application_id(self._app_id)
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
            name, '/' + name.replace('.', '/'), 'org.freedesktop.Application', 'Activate',
            GLib.Variant('(a{sv})', ({},)), None, Gio.DBusCallFlags.NONE, -1, None, None)
