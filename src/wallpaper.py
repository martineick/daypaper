"""Puts a wallpaper in use and hands it over to the background process."""

import os
import sys
from gettext import gettext as _

from gi.repository import Gio, GLib

from . import background, portal

NOT_KEPT = 'not-kept'  # set, but the desktop won't start Daypaper at login


class Controller:
    def __init__(self, app_id, settings, desktop):
        self._app_id = app_id
        self._settings = settings
        self._portal = desktop
        self._latest = 0

    def is_active(self, wallpaper):
        return self._settings.get_string('current') == wallpaper.id

    def apply(self, wallpaper, callback):
        """Set a wallpaper. `callback` receives a portal result or NOT_KEPT.

        The first picture is set from here, so that the desktop asks for
        permission while the window is open.
        """
        self._latest += 1
        attempt = self._latest
        path = wallpaper.path_now(dark=self._portal.is_dark())

        def on_set(result):
            if result != portal.SUCCESS or attempt != self._latest:
                callback(result)
                return
            changed_before = bool(self._settings.get_string('current'))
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

        self._portal.set_wallpaper(path, on_set)

    def stop(self):
        """Leave the desktop as it is from now on."""
        self._latest += 1
        self._settings.set_string('current', '')
        self._settings.set_string('shown', '')
        Gio.Settings.sync()
        self._forget()

    def _forget(self):
        self._portal.request_background(None, '', lambda _result: None)

    def _start(self):
        name = background.application_id(self._app_id)
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
            name, '/' + name.replace('.', '/'), 'org.freedesktop.Application', 'Activate',
            GLib.Variant('(a{sv})', ({},)), None, Gio.DBusCallFlags.NONE, -1, None, None)
