"""Changes the picture through the day, without a window.

Runs in its own process, started over D-Bus by the window and at login by the
desktop. It must not import GTK, to stay small.
"""

import time
from datetime import datetime

from gi.repository import Gio, GLib

from . import library, portal

_INTERVAL = 60  # seconds


def application_id(app_id):
    return f'{app_id}.Background'


class Background(Gio.Application):
    def __init__(self, app_id):
        super().__init__(application_id=application_id(app_id))
        self._app_id = app_id
        self._portal = None
        self._setting = False

    def do_activate(self):
        if not self._portal:
            self.hold()
            self._portal = portal.Portal(self._app_id)
            self._portal.watch(portal.APPEARANCE, self.update)
            self._settings = Gio.Settings.new(self._app_id)
            self._settings.connect('changed::current', lambda *_args: self.update())
            # Checking the clock, rather than waiting for the next change, copes
            # with suspend, daylight saving and a new time zone.
            GLib.timeout_add_seconds(_INTERVAL, self._on_interval)
        self.update()

    def _on_interval(self):
        self.update()
        return GLib.SOURCE_CONTINUE

    def _now(self):
        time.tzset()
        return datetime.now()

    def update(self):
        """Show the right picture, or quit if there is nothing to change."""
        wallpaper = library.find(self._settings.get_string('current'))
        if not wallpaper or not wallpaper.schedule.changes:
            self.quit()
            return
        if self._setting:
            return  # checked again when that is done
        path = wallpaper.path_now(self._now(), self._portal.is_dark())
        if path == self._settings.get_string('shown'):
            return

        def on_set(result):
            self._setting = False
            # After a failure, try again at the next check.
            if result == portal.SUCCESS:
                self._settings.set_string('shown', path)
                self.update()  # the choice may have changed meanwhile

        self._setting = True
        try:
            self._portal.set_wallpaper(path, on_set)
        except OSError:
            self._setting = False
