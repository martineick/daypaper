"""Talks to the desktop through XDG portals.

Portals work the same inside and outside Flatpak, and on every desktop that
provides them. This module must not import GTK, as the background process uses it.
"""

import itertools
import os

from gi.repository import Gio, GLib

SUCCESS = 'success'
DENIED = 'denied'            # refused by the user, or failed in the desktop
UNAVAILABLE = 'unavailable'  # the desktop has no such portal

APPEARANCE = 'org.freedesktop.appearance'  # settings shared by all desktops

_BUS = 'org.freedesktop.portal.Desktop'
_PATH = '/org/freedesktop/portal/desktop'
_SETTINGS = 'org.freedesktop.portal.Settings'


class Portal:
    def __init__(self, app_id):
        # Apps outside a sandbox can only say who they are before anything else
        # is sent, and GTK uses the shared connection, so use a separate one.
        address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
        self._bus = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
            Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        self._tokens = itertools.count(1)
        if not os.path.exists('/.flatpak-info'):
            try:
                self._call_sync('org.freedesktop.host.portal.Registry', 'Register',
                                GLib.Variant('(sa{sv})', (app_id, {})))
            except GLib.Error:
                pass  # an older portal, which works the name out by itself

    def _call_sync(self, interface, method, arguments):
        return self._bus.call_sync(_BUS, _PATH, interface, method, arguments, None,
                                   Gio.DBusCallFlags.NONE, 5000, None)

    def _request(self, interface, method, build, callback, files=None):
        """Make a request and pass its (result, values) to `callback` once.

        `build` turns the options into the method's arguments.
        """
        token = f'daypaper{next(self._tokens)}'
        sender = self._bus.get_unique_name()[1:].replace('.', '_')
        subscription = None

        def finish(result, values):
            nonlocal subscription
            if subscription is not None:
                self._bus.signal_unsubscribe(subscription)
                subscription = None
                callback(result, values)

        def on_response(_bus, _sender, _path, _interface, _signal, parameters):
            code, values = parameters.unpack()
            finish(DENIED if code else SUCCESS, values)

        def on_called(bus, result):
            try:
                bus.call_with_unix_fd_list_finish(result)
            except GLib.Error as error:
                refused = error.matches(Gio.dbus_error_quark(), Gio.DBusError.ACCESS_DENIED)
                finish(DENIED if refused else UNAVAILABLE, {})

        # Listen before calling, so a quick answer isn't missed.
        subscription = self._bus.signal_subscribe(
            _BUS, 'org.freedesktop.portal.Request', 'Response',
            f'{_PATH}/request/{sender}/{token}', None, Gio.DBusSignalFlags.NONE, on_response)
        self._bus.call_with_unix_fd_list(
            _BUS, _PATH, interface, method, build({'handle_token': GLib.Variant('s', token)}),
            None, Gio.DBusCallFlags.NONE, -1, files, None, on_called)

    def set_wallpaper(self, path, callback):
        """Set a picture as the background. `callback` receives the result."""
        files = Gio.UnixFDList.new()
        descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
        try:
            index = files.append(descriptor)
        finally:
            os.close(descriptor)

        def build(options):
            # KDE fails without set-on, although it is documented as optional.
            options |= {'show-preview': GLib.Variant('b', False),
                        'set-on': GLib.Variant('s', 'background')}
            return GLib.Variant('(sha{sv})', ('', index, options))

        self._request('org.freedesktop.portal.Wallpaper', 'SetWallpaperFile', build,
                      lambda result, _values: callback(result), files)

    def request_background(self, command, reason, callback):
        """Ask to run in the background and start `command` at login.

        Without a command, stop starting at login.
        """
        def build(options):
            options |= {'reason': GLib.Variant('s', reason),
                        'autostart': GLib.Variant('b', bool(command))}
            if command:
                options['commandline'] = GLib.Variant('as', command)
            return GLib.Variant('(sa{sv})', ('', options))

        def on_result(result, values):
            if result == SUCCESS and command and not values.get('autostart'):
                result = DENIED
            callback(result)

        self._request('org.freedesktop.portal.Background', 'RequestBackground', build, on_result)

    def setting(self, namespace, key, default):
        """Read a desktop setting."""
        try:
            value, = self._call_sync(_SETTINGS, 'Read',
                                     GLib.Variant('(ss)', (namespace, key))).unpack()
            return value
        except GLib.Error:
            return default

    def is_dark(self):
        return self.setting(APPEARANCE, 'color-scheme', 0) == 1

    def watch(self, namespace, callback):
        """Call `callback` whenever a setting in a namespace may have changed."""
        self._bus.signal_subscribe(
            _BUS, _SETTINGS, 'SettingChanged', _PATH, namespace,
            Gio.DBusSignalFlags.NONE, lambda *_args: callback())
