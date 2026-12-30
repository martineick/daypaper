"""Changes the picture through the day, without a window.

Runs in its own process, started over D-Bus by the window and at login by the
desktop. It must not import GTK, to stay small.
"""

from datetime import datetime
from gettext import gettext as _

from gi.repository import Gio, GLib

from . import blend, library, portal, solar

_INTERVAL = 60  # seconds
_SETTLE = 10    # seconds to leave the desktop alone after logging in


def application_id(app_id):
    return f'{app_id}.Background'


class Background(Gio.Application):
    def __init__(self, app_id):
        super().__init__(application_id=application_id(app_id))
        self._app_id = app_id
        self._portal = None
        self._busy = False
        self._settling = False

    def do_activate(self):
        if not self._portal:
            self.hold()
            self._portal = portal.Portal(self._app_id)
            self._portal.watch(portal.APPEARANCE, self.update)
            self._portal.set_status(_('Changing the wallpaper through the day'))
            self._settings = Gio.Settings.new(self._app_id)
            self._restore()
            for key in ('current', 'blend', 'location', 'location-source'):
                self._settings.connect(f'changed::{key}', lambda *_args: self.update())
            # Checking the clock, rather than waiting for the next change, copes
            # with suspend, daylight saving and a new time zone.
            GLib.timeout_add_seconds(_INTERVAL, self._on_interval)
            # A new picture while the desktop is still appearing is abrupt. If the
            # window started this process, it has set the picture, so this isn't seen.
            self._settling = True
            GLib.timeout_add(int(_SETTLE * 1000), self._on_settled)
        self.update()

    def _on_settled(self):
        self._settling = False
        self.update()
        return GLib.SOURCE_REMOVE

    def _restore(self):
        """Take up the wallpaper from before a conversion that was interrupted.

        If the application runs, that is up to it, as it may be converting. This is
        the only time this process writes settings (see blend.save_shown).
        """
        earlier = library.find(self._settings.get_string('earlier'))
        if (earlier and earlier.schedule.changes and not self._settings.get_string('current')
                and not self._is_application_running()):
            self._settings.set_string('current', earlier.id)
            self._settings.set_string('earlier', '')
            Gio.Settings.sync()

    def _is_application_running(self):
        try:
            running, = Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
                'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                'NameHasOwner', GLib.Variant('(s)', (self._app_id,)), None,
                Gio.DBusCallFlags.NONE, -1, None).unpack()
            return running
        except GLib.Error:
            return True

    def _on_interval(self):
        self.update()
        return GLib.SOURCE_CONTINUE

    def _now(self):
        solar.follow_zone()
        return datetime.now()

    def update(self):
        """Show the right picture, or quit if there is nothing to change."""
        wallpaper = library.find(self._settings.get_string('current'))
        if not wallpaper or not wallpaper.schedule.changes:
            self.quit()
            return
        if self._busy or self._settling:
            return  # checked again when that is done
        self._busy = True
        blend.prepare(wallpaper, self._settings, self._now(), self._portal.is_dark(),
                      lambda path: self._show(wallpaper, path))

    def _show(self, wallpaper, path):
        self._busy = False
        if self._settings.get_string('current') != wallpaper.id:
            self.update()  # the choice changed while the picture was made
            return
        if path == blend.last_shown():
            return

        def on_set(result):
            self._busy = False
            # After a failure, try again at the next check.
            if result == portal.SUCCESS and blend.save_shown(path):
                self.update()  # the choice may have changed meanwhile

        self._busy = True
        try:
            self._portal.set_wallpaper(path, on_set)
        except OSError:
            self._busy = False
